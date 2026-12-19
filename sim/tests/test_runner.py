"""The replay Lambda's guards: real-clock pacing and never emptying the tables twice."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from garmahat_contracts.api import ReplayStatus
from garmahat_contracts.enums import ReplayState

from garmahat_sim import runner
from garmahat_sim.runner import RealClock


def test_clock_counts_api_time_toward_the_minute() -> None:
    now = [100.0]
    slept: list[float] = []

    def sleep(s: float) -> None:
        slept.append(s)
        now[0] += s

    clock = RealClock(20, monotonic=lambda: now[0], sleep=sleep)  # one scenario minute = 3 s
    now[0] += 1.0  # the minute's API calls took 1 s
    clock.advance(1)
    now[0] += 5.0  # a slow minute: 5 s of calls, already past the next mark
    clock.advance(1)
    clock.advance(1)
    assert slept == [2.0, 1.0]  # 3 s minus 1 s; then none (8 s > 6 s); then 8 s -> 9 s
    assert now[0] == pytest.approx(109.0)


class FakeRepo:
    def __init__(self, row: ReplayStatus) -> None:
        self.row = row
        self.puts: list[Any] = []

    def get(self, _kind: Any, _key: str) -> ReplayStatus:
        return self.row

    def put(self, item: Any) -> None:
        self.puts.append(item)


@pytest.mark.parametrize("state", [ReplayState.failed, ReplayState.done])
def test_a_retried_invoke_does_not_touch_the_tables(monkeypatch: pytest.MonkeyPatch, state: ReplayState) -> None:
    from garmahat_core import deps

    row = ReplayStatus(replay_id="rpl_01", status=state, speed=20, seed=42, started_at=datetime.now(UTC),
                       finished_at=datetime.now(UTC), progress=1.0, invariants=None, error=None)  # fmt: skip
    repo = FakeRepo(row)
    monkeypatch.setenv("STAGE", "demo")
    monkeypatch.setattr(deps, "get", lambda: type("D", (), {"repo": repo})())

    def boom(*_a: Any, **_k: Any) -> None:
        raise AssertionError("the tables were reset")

    monkeypatch.setattr(runner, "reset_tables", boom)
    assert runner.handler({"replay_id": "rpl_01"}, None) == {"status": state.value, "skipped": True}
    assert repo.puts == []


def test_refuses_outside_the_demo_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGE", "dev")
    with pytest.raises(RuntimeError, match="demo stage"):
        runner.handler({"replay_id": "rpl_01"}, None)
