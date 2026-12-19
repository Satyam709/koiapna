"""CORE-7: the organisers' hard part 2. A need changes while vans are on the road."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import SHELTER, Api, Clock, events, need_items, need_meals
from garmahat_contracts import fixtures
from garmahat_contracts.enums import ItemType, NeedStatus, Size, TaskStatus
from garmahat_contracts.events import EventType
from garmahat_contracts.models import FoodLot, Need, NeedLine, StockLine, Task
from local_workflow import LocalWorkflow

from garmahat_core import claims, dispatch, replanner, tasks
from garmahat_core.db import TABLES, Repo, serialize
from garmahat_core.replanner import replan_on_need_change

STOCK = ("sit_cp_02", "blanket#adult")


def lines(qty: int) -> list[dict[str, Any]]:
    return [{"item_type": "blanket", "size": "adult", "qty": qty}]


def patch(api: Api, qty: int) -> Any:
    reply = api("PATCH", "/needs/ned_0a", {"items": lines(qty)}, auth=SHELTER)
    assert reply.status == 200, reply.text
    return reply.json


def on_the_road(repo: Repo, status: str = "picked", need: str = "ned_0a") -> Task:
    dispatch.dispatch_need(repo, need)
    task = next(r.value for r in tasks.live(repo) if r.value.need_id == need)
    task = claims.claim(repo, task.task_id, "vol_02", task.version)
    return tasks.pickup(repo, task.task_id, "vol_02", task.version) if status == "picked" else task


def deliver_everything(repo: Repo) -> None:
    for row in tasks.live(repo):
        task = row.value
        if task.volunteer_id is None:
            continue
        if task.status is TaskStatus.claimed:
            task = tasks.pickup(repo, task.task_id, task.volunteer_id, task.version)
        tasks.deliver(repo, task.task_id, task.volunteer_id or "", task.version)


def assert_books_balance(repo: Repo) -> None:
    """Every line balances, and what is reserved is exactly what live tasks carry (fixture reserves 30 itself)."""
    assert all(line.is_balanced() for line in repo.scan(StockLine))
    carried = sum(r.value.qty for r in tasks.live(repo) if r.value.pickup.site_id == "sit_cp_02")
    assert repo.get(StockLine, STOCK).reserved == 30 + carried


# --------------------------------------------------------------------------- the pure plan
def test_need_cut_from_30_to_10_reroutes_20() -> None:
    old, new = fixtures.load("need_items.json", Need), fixtures.load("need_items_cut.json", Need)
    task = Task.model_validate({**fixtures.load_raw("task_claimed.json"), "need_id": old.need_id, "qty": 30})
    other = next(n for n in fixtures.validate("needs.json") if n.need_id == "ned_03")
    other = other.model_copy(update={"items": [NeedLine(item_type=ItemType.blanket, size=Size.adult, qty=40)]})
    stop = fixtures.load_raw("reroute.json")["new_drop"]
    (move,) = replan_on_need_change(
        old, new, [task], others=[other], stops={"ned_03": Task.model_fields["drop"].annotation.model_validate(stop)}
    )  # type: ignore[union-attr]
    assert (move.drop_qty, move.surplus_qty, move.new_need_id) == (10, 20, "ned_03")
    assert move.message_en.startswith("Drop 10 at Shelter 01 · Kasturba Nagar. Take 20 to Outreach point 01")
    assert f"(+{move.extra_minutes} min)" in move.message_en


def test_unchanged_need_moves_nothing() -> None:
    need = fixtures.load("need_items.json", Need)
    assert replan_on_need_change(need, need, [fixtures.load("task_claimed.json", Task)]) == []


# --------------------------------------------------------------------------- carried out
@pytest.mark.parametrize("status", ["claimed", "picked"])
def test_reroute_keeps_ledger_balanced(flow: LocalWorkflow, api: Api, seeded: Repo, status: str) -> None:
    need_items(seeded, 30)
    task = on_the_road(seeded, status)
    need_items(seeded, 25, "ned_0b", "sit_op_01")
    patch(api, 10)
    first = seeded.get(Task, task.task_id)
    assert (first.qty, first.need_id) == (10, "ned_0a")
    (second,) = [r.value for r in tasks.live(seeded) if r.value.need_id == "ned_0b" and r.value.volunteer_id]
    assert (second.qty, second.volunteer_id, second.status) == (20, "vol_02", TaskStatus(status))
    assert second.bundle_id == first.bundle_id is not None
    assert EventType.TASK_REROUTED in events(seeded, task.task_id)
    assert_books_balance(seeded)
    deliver_everything(seeded)
    assert_books_balance(seeded)
    assert seeded.get(Need, "ned_0a").status is NeedStatus.fulfilled
    assert (seeded.get(Need, "ned_0b").items or [])[0].fulfilled == 20
    assert seeded.get(StockLine, STOCK).delivered == 22 + 30


def test_surplus_nobody_needs_goes_back_on_the_shelf(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    need_items(seeded, 30)
    on_the_road(seeded)
    patch(api, 10)
    assert seeded.get(StockLine, STOCK).available == 38
    assert_books_balance(seeded)


def test_cancelled_need_with_a_loaded_van_comes_back(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    need_items(seeded, 30)
    task = on_the_road(seeded)
    assert api("PATCH", "/needs/ned_0a", {"status": "cancelled"}, auth=SHELTER).json["status"] == "cancelled"
    back = seeded.get(Task, task.task_id)
    assert back.drop.site_id == "sit_cp_02"
    assert_books_balance(seeded)
    tasks.deliver(seeded, task.task_id, "vol_02", back.version)
    line = seeded.get(StockLine, STOCK)
    assert (line.available, line.reserved, line.delivered) == (48, 30, 22)


def test_cancelled_need_sends_the_whole_load_elsewhere(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    need_items(seeded, 30)
    task = on_the_road(seeded)
    need_items(seeded, 25, "ned_0b", "sit_op_01")
    api("PATCH", "/needs/ned_0a", {"status": "cancelled"}, auth=SHELTER)
    moved = seeded.get(Task, task.task_id)
    assert (moved.need_id, moved.qty, moved.status) == ("ned_0b", 25, TaskStatus.picked)
    assert_books_balance(seeded)
    deliver_everything(seeded)
    assert seeded.get(Need, "ned_0b").status is NeedStatus.fulfilled


def test_cut_before_anyone_accepted_just_shrinks_the_task(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    need_items(seeded, 30)
    dispatch.dispatch_need(seeded, "ned_0a")
    patch(api, 10)
    (row,) = tasks.live(seeded)
    assert (row.value.qty, row.value.status) == (10, TaskStatus.offered)
    assert EventType.TASK_REROUTED not in events(seeded, row.value.task_id)
    assert_books_balance(seeded)


def test_claimed_task_for_a_cancelled_need_is_cancelled(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    need_items(seeded, 30)
    task = on_the_road(seeded, "claimed")
    api("PATCH", "/needs/ned_0a", {"status": "cancelled"}, auth=SHELTER)
    assert seeded.get(Task, task.task_id).status is TaskStatus.cancelled
    assert_books_balance(seeded)


def test_need_increase_creates_new_task(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    need_items(seeded, 30)
    first = on_the_road(seeded)
    patch(api, 45)
    live = {r.value.task_id: r.value.qty for r in tasks.live(seeded)}
    assert live.pop(first.task_id) == 30
    assert list(live.values()) == [15]


def test_meals_cut_reroutes_only_where_food_arrives_in_time(
    flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock
) -> None:
    need_meals(seeded, 80)
    body = {**fixtures.load_raw("create_food_offer_request.json"), "cooked_at": "2026-12-17T17:00:00Z"}
    lot_id = api("POST", "/food-offers", body).json["offer_id"]
    (row,) = tasks.live(seeded)
    task = claims.claim(seeded, row.value.task_id, "vol_04", row.value.version)
    tasks.pickup(seeded, task.task_id, "vol_04", task.version)
    need_meals(seeded, 100, "ned_far", lat=29.2, lng=77.9)
    need_meals(seeded, 20, "ned_near", "sit_shelter_01")
    assert api("PATCH", "/needs/ned_0m", {"meals": 50}, auth=SHELTER).status == 200
    qty = {r.value.need_id: r.value.qty for r in tasks.live(seeded)}
    assert qty == {"ned_0m": 50, "ned_near": 20}
    deliver_everything(seeded)
    lot = seeded.get(FoodLot, lot_id)
    assert (lot.status.value, lot.portions_delivered) == ("delivered", 70)


def test_stream_replans_once_and_ignores_our_own_bookkeeping(flow: LocalWorkflow, seeded: Repo, now: Clock) -> None:
    old = need_items(seeded, 30)
    task = on_the_road(seeded)
    need_items(seeded, 25, "ned_0b", "sit_op_01")
    row = seeded.get_row(Need, "ned_0a")
    cut = row.value.model_copy(update={"items": [old.items[0].model_copy(update={"qty": 10})], "updated_at": now.at})  # type: ignore[index]
    seeded.put(cut, **row.extra)

    def record(a: Need, b: Need) -> dict[str, Any]:
        images = {k: serialize(v.model_dump(mode="json")) for k, v in (("OldImage", a), ("NewImage", b))}
        return {"eventName": "MODIFY", "eventID": "1", "dynamodb": {**images, "SequenceNumber": "1"}}

    event = {"Records": [record(cut, cut), record(old, cut), record(old, cut)]}
    assert replanner.stream_handler(event, None, lambda: seeded) == {"batchItemFailures": []}
    assert events(seeded, task.task_id).count(EventType.TASK_REROUTED) == 1
    assert_books_balance(seeded)
    bad = {"eventName": "MODIFY", "eventID": "2", "dynamodb": {"OldImage": {}, "SequenceNumber": "9"}}
    assert replanner.stream_handler({"Records": [bad]}, None, lambda: seeded)["batchItemFailures"]
    assert Need in TABLES
