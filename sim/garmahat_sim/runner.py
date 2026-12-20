"""The replay Lambda (garmahat-core-replay-<stage>), started by POST /replay/start on the demo stage.

1. refuses unless STAGE == demo (it empties every table of the stage);
2. empties the tables and seeds the fixture orgs, sites and vans;
3. plays the scenario over HTTP against the stage's API with the seeded test logins, at ``speed``
   (the core stage's TimeScale must match: 20 makes the 180 s claim wait 9 s);
4. writes progress and the invariants to the Replays table (``GET /replay/{id}`` reads it).

Invariants are computed from the tables with core's own ``invariants.check``, so they hold for the
replay whatever the time of day. Stops cleanly a minute before the Lambda's own timeout.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Any

from .replay import Replay
from .scenario import generate, load
from .stage import reset_tables, seed_records
from .transport import Http


class RealClock:
    """Scenario minute t starts at ``start + t * 60 / speed`` real seconds: API time counts toward
    the minute instead of adding to it, so the run takes about duration * 60 / speed seconds."""

    def __init__(self, speed: float, monotonic: Any = time.monotonic, sleep: Any = time.sleep) -> None:
        self.speed, self._monotonic, self._sleep = speed, monotonic, sleep
        self._start = monotonic()
        self._minutes = 0

    def now(self) -> datetime:
        return datetime.now(UTC).replace(microsecond=0)

    def advance(self, minutes: int) -> None:
        self._minutes += minutes
        wait = self._start + self._minutes * 60 / self.speed - self._monotonic()
        if wait > 0:
            self._sleep(wait)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    import boto3
    from garmahat_contracts.api import ReplayStatus
    from garmahat_contracts.enums import ReplayState
    from garmahat_core import deps, invariants

    if os.environ.get("STAGE") != "demo":
        raise RuntimeError("the replay empties the stage's tables: it only runs on the demo stage")
    repo = deps.get().repo
    replay_id, speed, seed = str(event["replay_id"]), float(event.get("speed", 20)), int(event.get("seed", 42))
    status = repo.get(ReplayStatus, replay_id)
    if status.status is not ReplayState.running:  # a retried or stale invoke must not empty the tables again
        print(f"replay {replay_id} is {status.status.value}, not running: nothing to do")
        return {"status": status.status.value, "skipped": True}

    def save(**changes: Any) -> None:
        nonlocal status
        status = status.model_copy(update=changes)
        repo.put(status)

    try:
        tables = {k: v for k, v in os.environ.items() if k.startswith("TABLE_")}
        reset_tables(boto3.client("dynamodb"), tables)
        scenario = load() if seed == 42 else generate(seed)
        for record in seed_records(scenario, datetime.now(UTC)):
            repo.put(record)
        last = [0.0]

        def progress(p: float) -> None:
            if p - last[0] >= 0.05:
                last[0] = p
                save(progress=round(p, 2))

        def out_of_time() -> bool:
            return context is not None and context.get_remaining_time_in_millis() < 60_000

        replay = Replay(Http(), scenario, RealClock(speed), invariants=lambda: invariants.check(repo),
                        progress=progress, stop=out_of_time)  # fmt: skip
        result = replay.run()
        save(
            status=ReplayState.done if result.passed else ReplayState.failed,
            finished_at=datetime.now(UTC),
            progress=1.0,
            invariants=result.invariants,
            error=None if result.passed else "; ".join(result.errors[:5]) or "an invariant failed",
        )
        print(result.line())
        return {"status": status.status.value, "invariants": result.invariants.model_dump()}
    except Exception as exc:
        save(status=ReplayState.failed, finished_at=datetime.now(UTC), error=type(exc).__name__)
        raise
