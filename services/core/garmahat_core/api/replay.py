"""OPS-3: "Replay a cold night", public on the demo stage only (the run empties its tables)."""

from __future__ import annotations

import json
from datetime import timedelta

from garmahat_contracts.api import ReplayStarted, ReplayStartRequest, ReplayStatus
from garmahat_contracts.enums import ReplayState
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.ids import new_id

from .. import clock, config, deps
from .errors import ApiError
from .http import json_body, route

RUN_LIMIT = timedelta(minutes=16)  # the replay Lambda times out at 15; older "running" rows are dead


@route("POST", "/replay/start")
def start_replay() -> ReplayStarted:
    if config.stage() != "demo":
        raise ApiError(ErrorCode.NOT_DEMO_STAGE, "The replay only runs on the demo stage.")
    req = json_body(ReplayStartRequest)
    repo, now = deps.get().repo, clock.now()
    running = [r for r in repo.scan(ReplayStatus) if r.status is ReplayState.running and now - r.started_at < RUN_LIMIT]
    if running:
        raise ApiError(ErrorCode.REPLAY_ALREADY_RUNNING, "A replay is already running. Watch it instead.")
    status = ReplayStatus(
        replay_id=new_id("rpl"),
        status=ReplayState.running,
        speed=req.speed,
        seed=req.seed,
        started_at=now,
        finished_at=None,
        progress=0.0,
        invariants=None,
        error=None,
    )
    repo.put(status)
    payload = {"replay_id": status.replay_id, "speed": req.speed, "seed": req.seed}
    config.client("lambda").invoke(
        FunctionName=config.env("REPLAY_FUNCTION"), InvocationType="Event", Payload=json.dumps(payload).encode()
    )
    return ReplayStarted(replay_id=status.replay_id, status=status.status)


@route("GET", "/replay/{replay_id}")
def get_replay(replay_id: str) -> ReplayStatus:
    return deps.get().repo.get(ReplayStatus, replay_id)
