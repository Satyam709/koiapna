"""The Lambda steps behind statemachine/task_workflow.asl.json.

``pick`` is the brain: it re-reads the task and says what happens next, so the
state machine never acts on stale data and a lost callback only costs time.
Every other step does one thing.
"""

from __future__ import annotations

import contextlib
import math
from datetime import datetime, timedelta
from typing import Any

from garmahat_contracts.enums import TaskKind, TaskStatus
from garmahat_contracts.models import Case, Task, Volunteer
from garmahat_contracts.rules import CLAIM_WAIT_SECONDS, MAX_CANDIDATES, TASK_TERMINAL

from . import clock, config, deps, dispatch, food, geo, matcher, notify, stepfn, tasks
from .ai_client import AiUnavailable
from .db import Repo, Row

PICKUP_GRACE_MINUTES = 45  # a claimed task nobody picks up goes back on offer
CHECK_EVERY_MINUTES = 60


def scaled(seconds: float) -> int:
    """TIME_SCALE=20 makes the replay wait 9 s instead of 180 s."""
    return max(1, math.ceil(seconds / float(config.env("TIME_SCALE", "1") or 1)))


def _until(at: datetime) -> float:
    return (at - clock.now()).total_seconds()


def _answer(outcome: str, wait: float = 1, volunteer_id: str | None = None, eta: float = 0) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "wait_seconds": max(1, int(wait)),
        "volunteer_id": volunteer_id,
        "eta_minutes": eta,
    }


def candidates(repo: Repo, row: Row[Task]) -> list[tuple[Volunteer, float]]:
    """Who to ask next, best first, with minutes to the start of the job."""
    task, tried = row.value, set(row.extra.get("tried") or [])
    pool = [v for v in dispatch.on_shift(repo) if v.volunteer_id not in tried]
    start = geo.point(task.drop if task.kind is TaskKind.outreach else task.pickup)
    eta = dispatch.eta_lookup([geo.point(v) for v in pool], [start])
    ranked = matcher.pick_volunteer(
        task, pool, eta=eta, busy=dispatch.busy_volunteers(repo), fssai_orgs=dispatch.fssai_orgs(repo)
    )
    return [(v, eta(geo.point(v), start)) for v in ranked]


def pick(repo: Repo, task_id: str) -> dict[str, Any]:
    row = repo.get_row(Task, task_id)
    task = row.value
    if task.status in TASK_TERMINAL or task.status is TaskStatus.escalated:
        return _answer("done")
    if task.status in (TaskStatus.claimed, TaskStatus.picked):
        return _answer("in_progress", _progress_wait(row))
    drive = 0.0
    if task.safe_until:
        drive = geo.minutes_between(geo.point(task.pickup), geo.point(task.drop))
        if food.is_too_late(task.safe_until, drive, clock.now()):
            return _answer("too_late")
    if task.candidates_tried >= MAX_CANDIDATES:
        return _answer("exhausted")
    ranked = candidates(repo, row)
    if task.safe_until:
        ranked = [(v, m) for v, m in ranked if not food.is_too_late(task.safe_until, m + drive, clock.now())]
    if not ranked:
        return _answer("exhausted")
    volunteer, minutes = ranked[0]
    wait: float = scaled(CLAIM_WAIT_SECONDS)
    if task.safe_until:
        wait = min(wait, _until(food.latest_arrival(task.safe_until)) - drive * 60)
    return _answer("offer", wait, volunteer.volunteer_id, minutes)


def _progress_wait(row: Row[Task]) -> float:
    task = row.value
    wait: float = scaled(CHECK_EVERY_MINUTES * 60)
    if task.status is TaskStatus.claimed:
        wait = scaled(PICKUP_GRACE_MINUTES * 60)
    if task.safe_until:
        wait = min(wait, _until(task.safe_until) + 1)
    return wait


def offer(repo: Repo, task_id: str, volunteer_id: str, eta_minutes: float, token: str) -> None:
    """Ask a candidate and leave. The workflow sleeps until their answer (or the timeout)."""
    volunteer = repo.get(Volunteer, volunteer_id)
    before = repo.get(Task, task_id)
    risk = repo.get(Case, before.case_id).triage.risk if before.case_id else None
    words = matcher.explain_volunteer(before, volunteer, eta_minutes, risk)
    task = tasks.offer(repo, task_id, volunteer, eta_minutes, token, words)
    if task is None:  # claimed or cancelled a moment ago
        stepfn.answer(token, "changed")
        return
    notify.sms(notify.resolve_alias(volunteer.phone_alias), offer_text(task, eta_minutes))


def offer_text(task: Task, eta_minutes: float) -> str:
    cargo_en = {
        TaskKind.items: f"{task.qty} {task.item_type.value if task.item_type else 'items'}",
        TaskKind.meals: f"{task.qty} meals",
        TaskKind.outreach: "a blanket and a meal from your kit",
    }.get(task.kind, f"{task.qty} items")
    cargo_hi = {
        TaskKind.items: f"{task.qty} सामान",
        TaskKind.meals: f"{task.qty} खाने",
        TaskKind.outreach: "एक कंबल और खाना",
    }.get(task.kind, f"{task.qty} सामान")
    english = f"KoiApna: take {cargo_en} to {task.drop.name}. {eta_minutes:.0f} min away. Open the app to accept."
    hindi = f"कोई अपना: {cargo_hi} {task.drop.name} पहुँचाना है। {eta_minutes:.0f} मिनट दूर। ऐप में स्वीकार करें।"
    text = f"{english}\n{hindi}"
    base = config.env("API_BASE_URL")
    if base:
        with contextlib.suppress(AiUnavailable):  # the text alone still goes out
            text += f"\n{base}/media?key={deps.get().ai.tts(hindi)}"
    return text


def wait_for_progress(repo: Repo, task_id: str, token: str) -> None:
    """Store the token, then re-read: if the volunteer acted in between, answer for them."""
    seen = repo.get_row(Task, task_id).value
    tx = repo.tx()
    tx.update(Task, task_id, set_={"wf_token": token})
    tx.commit()
    if repo.get(Task, task_id).version != seen.version or seen.status not in (
        TaskStatus.claimed,
        TaskStatus.picked,
    ):
        stepfn.answer(token, "changed")


def overdue(repo: Repo, task_id: str) -> None:
    """Claimed but not moving: food expires, anything else goes back on offer."""
    row = repo.get_row(Task, task_id)
    task = row.value
    if task.status not in (TaskStatus.claimed, TaskStatus.picked):
        return
    if task.safe_until and clock.now() > task.safe_until:
        tasks.expire(repo, task_id, "The food passed its safe-until time before it was handed over.")
        return
    if task.status is TaskStatus.picked:
        notify.alert("KoiApna: a delivery is late", f"{task_id} was picked up and has not been delivered yet.")
        return
    claimed_at = datetime.fromisoformat(row.extra.get("claimed_at") or clock.iso(task.updated_at))
    if clock.now() - claimed_at >= timedelta(seconds=scaled(PICKUP_GRACE_MINUTES * 60)):
        tasks.release(repo, task_id, None, task.version, "Not picked up in time.")


def step(event: dict[str, Any], repo: Repo | None = None) -> dict[str, Any]:
    repo = repo or deps.get().repo
    task_id = event["task_id"]
    match event["step"]:
        case "pick":
            return pick(repo, task_id)
        case "offer":
            offer(repo, task_id, event["volunteer_id"], float(event["eta_minutes"]), event["token"])
        case "timeout":
            tasks.timeout(repo, task_id, event["volunteer_id"])
        case "wait":
            wait_for_progress(repo, task_id, event["token"])
        case "overdue":
            overdue(repo, task_id)
        case "escalate":
            tasks.escalate(repo, task_id, "Nobody accepted: no volunteer left to ask.")
        case "expire":
            tasks.expire(repo, task_id, "No volunteer could deliver it 30 minutes before safe-until.")
        case other:
            raise ValueError(f"unknown step {other}")
    return {"ok": True}


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return step(event)
