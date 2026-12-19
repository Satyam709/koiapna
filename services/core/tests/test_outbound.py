"""Calls that leave the process: Step Functions, AppSync, the AI Lambdas, CloudWatch, SSM, email."""

from __future__ import annotations

import io
import json
from datetime import timedelta
from typing import Any

import boto3
import pytest
from conftest import ROOT, START, Clock, need_items
from garmahat_contracts import fixtures
from garmahat_contracts.ai import TriageRequest
from garmahat_contracts.events import Event, EventType
from garmahat_contracts.models import Item
from local_workflow import LocalWorkflow

from garmahat_core import clock, config, custody, dispatch, notify, stepfn, sweep, tasks, telemetry, weather
from garmahat_core.ai_client import AiUnavailable, LambdaAiClient, from_env
from garmahat_core.db import Repo

NIGHT: list[Event] = fixtures.validate("events_night.json")


# --------------------------------------------------------------------------- Step Functions
def test_workflow_starts_once_per_task_version(monkeypatch: pytest.MonkeyPatch) -> None:
    sfn = boto3.client("stepfunctions", region_name="us-east-1")
    definition = (ROOT / "services/core/statemachine/task_workflow.asl.json").read_text()
    definition = definition.replace("${WorkflowFunctionArn}", "arn:aws:lambda:us-east-1:123456789012:function:x")
    role = "arn:aws:iam::123456789012:role/x"
    arn = sfn.create_state_machine(name="t", definition=definition, roleArn=role)["stateMachineArn"]
    monkeypatch.setenv("TASK_WORKFLOW_ARN", arn)
    stepfn.start("tsk_01", 0)
    stepfn.start("tsk_01", 0)  # a retry must not run a second workflow
    stepfn.start("tsk_01", 3)
    names = {e["name"] for e in sfn.list_executions(stateMachineArn=arn)["executions"]}
    assert names == {"tsk_01-v0", "tsk_01-v3"}


def test_a_workflow_problem_never_fails_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TASK_WORKFLOW_ARN", "arn:aws:states:us-east-1:123456789012:stateMachine:none")
    stepfn.start("tsk_01", 0)
    stepfn.answer("not-a-token", "claimed")
    stepfn.answer(None, "claimed")


def test_the_exceptions_we_expect_exist() -> None:
    known = config.client("stepfunctions", read_timeout=5).exceptions
    for name in ("ExecutionAlreadyExists", "TaskTimedOut", "InvalidToken", "TaskDoesNotExist"):
        assert issubclass(getattr(known, name), Exception)


def test_sweep_restarts_a_task_whose_workflow_was_lost(
    flow: LocalWorkflow, seeded: Repo, now: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stepfn, "start", lambda *a: None)  # the start call is lost
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    monkeypatch.setattr(stepfn, "start", flow.start)
    now.advance(minutes=10)
    sweep.run(seeded)
    (row,) = tasks.live(seeded)
    assert row.value.offered_to is not None


# --------------------------------------------------------------------------- AppSync
class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self


def test_map_event_is_signed_and_matches_the_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    def urlopen(request: Any, timeout: float) -> _Response:
        seen.append(request)
        return _Response(b'{"data": {}}')

    monkeypatch.setenv("MAP_EVENTS_URL", "https://example.appsync-api.us-east-1.amazonaws.com/graphql")
    monkeypatch.setattr(notify.urllib.request, "urlopen", urlopen)
    evt = next(e for e in NIGHT if e.type is EventType.TASK_CLAIMED)
    notify.publish_map_event(evt)
    (request,) = seen
    assert request.headers["Authorization"].startswith("AWS4-HMAC-SHA256")
    assert "/appsync/aws4_request" in request.headers["Authorization"]
    variables = json.loads(request.data)["variables"]
    assert json.loads(variables.pop("payload")) == evt.model_dump(mode="json")["payload"]
    schema = (ROOT / "contracts/appsync/schema.graphql").read_text()
    assert all(f"{name}:" in schema for name in variables)


def test_map_outage_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*args: Any, **kwargs: Any) -> None:
        raise TimeoutError

    monkeypatch.setenv("MAP_EVENTS_URL", "https://example.test/graphql")
    monkeypatch.setattr(notify.urllib.request, "urlopen", down)
    notify.publish_map_event(NIGHT[0])


# --------------------------------------------------------------------------- AI Lambdas
class _Lambda:
    def __init__(self, payload: bytes, error: str | None = None) -> None:
        self.payload, self.error = payload, error
        self.calls: list[dict[str, Any]] = []

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        out: dict[str, Any] = {"Payload": io.BytesIO(self.payload)}
        return {**out, "FunctionError": self.error} if self.error else out


def _serve(monkeypatch: pytest.MonkeyPatch, fake: _Lambda) -> LambdaAiClient:
    monkeypatch.setattr(config, "client", lambda *a, **k: fake)
    return LambdaAiClient("dev")


def test_lambda_client_calls_the_contract_name_with_a_contract_body(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _Lambda(json.dumps(fixtures.load_raw("ai_triage_high.json")).encode())
    client = _serve(monkeypatch, fake)
    request = fixtures.load("ai_triage_request.json", TriageRequest)
    assert client.triage(request).triage.risk.value == "HIGH"
    (call,) = fake.calls
    assert call["FunctionName"] == "garmahat-ai-triage-dev"
    assert TriageRequest.model_validate_json(call["Payload"]) == request


@pytest.mark.parametrize("fake", [_Lambda(b"{}", "Unhandled"), _Lambda(b'{"nope": 1}'), _Lambda(b"<html>")])
def test_any_ai_trouble_becomes_ai_unavailable(monkeypatch: pytest.MonkeyPatch, fake: _Lambda) -> None:
    with pytest.raises(AiUnavailable):
        _serve(monkeypatch, fake).item_check("raw/x.jpg")


def test_ai_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    assert type(from_env()).__name__ == "FakeAiClient"
    monkeypatch.setenv("AI_MODE", "cache")
    assert isinstance(from_env(), LambdaAiClient)


# --------------------------------------------------------------------------- metrics, SSM, email, weather
def test_metrics_for_the_fixture_night(capsys: pytest.CaptureFixture[str]) -> None:
    totals: dict[str, float] = {}
    for evt in NIGHT:
        telemetry.record(evt)
        for name, value in telemetry.metrics_for(evt).items():
            totals[name] = totals.get(name, 0) + value
    assert totals == {"BlanketsDelivered": 31, "MealsExpired": 40, "DeclinedHelped": 1}
    line = json.loads(capsys.readouterr().out.splitlines()[0])
    assert line["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "Garmahat"
    with pytest.raises(ValueError, match="unknown metric"):
        telemetry.emit("Typo", 1)


def test_allow_list_comes_from_ssm_without_the_placeholder(monkeypatch: pytest.MonkeyPatch) -> None:
    ssm = boto3.client("ssm", region_name="us-east-1")
    ssm.put_parameter(Name="/t/sms", Type="StringList", Value="+910000000000,+10000000007")
    monkeypatch.setenv("SMS_ALLOW_LIST_PARAM", "/t/sms")
    assert notify.allow_list() == ["+10000000007"]
    assert notify.resolve_alias("team-phone-1") == "+10000000007"


def test_email_and_alerts(monkeypatch: pytest.MonkeyPatch) -> None:
    target = {"channel": "email", "to": "donor@example.org"}
    assert notify.donor(target, "s", "t") is False  # no sender configured
    boto3.client("ses", region_name="us-east-1").verify_email_identity(EmailAddress="desk@example.org")
    monkeypatch.setenv("SENDER_EMAIL", "desk@example.org")
    assert notify.donor(target, "s", "t") is True
    assert notify.donor(None, "s", "t") is False
    topic = boto3.client("sns", region_name="us-east-1").create_topic(Name="t")["TopicArn"]
    monkeypatch.setenv("ALERTS_TOPIC_ARN", topic)
    notify.alert("subject", "text")


def test_weather_outage_assumes_a_winter_night(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*args: Any, **kwargs: Any) -> None:
        raise TimeoutError

    assert weather.current() == (4.0, 5.0)  # pinned
    monkeypatch.delenv("WEATHER_TEMP_C")
    monkeypatch.setattr(weather, "_cache", None)
    monkeypatch.setattr(weather.urllib.request, "urlopen", down)
    assert weather.current() == weather.FALLBACK


# --------------------------------------------------------------------------- small pieces
def test_best_fit_fills_the_load_whatever_the_order() -> None:
    item = fixtures.load("item_received.json", Item)
    bags = [item.model_copy(update={"quantity": q, "item_code": f"GM-AAA{i}"}) for i, q in enumerate((12, 8, 10))]
    assert [b.quantity for b in custody.best_fit(bags, 10)] == [10]
    assert [b.quantity for b in custody.best_fit(bags, 20)] == [12, 8]
    assert custody.best_fit(bags, 7) == []
    assert custody.best_fit([], 5) == []


def test_clock_is_whole_seconds_and_ids_increase() -> None:
    assert clock.now().microsecond == 0
    ids = [clock.new_event_id() for _ in range(500)]
    assert ids == sorted(ids)
    assert clock.iso(START + timedelta(hours=1)) == "2026-12-17T18:30:00Z"
