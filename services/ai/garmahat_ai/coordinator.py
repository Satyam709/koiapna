"""AI-7 coordinator assistant (Strands Agents), read-only by construction.

- The only data access is ``ReadOnlyApi``: one ``get`` method and nothing else, over
  ``GET /map/state`` and ``GET /metrics/night``. No tool can claim, assign, edit or delete.
- It calls core with the coordinator's own Cognito token, so it sees exactly what that
  coordinator may see. No service password is stored anywhere.
- Model by ``AI_PROVIDER``: ``openrouter`` (Strands ``OpenAIModel`` on OpenRouter, the team's one
  provider; ``OPENROUTER_MODELS`` in order, only hosts that don't keep our data) or ``bedrock``
  (Amazon Nova). With no model, or if it fails, questions the tools answer directly (food at
  shelters, uncovered reports, food close to its safe-until time) are still answered; anything
  else gets a clear "unavailable". ``AI_MODE=cache`` (the demo) never builds a model.
- Exact positions of people sleeping outside never go to the model: a case is its id and risk.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib import parse, request

from garmahat_contracts.rules import night_of

from .llm import OPENROUTER_URL, openrouter_key, openrouter_models, provider

# Map state lists only non-terminal tasks, so a delivered task has already moved its need on.
# An offered task has no volunteer yet, so nobody is on the way.
ACTIVE_TASK = {"claimed", "picked"}
OPEN_NEED = {"open", "partially_fulfilled"}
OPEN_CASE = {"new", "possible_duplicate", "handed_to_dusib", "outreach_dispatched"}
OPEN_LOT = {"open", "matched"}
RISK_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
MAX_QUESTION = 500

SYSTEM_PROMPT = (
    "You help the night-desk coordinator of Delhi NGOs during a cold night. Answer in short plain "
    "sentences, in the language of the question (Hindi or English). Use the tools for every fact; "
    "never invent shelters, numbers, people or times. Name shelters by name, not by id. Plain text, "
    "no markdown. Street reports are listed highest risk first. You can only read data: if asked to "
    "change, assign, claim or cancel anything, say the coordinator must do it in the console."
)

Getter = Callable[[str], Any]


class ReadOnlyApi:
    """GET-only client for the core API. There is deliberately no post, patch or delete."""

    def __init__(self, base_url: str, token: str = "", timeout_s: float = 10, getter: Getter | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._token = token
        self._getter = getter

    def get(self, path: str, query: dict[str, str] | None = None) -> Any:
        if not path.startswith("/") or ".." in path or "?" in path:
            raise ValueError("bad path")
        full = path + (f"?{parse.urlencode(query)}" if query else "")
        if self._getter is not None:
            return self._getter(full)
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = self._token
        req = request.Request(self.base_url + full, method="GET", headers=headers)
        with request.urlopen(req, timeout=self.timeout_s) as resp:  # https base URL from config
            return json.loads(resp.read())


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _meals_left(need: dict[str, Any]) -> int:
    return int(need.get("meals") or 0) - int(need.get("meals_fulfilled") or 0)


@dataclass
class ReadTools:
    """The agent's tools as plain methods. One ``/map/state`` read per question."""

    api: ReadOnlyApi
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    calls: list[str] = field(default_factory=list)
    _cached_state: dict[str, Any] | None = field(default=None, repr=False)

    def _state(self) -> dict[str, Any]:
        if self._cached_state is None:
            state = self.api.get("/map/state")
            self._cached_state = state if isinstance(state, dict) else {}
        return self._cached_state

    def _site_names(self) -> dict[Any, Any]:
        return {s.get("site_id"): s.get("name") for s in self._state().get("sites", [])}

    def list_open_needs(self) -> list[dict[str, Any]]:
        self.calls.append("list_open_needs")
        names = self._site_names()
        return [
            {
                "need_id": n.get("need_id"),
                "type": n.get("type"),
                "site": names.get(n.get("site_id")) or n.get("site_id"),
                "items": n.get("items"),
                "meals_still_needed": _meals_left(n) if n.get("meals") else None,
                "urgency": n.get("urgency"),
                "deadline": n.get("deadline"),
                "status": n.get("status"),
            }
            for n in self._state().get("needs", [])
            if n.get("status") in OPEN_NEED
        ]

    def list_uncovered_cases(self) -> list[dict[str, Any]]:
        """Open street reports with no volunteer on the way, highest risk first. No position: where a
        person sleeps is not the model's business, and the case id finds the report in the console."""
        self.calls.append("list_uncovered_cases")
        state = self._state()
        covered = {t.get("case_id") for t in state.get("tasks", []) if t.get("status") in ACTIVE_TASK}
        out = []
        for c in state.get("cases", []):
            if c.get("status") in OPEN_CASE and c.get("case_id") not in covered:
                triage = c.get("triage") or {}
                out.append(
                    {
                        "case_id": c.get("case_id"),
                        "risk": triage.get("risk"),
                        "score": triage.get("score"),
                        "child": bool(triage.get("escalate_child")),
                        "status": c.get("status"),
                        "reported_at": c.get("reported_at"),
                    }
                )
        return sorted(out, key=lambda c: (RISK_ORDER.get(str(c["risk"]), 3), -(c["score"] or 0), str(c["reported_at"])))

    def shelters_without_food_tonight(self) -> list[dict[str, Any]]:
        """Shelters with an open meals need and no food on the way for it."""
        self.calls.append("shelters_without_food_tonight")
        state = self._state()
        fed = {
            t.get("need_id")
            for t in state.get("tasks", [])
            if t.get("kind") == "meals" and t.get("status") in ACTIVE_TASK
        }
        names = self._site_names()
        out = []
        for n in state.get("needs", []):
            if n.get("type") == "meals" and n.get("status") in OPEN_NEED and n.get("need_id") not in fed:
                out.append(
                    {
                        "site_id": n.get("site_id"),
                        "name": names.get(n.get("site_id")) or n.get("site_id"),
                        "meals_needed": _meals_left(n),
                    }
                )
        return out

    def food_at_risk(self, within_minutes: int = 60) -> list[dict[str, Any]]:
        """Cooked food with portions not yet assigned to a task, that passes its safe-until time soon."""
        self.calls.append("food_at_risk")
        now = self.now()
        limit = now + timedelta(minutes=max(1, min(within_minutes, 24 * 60)))
        out = []
        for lot in self._state().get("food_lots", []):
            safe_until = _parse_time(lot.get("safe_until"))
            left = (lot.get("portions") or 0) - (lot.get("portions_allocated") or 0)
            if lot.get("status") in OPEN_LOT and safe_until and now <= safe_until <= limit and left > 0:
                out.append(
                    {
                        "offer_id": lot.get("offer_id"),
                        "dishes": lot.get("dishes"),
                        "portions_unallocated": left,
                        "minutes_left": int((safe_until - now).total_seconds() // 60),
                    }
                )
        return sorted(out, key=lambda x: x["minutes_left"])

    def get_metrics(self, night: str | None = None) -> dict[str, Any]:
        """One night's numbers; ``night`` is the night_of date (YYYY-MM-DD), None for tonight."""
        self.calls.append("get_metrics")
        result = self.api.get("/metrics/night", {"night_of": night} if night else None)
        return result if isinstance(result, dict) else {}


def make_model() -> Any:
    """The Strands model for the configured provider, or None."""
    chosen = provider()
    if chosen == "openrouter":
        try:
            key = openrouter_key()
        except Exception:  # key not stored or no permission: answer from the data instead
            return None
        if not key:
            return None
        from strands.models.openai import OpenAIModel

        models = openrouter_models()
        extra: dict[str, Any] = {"models": models, "provider": {"data_collection": "deny"}}
        if effort := os.environ.get("OPENROUTER_REASONING", "minimal"):  # cheap models think hard by default
            extra["reasoning"] = {"effort": effort}
        return OpenAIModel(
            client_args={"api_key": key, "base_url": OPENROUTER_URL, "timeout": 12, "max_retries": 0},
            model_id=models[0],
            params={"temperature": 0, "extra_body": extra},
        )
    if chosen == "bedrock":
        from strands.models import BedrockModel

        return BedrockModel(model_id=os.environ.get("BEDROCK_TEXT_MODEL", "amazon.nova-lite-v1:0"))
    return None


def make_agent(tools: ReadTools, model: Any) -> Any:
    from strands import Agent, tool

    def dumps(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    @tool
    def list_open_needs() -> str:
        """Open needs posted by shelters and outreach orgs (items, meals or outreach)."""
        return dumps(tools.list_open_needs())

    @tool
    def list_uncovered_cases() -> str:
        """Open street reports of people in the cold that no volunteer is on the way to."""
        return dumps(tools.list_uncovered_cases())

    @tool
    def shelters_without_food_tonight() -> str:
        """Shelters that asked for meals and have no food on the way."""
        return dumps(tools.shelters_without_food_tonight())

    @tool
    def food_at_risk(within_minutes: int = 60) -> str:
        """Cooked food not yet assigned to a task that passes its safe-until time within the given minutes."""
        return dumps(tools.food_at_risk(within_minutes))

    @tool
    def get_metrics(night_of: str = "") -> str:
        """One night's numbers (blankets, meals, time to help...). night_of is the date the night began
        (YYYY-MM-DD; a night runs 18:00-08:00 IST), or empty for tonight."""
        return dumps(tools.get_metrics(night_of or None))

    tonight = night_of(tools.now())
    return Agent(
        model=model,
        system_prompt=f"{SYSTEM_PROMPT} Tonight's night_of is {tonight.isoformat()} ({tonight:%A}).",
        tools=[list_open_needs, list_uncovered_cases, shelters_without_food_tonight, food_at_risk, get_metrics],
        callback_handler=None,
    )


FOOD_WORDS = ("food", "meal", "khana", "खाना", "भोजन", "thali", "थाली")
RISK_WORDS = ("waste", "expire", "spoil", "safe", "bekar", "बेकार", "खराब")
CASE_WORDS = ("uncovered", "no one", "nobody", "koi nahi", "कोई नहीं", "case", "report", "रिपोर्ट")


def direct_answer(question: str, tools: ReadTools) -> str | None:
    """Answers that need no model: straight from the read tools."""
    q = question.lower()
    if any(w in q for w in RISK_WORDS):
        lots = tools.food_at_risk(60)
        if not lots:
            return "No unassigned cooked food is close to its safe-until time."
        listed = ", ".join(
            f"{', '.join(lot['dishes'] or [])} ({lot['portions_unallocated']} portions, {lot['minutes_left']} min left)"
            for lot in lots
        )
        return f"{len(lots)} food lot(s) pass their safe-until time within an hour: {listed}."
    if any(w in q for w in FOOD_WORDS):
        shelters = tools.shelters_without_food_tonight()
        if not shelters:
            return "Every shelter that asked for food tonight has food on the way or delivered."
        listed = ", ".join(f"{s['name']} ({s['meals_needed']} meals)" for s in shelters)
        return f"{len(shelters)} shelter(s) have no food on the way yet: {listed}."
    if any(w in q for w in CASE_WORDS):
        cases = tools.list_uncovered_cases()
        if not cases:
            return "No open street report is waiting: a volunteer is on the way to each."
        listed = ", ".join(f"{c['case_id']} ({c['risk'] or 'risk unknown'})" for c in cases)
        return f"{len(cases)} report(s) have nobody on the way, highest risk first: {listed}"
    return None


def ask(question: str, api: ReadOnlyApi, *, model: Any = "auto", tools: ReadTools | None = None) -> dict[str, Any]:
    """Answer one question. Never raises: a failing model or core API becomes a plain answer."""
    tools = tools or ReadTools(api)
    chosen = make_model() if model == "auto" else model
    if chosen is not None:
        try:
            result = make_agent(tools, chosen)(question)
            return {"answer": str(result).strip(), "tools_used": tools.calls, "source": provider()}
        except Exception:  # model down or over quota: answer from the data if we can
            tools.calls.clear()
    try:
        answer = direct_answer(question, tools)
    except Exception:  # the core API is unreachable or refused the token
        return {
            "answer": "Live data is unavailable right now; please check the console.",
            "tools_used": tools.calls,
            "source": "unavailable",
        }
    if answer is None:
        answer = "The assistant's model is unavailable right now; please check the console."
    return {"answer": answer, "tools_used": tools.calls, "source": "tools"}
