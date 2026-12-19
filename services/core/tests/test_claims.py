from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from conftest import COORDINATOR, SHELTER, Api, Clock, events, need_items, van
from garmahat_contracts import fixtures
from garmahat_contracts.enums import NeedStatus, TaskStatus
from garmahat_contracts.events import EventType
from garmahat_contracts.models import Need, StockLine, Task, Volunteer

from garmahat_core import claims, dispatch, tasks
from garmahat_core.claims import ClaimConflict
from garmahat_core.db import Repo

STOCK = ("sit_cp_02", "blanket#adult")


@pytest.fixture
def task(seeded: Repo, now: Clock) -> Task:
    need_items(seeded, 30)
    (created,) = dispatch.dispatch_need(seeded, "ned_0a")
    return created


def act(api: Api, task: Task | dict[str, Any], action: str, n: int = 1, **body: Any) -> Any:
    data = task if isinstance(task, dict) else task.model_dump(mode="json")
    payload = {"volunteer_id": f"vol_{n:02}", "version": data["version"], **body}
    return api("POST", f"/tasks/{data['task_id']}/{action}", payload, auth=van(n))


def test_parallel_claims_exactly_one_wins(seeded: Repo, task: Task) -> None:
    barrier = threading.Barrier(20)
    vans = seeded.scan(Volunteer)[:5]
    for i in range(20):
        seeded.put(vans[i % 5].model_copy(update={"volunteer_id": f"vol_t{i:02}"}))

    def claim(i: int) -> Task | ClaimConflict:
        barrier.wait()
        try:
            return claims.claim(seeded, task.task_id, f"vol_t{i:02}", 0)
        except ClaimConflict as exc:
            return exc

    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(claim, range(20)))
    winners = [r for r in results if isinstance(r, Task)]
    losers = [r for r in results if isinstance(r, ClaimConflict)]
    assert (len(winners), len(losers)) == (1, 19)
    stored = seeded.get(Task, task.task_id)
    assert stored.volunteer_id == winners[0].volunteer_id
    assert all(x.current.volunteer_id == stored.volunteer_id for x in losers)
    assert {x.code.value for x in losers} == {"ALREADY_CLAIMED"}
    assert events(seeded, task.task_id).count(EventType.TASK_CLAIMED) == 1


def test_losing_claim_says_who_has_it(api: Api, task: Task) -> None:
    assert act(api, task, "claim", 2).status == 200
    lost = act(api, task, "claim", 1)
    assert (lost.status, lost.json["error"]["code"]) == (409, "ALREADY_CLAIMED")
    assert lost.json["error"]["message"] == "Already claimed by Van 2."
    assert lost.json["current"]["volunteer_id"] == "vol_02"


def test_invalid_transition_409(api: Api, task: Task) -> None:
    reply = act(api, task, "deliver")
    assert (reply.status, reply.json["error"]["code"]) == (409, "INVALID_TRANSITION")
    assert reply.json["current"]["status"] == "offered"


def test_out_of_order_offline_deliver_before_pickup_rejected(api: Api, seeded: Repo, task: Task) -> None:
    """The phone syncs "deliver" first. It is refused; replaying the queue in order then works."""
    claimed = act(api, task, "claim").json
    early = act(api, claimed, "deliver")
    assert (early.status, early.json["current"]["status"]) == (409, "claimed")
    picked = act(api, claimed, "pickup").json
    assert act(api, picked, "deliver").json["status"] == "delivered"


def test_stale_version_is_a_version_conflict(api: Api, seeded: Repo, task: Task) -> None:
    claimed = act(api, task, "claim").json
    reply = act(api, {**claimed, "version": 0}, "pickup")
    assert (reply.status, reply.json["error"]["code"]) == (409, "VERSION_CONFLICT")


def test_unknown_task_404(api: Api) -> None:
    reply = act(api, {"task_id": "tsk_nope", "version": 0}, "claim")
    assert (reply.status, reply.json["error"]["code"]) == (404, "NOT_FOUND")


def test_volunteer_cannot_act_for_someone_else(api: Api, task: Task) -> None:
    body = {"volunteer_id": "vol_02", "version": 0}
    assert api("POST", f"/tasks/{task.task_id}/claim", body, auth=van(1)).status == 403


def test_full_delivery_settles_ledger_need_and_receipt(api: Api, seeded: Repo, task: Task) -> None:
    before = seeded.get(StockLine, STOCK)
    assert (before.available, before.reserved) == (18, 60)
    picked = act(api, act(api, task, "claim").json, "pickup").json
    done = act(api, picked, "deliver", proof_key="media/proof/x.jpg").json
    line = seeded.get(StockLine, STOCK)
    assert (line.reserved, line.delivered, line.is_balanced()) == (30, 52, True)
    need = seeded.get(Need, "ned_0a")
    assert (need.status, need.items[0].fulfilled) == (NeedStatus.fulfilled, 30) if need.items else False
    receipt = {"qty_received": 30, "condition_ok": True}
    reply = api("POST", f"/tasks/{done['task_id']}/receipt", receipt, auth=SHELTER)
    assert (reply.status, reply.json["receipt"]["qty_received"]) == (200, 30)
    assert api("POST", f"/tasks/{done['task_id']}/receipt", receipt, auth=SHELTER).status == 409
    assert events(seeded, done["task_id"])[-4:] == [
        EventType.TASK_CLAIMED, EventType.TASK_PICKED, EventType.TASK_DELIVERED, EventType.TASK_RECEIPT_CONFIRMED,
    ]  # fmt: skip


def test_partial_delivery_returns_the_rest(api: Api, seeded: Repo, task: Task) -> None:
    picked = act(api, act(api, task, "claim").json, "pickup").json
    act(api, picked, "deliver", delivered_qty=20)
    line = seeded.get(StockLine, STOCK)
    assert (line.available, line.reserved, line.delivered, line.is_balanced()) == (28, 30, 42, True)
    assert seeded.get(Need, "ned_0a").status is NeedStatus.partially_fulfilled


def test_cancel_and_release(api: Api, seeded: Repo, task: Task) -> None:
    released = act(api, act(api, task, "claim").json, "release").json
    assert (released["status"], released["volunteer_id"]) == ("offered", None)
    assert seeded.get(StockLine, STOCK).available == 18  # still reserved for the next volunteer
    body = {"version": released["version"], "reason": "duplicate"}
    cancelled = api("POST", f"/tasks/{task.task_id}/cancel", body, auth=COORDINATOR)
    assert cancelled.json["status"] == "cancelled"
    assert seeded.get(StockLine, STOCK).available == 48
    assert seeded.get_row(Need, "ned_0a").extra["alloc"] == {}


def test_bare_transition_enforces_the_table(seeded: Repo, task: Task) -> None:
    after = tasks.transition(seeded, task.task_id, TaskStatus.escalated, 0)
    assert (after.status, after.version) == (TaskStatus.escalated, 1)
    with pytest.raises(tasks.TaskConflict):
        tasks.transition(seeded, task.task_id, TaskStatus.delivered, 1)


def test_two_dispatchers_never_send_the_same_need_twice(seeded: Repo, now: Clock) -> None:
    need_items(seeded, 30)
    with ThreadPoolExecutor(6) as pool:
        created = [t for batch in pool.map(lambda _: dispatch.dispatch_need(seeded, "ned_0a"), range(6)) for t in batch]
    assert sum(t.qty for t in created) == 30
    assert all(line.is_balanced() for line in seeded.scan(StockLine))


def test_unvetted_volunteer_cannot_take_outreach_even_by_override(api: Api, seeded: Repo, now: Clock) -> None:
    api("POST", "/reports", {"lat": 28.5689, "lng": 77.2069}, files={})
    (row,) = tasks.live(seeded)
    reply = act(api, row.value, "claim", 6)
    assert (reply.status, reply.json["error"]["code"]) == (403, "NOT_VETTED")
    body = {"volunteer_id": "vol_06", "version": 0}
    assert api("POST", f"/tasks/{row.value.task_id}/assign", body, auth=COORDINATOR).status == 403


def test_food_needs_an_fssai_org_and_hides_the_kitchen_address(api: Api, seeded: Repo, now: Clock) -> None:
    from conftest import need_meals

    need_meals(seeded)
    body = fixtures.load_raw("create_food_offer_request.json")
    now.at += timedelta(0)
    body.update(cooked_at="2026-12-17T17:00:00Z", address="12 Secret Kitchen Lane")
    lot = api("POST", "/food-offers", body).json
    assert lot["status"] == "matched"
    (row,) = tasks.live(seeded)
    refused = act(api, row.value, "claim", 1)
    assert (refused.status, refused.json["error"]["code"]) == (422, "FSSAI_REQUIRED")
    claimed = act(api, row.value, "claim", 4)
    assert claimed.json["pickup"]["address"] == "12 Secret Kitchen Lane"
    path = f"/tasks/{row.value.task_id}"
    assert "Secret" not in api("GET", path, auth=COORDINATOR).text
    assert "Secret" not in api("GET", path, auth=van(5)).text
    assert "Secret" not in "".join(str(e) for e in seeded.scan(Task))


def test_task_list_and_map_state(api: Api, seeded: Repo, task: Task) -> None:
    act(api, task, "claim", 2)
    assert [t["task_id"] for t in api("GET", "/tasks", auth=van(2)).json] == [task.task_id]
    assert api("GET", "/tasks", auth=van(1)).json == []
    assert api("GET", "/tasks", auth=van(1), volunteer_id="vol_02").status == 403
    state = api("GET", "/map/state", auth=COORDINATOR).json
    assert [t["task_id"] for t in state["tasks"]] == [task.task_id]
    assert len(state["volunteers"]) == 6


def test_volunteer_patch(api: Api, seeded: Repo, now: Clock) -> None:
    reply = api("PATCH", "/volunteers/vol_01", {"lat": 28.6, "lng": 77.2, "on_shift": False}, auth=van(1))
    assert (reply.json["lat"], reply.json["on_shift"]) == (28.6, False)
    assert api("PATCH", "/volunteers/vol_01", {"on_shift": True}, auth=van(2)).status == 403
