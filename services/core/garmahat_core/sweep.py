"""Every minute: finish what events missed, so every record ends in a terminal state.

Each pass is idempotent and one bad record never stops the rest.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from garmahat_contracts.enums import CaseStatus, NeedStatus, NeedType, TaskStatus
from garmahat_contracts.models import Case, FoodLot, Need
from garmahat_contracts.rules import CLAIM_WAIT_SECONDS

from . import clock, deps, dispatch, lots, needs, outreach, replanner, stepfn, tasks, workflow
from .db import Repo, retrying
from .notify import logger

REVIEW_MINUTES = 10  # an unreviewed "possible duplicate" must not leave a person waiting


def _each(what: str, ids: list[str], fn: Callable[[str], object]) -> None:
    for id_ in ids:
        try:
            fn(id_)
        except Exception:
            logger.exception("sweep step failed", extra={"step": what, "id": id_})


def expire_tasks(repo: Repo) -> None:
    now = clock.now()
    late_food = [
        r.value.task_id for r in tasks.live(repo) if r.value.safe_until is not None and now > r.value.safe_until
    ]
    _each("food", late_food, lambda t: tasks.expire(repo, t, "The food passed its safe-until time."))
    waiting = tasks.live(repo, TaskStatus.escalated)
    late = [r.value.task_id for r in waiting if now > r.value.deadline]
    _each("escalated", late, lambda t: tasks.expire(repo, t, "Nobody could take it before the deadline."))


def restart_lost_workflows(repo: Repo) -> None:
    """A task still on offer long after anything happened to it has no workflow looking after it."""
    quiet = clock.now() - timedelta(seconds=2 * workflow.scaled(CLAIM_WAIT_SECONDS) + 60)
    lost = [r.value for r in tasks.live(repo, TaskStatus.offered) if r.value.updated_at < quiet]
    _each(
        "restart", [t.task_id for t in lost], lambda t: stepfn.start(t, next(x.version for x in lost if x.task_id == t))
    )


def close_needs(repo: Repo) -> None:
    """Past its deadline with nothing on the way: expired. An unhelped person's case closes only in the morning."""

    def close(need_id: str) -> None:
        def attempt() -> None:
            row = repo.get_row(Need, need_id)
            if row.value.status not in needs.ACTIVE or needs.allocated(row):
                return
            tx = repo.tx()
            needs.save_in(tx, row, {"status": NeedStatus.expired})
            tx.commit()
            if row.value.type is NeedType.outreach and row.value.case_id:
                outreach.close_unhelped(repo, row.value.case_id)

        retrying(attempt)

    now = clock.now()
    _each("needs", [r.value.need_id for r in needs.active(repo) if r.value.deadline <= now], close)


def settle_lots(repo: Repo) -> None:
    ids = [
        lot.offer_id
        for status in lots.OPEN
        for lot in repo.query(FoodLot, index="by_status", eq=("status", status.value))
    ]
    _each("lots", sorted(ids), lambda o: lots.settle(repo, o))


def review_duplicates(repo: Repo) -> None:
    cutoff = clock.now() - timedelta(minutes=REVIEW_MINUTES)
    waiting = repo.query(Case, index="by_status", eq=("status", CaseStatus.possible_duplicate.value))
    _each(
        "duplicates", [c.case_id for c in waiting if c.updated_at <= cutoff], lambda c: outreach.keep_separate(repo, c)
    )


def run(repo: Repo) -> None:
    expire_tasks(repo)
    restart_lost_workflows(repo)
    _each(
        "surplus", [r.value.need_id for r in needs.active(repo) if needs.surplus(r)], lambda n: replanner.apply(repo, n)
    )
    review_duplicates(repo)
    close_needs(repo)
    dispatch.dispatch_open_needs(repo)
    settle_lots(repo)


def handler(event: dict[str, Any], context: Any) -> None:
    run(deps.get().repo)
