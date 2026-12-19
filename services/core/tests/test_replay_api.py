"""OPS-3 endpoints: POST /replay/start (demo stage only) and GET /replay/{replay_id}."""

from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import Api
from garmahat_contracts import fixtures
from garmahat_contracts.api import ReplayStatus
from garmahat_contracts.enums import ReplayState

from garmahat_core import config
from garmahat_core.db import Repo


class FakeLambda:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = False

    def invoke(self, **kw: Any) -> dict[str, Any]:
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("TooManyRequestsException")
        return {"StatusCode": 202}


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> FakeLambda:
    monkeypatch.setenv("STAGE", "demo")
    monkeypatch.setenv("REPLAY_FUNCTION", "garmahat-core-replay-demo")
    monkeypatch.setenv("TIME_SCALE", "20")
    fake = FakeLambda()
    real = config.client
    monkeypatch.setattr(config, "client", lambda name, **kw: fake if name == "lambda" else real(name, **kw))
    return fake


def test_start_runs_the_replay_lambda_asynchronously(api: Api, repo: Repo, demo: FakeLambda) -> None:
    reply = api("POST", "/replay/start", fixtures.load_raw("replay_start_request.json"), key="replay-key-0001")
    assert reply.status == 202 and reply.json["status"] == "running"
    replay_id = reply.json["replay_id"]
    (call,) = demo.calls
    assert call["InvocationType"] == "Event" and call["FunctionName"] == "garmahat-core-replay-demo"
    assert json.loads(call["Payload"])["replay_id"] == replay_id
    status = api("GET", f"/replay/{replay_id}")
    assert status.status == 200
    assert ReplayStatus.model_validate(status.json).status is ReplayState.running


def test_only_on_the_demo_stage(api: Api) -> None:
    reply = api("POST", "/replay/start", {"speed": 20}, key="replay-key-0002")
    assert reply.status == 403
    assert reply.json["error"]["code"] == "NOT_DEMO_STAGE"


def test_one_replay_at_a_time(api: Api, repo: Repo, demo: FakeLambda) -> None:
    first = api("POST", "/replay/start", {"speed": 20}, key="replay-key-0003")
    assert first.status == 202
    again = api("POST", "/replay/start", {"speed": 20}, key="replay-key-0004")
    assert again.status == 409 and again.json["error"]["code"] == "REPLAY_ALREADY_RUNNING"
    assert again.json["error"]["details"] == {"replay_id": first.json["replay_id"]}  # the console links to it
    assert len(demo.calls) == 1


def test_speed_must_match_the_stage_time_scale(api: Api, demo: FakeLambda) -> None:
    reply = api("POST", "/replay/start", {"speed": 12}, key="replay-key-0005")
    assert reply.status == 422 and reply.json["error"]["details"]["fields"]["speed"] == "must be 20 on this stage"
    assert demo.calls == []


def test_a_failed_start_does_not_block_the_next_one(api: Api, repo: Repo, demo: FakeLambda) -> None:
    demo.fail = True
    assert api("POST", "/replay/start", {"speed": 20}, key="replay-key-0006").status == 500
    (row,) = repo.scan(ReplayStatus)
    assert row.status is ReplayState.failed and row.finished_at is not None
    demo.fail = False
    assert api("POST", "/replay/start", {"speed": 20}, key="replay-key-0007").status == 202


def test_finished_replay_reports_its_invariants(api: Api, repo: Repo) -> None:
    done = ReplayStatus.model_validate(fixtures.load_raw("replay_status_done.json"))
    repo.put(done)
    reply = api("GET", f"/replay/{done.replay_id}")
    assert ReplayStatus.model_validate(reply.json) == done


def test_unknown_replay_is_404(api: Api) -> None:
    assert api("GET", "/replay/rpl_nope").status == 404
