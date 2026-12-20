from __future__ import annotations

import copy
import json
import os
from datetime import UTC, datetime
from typing import Any

import pytest
from garmahat_contracts import fixtures
from garmahat_contracts.models import Case

from garmahat_ai import coordinator
from garmahat_ai.coordinator import ReadOnlyApi, ReadTools, ask, direct_answer, make_agent
from garmahat_ai.handlers import agent as agent_handler

NOW = datetime(2026, 12, 19, 17, 0, tzinfo=UTC)  # 22:30 IST, night_of 2026-12-19


def _variant(base: dict[str, Any], case_id: str, risk: str, score: int, reported_at: str) -> dict[str, Any]:
    """A contract fixture case with another risk (the fixtures are all HIGH), checked against Case."""
    case = copy.deepcopy(base) | {"case_id": case_id, "status": "new", "reported_at": reported_at}
    case["triage"] |= {"risk": risk, "score": score, "escalate_child": False}
    return Case.model_validate(case).model_dump(mode="json")


FIXTURE_CASES: list[dict[str, Any]] = fixtures.load_raw("cases.json")  # cas_01..03, all HIGH 7
CASES = [
    *FIXTURE_CASES,
    _variant(FIXTURE_CASES[1], "cas_low", "LOW", 1, "2026-12-17T19:00:00Z"),
    _variant(FIXTURE_CASES[1], "cas_medium", "MEDIUM", 4, "2026-12-17T19:30:00Z"),
    {**FIXTURE_CASES[0], "case_id": "cas_closed", "status": "closed"},
]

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
        {"task_id": "t3", "kind": "outreach", "need_id": "ned_o", "case_id": "cas_01", "status": "claimed"},
    ],
    "cases": CASES,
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


def test_uncovered_cases_highest_risk_first_without_positions(api: ReadOnlyApi) -> None:
    cases = tools_for(api).list_uncovered_cases()
    # cas_01 has a van on the way; HIGH first (same score: oldest first), then MEDIUM, then LOW
    assert [(c["case_id"], c["risk"]) for c in cases] == [
        ("cas_02", "HIGH"),
        ("cas_03", "HIGH"),
        ("cas_medium", "MEDIUM"),
        ("cas_low", "LOW"),
    ]
    assert cases[0]["score"] == 7 and cases[0]["child"] is True
    assert all(not {"lat", "lng", "geohash", "note"} & set(c) for c in cases)  # where a person sleeps stays out


def _only_offered(kind: str, **ids: str) -> dict[str, Any]:
    """STATE where one task exists and no volunteer has accepted it yet."""
    return {**STATE, "tasks": [{"task_id": "t_offer", "kind": kind, "status": "offered", **ids}]}


def test_an_offered_task_does_not_cover_a_case() -> None:
    state = _only_offered("outreach", need_id="ned_o", case_id="cas_01")
    api = ReadOnlyApi("http://core", getter=lambda path: state)
    assert "cas_01" in [c["case_id"] for c in tools_for(api).list_uncovered_cases()]


def test_an_offered_task_is_not_food_on_the_way() -> None:
    state = _only_offered("meals", need_id="ned_10")
    api = ReadOnlyApi("http://core", getter=lambda path: state)
    assert "Shelter 10" in [s["name"] for s in tools_for(api).shelters_without_food_tonight()]


def test_no_food_at_risk_answer_does_not_claim_a_volunteer() -> None:
    api = ReadOnlyApi("http://core", getter=lambda path: {**STATE, "food_lots": []})
    answer = ask("Is any food about to go to waste?", api, model=None, tools=tools_for(api))["answer"]
    assert answer == "No unassigned cooked food is close to its safe-until time."  # allocated may only be offered


def test_every_tool_runs_on_the_contract_map_state_and_leaks_no_position() -> None:
    state = fixtures.load_raw("map_state.json")
    api = ReadOnlyApi("http://core", getter=lambda path: state)
    tools = ReadTools(api, now=lambda: datetime(2026, 12, 17, 20, 15, tzinfo=UTC))
    uncovered = tools.list_uncovered_cases()
    assert [(c["case_id"], c["risk"]) for c in uncovered] == [("cas_02", "HIGH"), ("cas_03", "HIGH")]  # cas_01: tsk_03
    outputs = [uncovered, tools.list_open_needs(), tools.shelters_without_food_tonight(), tools.food_at_risk(60)]
    assert '"lat"' not in json.dumps(outputs) and '"lng"' not in json.dumps(outputs)
    assert tools.shelters_without_food_tonight() == []  # ned_02's meals are on the way (tsk_02 claimed)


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
    assert "cas_02 (HIGH)" in cases and "cas_01" not in cases
    assert cases.index("cas_02") < cases.index("cas_medium") < cases.index("cas_low")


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
    assert rec.paths == ["/map/state", "/metrics/night?night_of=2026-12-19"]
    for bad in ("/../admin", "map/state", "/map/state?x=1"):
        with pytest.raises(ValueError):
            api.get(bad)


def test_agent_has_exactly_the_five_read_tools(api: ReadOnlyApi) -> None:
    from strands.models.openai import OpenAIModel

    agent = make_agent(tools_for(api), OpenAIModel(client_args={"api_key": "x"}, model_id="m"))
    assert sorted(agent.tool_names) == [
        "food_at_risk",
        "get_metrics",
        "list_open_needs",
        "list_uncovered_cases",
        "shelters_without_food_tonight",
    ]


def test_get_metrics_asks_core_for_the_night_by_night_of(api: ReadOnlyApi, rec: Recorder) -> None:
    tools = tools_for(api)
    tools.get_metrics("2026-12-10"), tools.get_metrics(None)
    assert rec.paths == ["/metrics/night?night_of=2026-12-10", "/metrics/night"]  # core ignores ?date=


def test_the_model_knows_which_night_tonight_is(api: ReadOnlyApi) -> None:
    from strands.models.openai import OpenAIModel

    agent = make_agent(tools_for(api), OpenAIModel(client_args={"api_key": "x"}, model_id="m"))
    assert "Tonight's night_of is 2026-12-19 (Saturday)" in agent.system_prompt


def test_openrouter_model_keeps_data_collection_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("OPENROUTER_MODELS", "mistralai/mistral-5-nano, google/gemini-3.5-flash-lite")
    model = coordinator.make_model()
    config = model.get_config()
    assert config["model_id"] == "mistralai/mistral-5-nano"
    extra = config["params"]["extra_body"]
    assert extra["provider"] == {"data_collection": "deny"}
    assert extra["models"] == ["mistralai/mistral-5-nano", "google/gemini-3.5-flash-lite"]
    assert model.client_args["base_url"] == "https://openrouter.ai/api/v1" and model.client_args["max_retries"] == 0


def test_missing_key_parameter_answers_from_data(api: ReadOnlyApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    def missing() -> str:
        raise RuntimeError("ParameterNotFound")

    monkeypatch.setattr(coordinator, "openrouter_key", missing)
    assert coordinator.make_model() is None
    out = ask("Which shelters have no food tonight?", api)
    assert out["source"] == "tools" and "Shelter 10" in out["answer"]


def test_cache_mode_never_builds_a_model(api: ReadOnlyApi, monkeypatch: pytest.MonkeyPatch) -> None:
    """#13: with AI_MODE=cache no AI service is called, the assistant included."""
    monkeypatch.setenv("AI_MODE", "cache")
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "would-be-used-if-live")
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


@pytest.mark.skipif(not os.environ.get("OPENROUTER_API_KEY"), reason="needs an OpenRouter key")
def test_live_openrouter_agent(api: ReadOnlyApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    out = ask("Which shelters have no food tonight?", api, tools=tools_for(api))
    assert out["source"] == "openrouter", out
    assert "10" in out["answer"] and "11" in out["answer"]
