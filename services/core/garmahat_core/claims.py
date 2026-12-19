"""Claims: the organisers' hard part 1. Two volunteers tap "take it"; exactly one wins.

The claim is a single conditional write (``status = offered AND version = :seen``),
so DynamoDB picks the winner. The loser gets the stored task back and the app
shows "Already claimed by Van 2". Stock was reserved when the task was created,
so a claim never touches the ledger.
"""

from __future__ import annotations

from garmahat_contracts.enums import TaskAction, TaskKind, TaskStatus
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.events import EventType, TaskPayload
from garmahat_contracts.models import Org, Task, Volunteer
from garmahat_contracts.rules import TASK_ACTION_EFFECT

from . import clock, tasks
from .db import ConditionFailed, Repo
from .refusal import Refusal, TaskConflict


class ClaimConflict(TaskConflict):
    """Someone else has it, or it changed. ``current`` is the task as stored now."""


def check_eligible(repo: Repo, task: Task, volunteer: Volunteer) -> None:
    """The trust and food-safety rules, whoever is asking (volunteer or coordinator override)."""
    if task.kind is TaskKind.outreach:
        if not volunteer.vetted:
            raise Refusal(ErrorCode.NOT_VETTED, "Only vetted volunteers can visit a person outside.")
        if volunteer.kit.blankets < 1 or volunteer.kit.meals < 1:
            name = volunteer.display_name.split(" (")[0]
            raise TaskConflict(ErrorCode.KIT_EMPTY, f"{name} has no blankets or meals left in its kit.", task)
    if task.kind is TaskKind.meals:
        org = repo.find(Org, volunteer.org_id)
        if org is None or not org.fssai_reg_no:
            raise Refusal(ErrorCode.FSSAI_REQUIRED, "Food can only be moved by an FSSAI-registered organisation.")
    if volunteer.capacity < task.qty:
        raise Refusal(ErrorCode.FORBIDDEN, f"This load ({task.qty}) is more than your vehicle can carry.")


def _take(repo: Repo, task_id: str, volunteer_id: str, version: int, action: TaskAction, event: EventType) -> Task:
    allowed = TASK_ACTION_EFFECT[action][0]
    row = tasks.load(repo, task_id, allowed, version, volunteer_id, ClaimConflict)
    volunteer = repo.get(Volunteer, volunteer_id)
    check_eligible(repo, row.value, volunteer)
    if row.value.safe_until is not None:
        tasks.refuse_if_unsafe(repo, row.value, 0)
    changes = {
        "volunteer_id": volunteer_id,
        "volunteer_name": volunteer.display_name,
        "offered_to": None,
    }
    if row.value.kind is TaskKind.outreach:
        changes["pickup"] = tasks.kit_stop(volunteer)  # type: ignore[assignment]
    tx = repo.tx()
    after = tasks.change_in(
        tx,
        row,
        TaskStatus.claimed,
        changes,
        {"wf_token": None, "wf_active": True, "claimed_at": clock.iso(clock.now())},
    )
    tx.event(event, task_id, TaskPayload(task=after, volunteer_id=volunteer_id))
    try:
        tx.commit()
    except ConditionFailed:
        current = repo.get(Task, task_id)
        raise tasks.conflict(current, volunteer_id, ClaimConflict, stale=current.status is TaskStatus.offered) from None
    tasks.wake(row, after, "claimed")
    return after


def claim(repo: Repo, task_id: str, volunteer_id: str, version: int) -> Task:
    """Any eligible volunteer may claim an offered task, not only the one being asked."""
    return _take(repo, task_id, volunteer_id, version, TaskAction.claim, EventType.TASK_CLAIMED)


def assign(repo: Repo, task_id: str, volunteer_id: str, version: int) -> Task:
    """Coordinator override. The same trust rules apply."""
    return _take(repo, task_id, volunteer_id, version, TaskAction.assign, EventType.TASK_ASSIGNED)
