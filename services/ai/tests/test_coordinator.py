from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

import pytest

from garmahat_ai import coordinator
from garmahat_ai.coordinator import ReadOnlyApi, ReadTools, ask, direct_answer, make_agent
from garmahat_ai.handlers import agent as agent_handler

NOW = datetime(2026, 12, 19, 17, 0, tzinfo=UTC)  # 22:30 IST

STATE: dict[str, Any] = {
    "sites": [
        {"site_id": "sit_shelter_09", "name": "Shelter 9"},
        {"site_id": "sit_shelter_10", "name": "Shelter 10"},
        {"site_id": "sit_shelter_11", "name": "Shelter 11"},
    ],
    "needs": [
        {"need_id": "ned_9", "type": "meals", "site_id": "sit_shelter_09", "status": "open", "meals": 40},
        {"need_id": "ned_10", "type": "meals", "site_id": "sit_shelter_10", "status": "open", "meals": 60},
        {
            "need_id": "ned_11",
            "type": "meals",
            "site_id": "sit_shelter_11",
            "status": "partially_fulfilled",
            "meals": 80,
            "meals_fulfilled": 30,
        },
        {"need_id": "ned_1", "type": "items", "site_id": "sit_shelter_09", "status": "open", "meals": None},
        {"need_id": "ned_12", "type": "meals", "site_id": "sit_shelter_12", "status": "fulfilled", "meals": 10},
    ],
    "food_lots": [
        {
            "offer_id": "off_soon",
            "dishes": ["dal", "rice"],
            "portions": 50,
            "portions_allocated": 20,
            "safe_until": "2026-12-19T17:40:00Z",
            "status": "matched",
        },
        {
            "offer_id": "off_allocated",
            "dishes": ["roti"],
            "portions": 30,
            "portions_allocated": 30,
            "safe_until": "2026-12-19T17:20:00Z",
            "status": "matched",
        },
        {
            "offer_id": "off_later",
            "dishes": ["khichdi"],
            "portions": 40,
            "portions_allocated": 0,
            "safe_until": "2026-12-19T20:00:00Z",
            "status": "open",
        },
    ],
    "tasks": [
        {"task_id": "t1", "kind": "meals", "need_id": "ned_9", "status": "picked"},
        {"task_id": "t2", "kind": "meals", "need_id": "ned_11", "status": "escalated"},
        {"task_id": "t3", "kind": "outreach", "need_id": "ned_o", "case_id": "cas_1", "status": "claimed"},
    ],
    "cases": [
        {"case_id": "cas_1", "status": "outreach_dispatched", "triage": {"urgency": "high"}},
        {"case_id": "cas_2", "status": "new", "triage": {"urgency": "urgent"}},
        {"case_id": "cas_3", "status": "closed"},
        {"case_id": "cas_4", "status": "merged"},
    ],
    "volunteers": [],
    "stock": [],
    "cold_night": True,
}


class Recorder:
    def __init__(self) -> None:
        self.paths: list[str] = []

    def __call__(self, path: str) -> Any:
        self.paths.append(path)
        if path.startswith("/metrics/night"):
            return {"blankets_delivered": 23}
        return STATE


@pytest.fixture
def rec() -> Recorder:
    return Recorder()


@pytest.fixture
def api(rec: Recorder) -> ReadOnlyApi:
    return ReadOnlyApi("http://core", getter=rec)


def tools_for(api: ReadOnlyApi) -> ReadTools:
    return ReadTools(api, now=lambda: NOW)


def test_shelters_without_food_tonight(api: ReadOnlyApi) -> None:
    got = {s["name"]: s["meals_needed"] for s in tools_for(api).shelters_without_food_tonight()}
    assert got == {"Shelter 10": 60, "Shelter 11": 50}  # 9 has food on the way; 11's task escalated


def test_uncovered_cases(api: ReadOnlyApi) -> None:
    assert [c["case_id"] for c in tools_for(api).list_uncovered_cases()] == ["cas_2"]


def test_food_at_risk_counts_only_unallocated_portions_in_the_window(api: ReadOnlyApi) -> None:
    lots = tools_for(api).food_at_risk(60)
    assert lots == [{"offer_id": "off_soon", "dishes": ["dal", "rice"], "portions_unallocated": 30, "minutes_left": 40}]


def test_open_needs_show_names_and_what_is_left(api: ReadOnlyApi) -> None:
    needs = {n["need_id"]: n for n in tools_for(api).list_open_needs()}
    assert set(needs) == {"ned_9", "ned_10", "ned_11", "ned_1"}
    assert needs["ned_11"]["meals_still_needed"] == 50 and needs["ned_11"]["site"] == "Shelter 11"
    assert needs["ned_1"]["meals_still_needed"] is None


def test_one_map_state_read_per_question(api: ReadOnlyApi, rec: Recorder) -> None:
    tools = tools_for(api)
    tools.list_open_needs(), tools.list_uncovered_cases(), tools.shelters_without_food_tonight(), tools.food_at_risk()
    assert rec.paths == ["/map/state"]


@pytest.mark.parametrize("question", ["Which shelters have no food tonight?", "आज रात किन शेल्टर में खाना नहीं है?"])
def test_answers_the_food_question_without_a_model(api: ReadOnlyApi, question: str) -> None:
    out = ask(question, api, model=None, tools=tools_for(api))
    assert out["source"] == "tools"
    assert "Shelter 10 (60 meals)" in out["answer"] and "Shelter 11 (50 meals)" in out["answer"]
    assert "Shelter 9" not in out["answer"]


def test_answers_food_at_risk_and_cases_without_a_model(api: ReadOnlyApi) -> None:
    risk = ask("Is any food about to go to waste?", api, model=None, tools=tools_for(api))["answer"]
    assert "dal, rice (30 portions, 40 min left)" in risk
    cases = ask("Which reports have nobody on the way?", api, model=None, tools=tools_for(api))["answer"]
    assert "cas_2" in cases and "cas_1" not in cases


def test_model_failure_falls_back_to_tools(api: ReadOnlyApi) -> None:
    class Broken:
        pass  # not a Strands model: building or running the agent fails

    out = ask("which shelters have no food?", api, model=Broken(), tools=tools_for(api))
    assert out["source"] == "tools" and "Shelter 10" in out["answer"]


def test_unknown_question_without_model(api: ReadOnlyApi) -> None:
    assert direct_answer("what is the weather?", tools_for(api)) is None
    assert "unavailable" in ask("what is the weather?", api, model=None)["answer"]


def test_read_only_by_construction(api: ReadOnlyApi, rec: Recorder) -> None:
    public = {m for m in dir(api) if not m.startswith("_")}
    assert public == {"get", "base_url", "timeout_s"}
    tools = tools_for(api)
    tools.list_open_needs(), tools.get_metrics("2026-12-19")
    assert rec.paths == ["/map/state", "/metrics/night?date=2026-12-19"]
    for bad in ("/../admin", "map/state", "/map/state?x=1"):
        with pytest.raises(ValueError):
            api.get(bad)


def test_agent_has_exactly_the_five_read_tools(api: ReadOnlyApi) -> None:
    from strands.models.gemini import GeminiModel

    agent = make_agent(tools_for(api), GeminiModel(client_args={"api_key": "x"}, model_id="m"))
    assert sorted(agent.tool_names) == [
        "food_at_risk",
        "get_metrics",
        "list_open_needs",
        "list_uncovered_cases",
        "shelters_without_food_tonight",
    ]


def test_missing_key_parameter_answers_from_data(api: ReadOnlyApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")

    def missing() -> str:
        raise RuntimeError("ParameterNotFound")

    monkeypatch.setattr(coordinator, "gemini_key", missing)
    out = ask("Which shelters have no food tonight?", api)
    assert out["source"] == "tools" and "Shelter 10" in out["answer"]


def test_cache_mode_never_builds_a_model(api: ReadOnlyApi, monkeypatch: pytest.MonkeyPatch) -> None:
    """#13: with AI_MODE=cache no AI service is called, the assistant included."""
    monkeypatch.setenv("AI_MODE", "cache")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "would-be-used-if-live")
    assert coordinator.make_model() is None
    out = ask("Which shelters have no food tonight?", api, tools=tools_for(api))
    assert out["source"] == "tools" and "Shelter 10 (60 meals)" in out["answer"]
    assert "unavailable" in ask("what is the weather?", api)["answer"]


def test_core_api_down_is_a_clear_answer_not_a_crash() -> None:
    def down(path: str) -> Any:
        raise OSError("HTTP 401")

    out = ask("Which shelters have no food tonight?", ReadOnlyApi("http://x", getter=down), model=None)
    assert out["source"] == "unavailable" and "unavailable" in out["answer"]


# --------------------------------------------------------------------------- Lambda handler
def http_event(body: Any, groups: Any = "[coordinator]") -> dict[str, Any]:
    return {
        "headers": {"Authorization": "Bearer id-token"},
        "requestContext": {"authorizer": {"jwt": {"claims": {"cognito:groups": groups}}}},
        "body": body if isinstance(body, str) else json.dumps(body),
    }


def test_handler_only_lets_coordinators_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORE_API_BASE", "http://core")
    assert agent_handler.handler(http_event({"question": "hi"}, groups="[volunteer]"), None)["statusCode"] == 403
    assert agent_handler.handler({"body": json.dumps({"question": "hi"})}, None)["statusCode"] == 403


@pytest.mark.parametrize("body", ["{}", "not json", "[]", {"question": "x" * 501}, {"question": "  "}])
def test_handler_rejects_bad_questions(monkeypatch: pytest.MonkeyPatch, body: Any) -> None:
    monkeypatch.setenv("CORE_API_BASE", "http://core")
    resp = agent_handler.handler(http_event(body), None)
    assert resp["statusCode"] == 400 and json.loads(resp["body"])["error"]["code"] == "INVALID_QUESTION"


def test_handler_passes_the_callers_token_to_core(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORE_API_BASE", "http://core")
    seen: dict[str, Any] = {}

    def fake_ask(question: str, api: ReadOnlyApi) -> dict[str, Any]:
        seen["question"], seen["token"], seen["base"] = question, api._token, api.base_url
        return {"answer": "ok", "tools_used": [], "source": "tools"}

    monkeypatch.setattr(agent_handler, "ask", fake_ask)
    resp = agent_handler.handler(http_event({"question": "food?"}, groups=["admin"]), None)
    assert resp["statusCode"] == 200 and json.loads(resp["body"])["answer"] == "ok"
    assert seen == {"question": "food?", "token": "Bearer id-token", "base": "http://core"}


@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="needs a Gemini key")
def test_live_gemini_agent(api: ReadOnlyApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    out = ask("Which shelters have no food tonight?", api, tools=tools_for(api))
    assert out["source"] == "gemini", out
    assert "10" in out["answer"] and "11" in out["answer"]
