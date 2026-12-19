"""Run the replay in memory: core's real API, engine and LocalWorkflow on moto, with a virtual clock.

    python -m garmahat_sim.local            # prints the night and the invariants; exits 1 on failure

Needs ``services/core`` installed (``make -C sim install``); uses core's local AWS helpers.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .replay import Replay, ReplayResult
from .scenario import Scenario, load
from .stage import seed_records
from .transport import InProcess

CORE_SCRIPTS = Path(__file__).resolve().parents[2] / "services" / "core" / "scripts"


class VirtualClock:
    """One scenario minute = advance core's clock, tick the local workflow, run the sweeper."""

    def __init__(self, start: datetime, repo: Any, flow: Any, sweep: Any) -> None:
        self.at, self.repo, self.flow, self.sweep = start, repo, flow, sweep

    def now(self) -> datetime:
        return self.at

    def advance(self, minutes: int) -> None:
        for _ in range(minutes):
            self.at += timedelta(minutes=1)
            self.flow.tick()
            self.sweep.run(self.repo)
            forget_moto_instances()


def forget_moto_instances() -> None:
    """moto lists every model object it ever creates (for its dashboard), including the full table copy
    it makes for each TransactWriteItems rollback. Over a night that is thousands of table copies (GBs).
    The backend still holds the live tables, so dropping the list loses nothing."""
    from moto.core.model_instances import reset_model_data

    reset_model_data()


def run_local(scenario: Scenario | None = None, log: Any = print, after: Any = None, **ai_answers: str) -> ReplayResult:
    if str(CORE_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(CORE_SCRIPTS))
    import local_aws
    from garmahat_core import clock, deps, invariants, notify, sweep
    from garmahat_core.ai_client import FakeAiClient
    from garmahat_core.db import Repo
    from local_workflow import LocalWorkflow

    sc = scenario or load()
    local_aws.install_environment()
    notify.logger.setLevel("ERROR")
    original_now = clock.now
    with local_aws.fake_aws():
        repo = Repo(publisher=lambda _evt: None)
        deps.override(deps.Deps(repo=repo, ai=FakeAiClient(None, **ai_answers)))
        virtual = VirtualClock(sc.start, repo, None, sweep)
        clock.now = virtual.now
        try:
            for record in seed_records(sc, sc.start):
                repo.put(record)
            virtual.flow = LocalWorkflow(repo).install()
            replay = Replay(InProcess(), sc, virtual, invariants=lambda: invariants.check(repo), log=log)
            result = replay.run()
            for id_ in invariants.unresolved(repo)[:20]:
                log(f"  unresolved: {id_}")
            if after is not None:
                after(repo)
            return result
        finally:
            clock.now = original_now
            deps.override(None)


def main() -> int:
    result = run_local()
    print(f"{result.minutes} scenario minutes, {result.calls} API calls")
    for err in result.errors[:20]:
        print(f"ERROR {err}")
    print(result.line())
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
