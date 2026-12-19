from __future__ import annotations

import random
from datetime import timedelta

import pytest
from conftest import START
from garmahat_contracts import fixtures
from garmahat_contracts.enums import ItemType, NeedType, Size, TaskKind
from garmahat_contracts.models import FoodLot, Need, NeedLine, StockLine, Task
from hypothesis import given
from hypothesis import strategies as st

from garmahat_core import config, geo, matcher
from garmahat_core.matcher import match_items, match_meals, pick_volunteer

SITES = fixtures.validate("sites.json")
STOCK = fixtures.validate("stock.json")
VOLS = fixtures.validate("volunteers.json")
ITEMS_NEED = fixtures.load("need_items.json", Need).model_copy(update={"updated_at": START - timedelta(minutes=20)})
MEALS_NEED = next(n for n in fixtures.validate("needs.json") if n.type is NeedType.meals)
LOT = fixtures.load("food_lot_open.json", FoodLot).model_copy(update={"safe_until": START + timedelta(hours=2)})
TASK = fixtures.load("task_offered.json", Task)
OUTREACH = fixtures.load("task_delivered_outreach.json", Task)


def meals(need_id: str, n: int, **over: object) -> Need:
    return MEALS_NEED.model_copy(update={"need_id": need_id, "meals": n, "updated_at": START, "urgency": 2, **over})


@given(
    wanted=st.lists(st.integers(1, 200), max_size=8),
    portions=st.integers(1, 300),
    load=st.integers(1, 120),
)
def test_meals_never_oversend(wanted: list[int], portions: int, load: int) -> None:
    needs = [meals(f"ned_{i:02}", n) for i, n in enumerate(wanted)]
    plan = match_meals(LOT.model_copy(update={"portions": portions}), needs, START, max_load=load)
    assert sum(a.qty for a in plan) <= portions
    for need in needs:
        assert sum(a.qty for a in plan if a.need_id == need.need_id) <= (need.meals or 0)
    assert sum(a.qty for a in plan) == min(portions, sum(wanted))  # and nothing reachable is left unserved
    assert all(0 < a.qty <= load for a in plan)


def test_meals_skip_need_unreachable_before_safe_until_minus_30() -> None:
    near, far = meals("ned_near", 10), meals("ned_far", 10, lat=28.9, lng=77.6)
    assert {a.need_id for a in match_meals(LOT, [near, far], START)} == {"ned_near"}
    closing = LOT.model_copy(update={"safe_until": START + timedelta(minutes=45)})

    def drive(minutes: float) -> list[str]:
        return [a.need_id for a in match_meals(closing, [near], START, eta=lambda a, b: minutes)]

    assert drive(15) == ["ned_near"]
    assert drive(15.1) == []
    assert match_meals(closing, [near], START, eta=lambda a, b: 10, pickup_minutes=6) == []


def test_items_size_must_match() -> None:
    need = ITEMS_NEED.model_copy(update={"items": [NeedLine(item_type=ItemType.blanket, size=Size.child, qty=5)]})
    assert match_items(need, STOCK, SITES, now=START) == []


def test_items_prefer_one_stop_over_a_slightly_nearer_split() -> None:
    near = StockLine(
        site_id="sit_op_01", item_type="blanket", size="adult", available=5, reserved=0, delivered=0, received=5
    )
    plan = match_items(ITEMS_NEED, [near, *STOCK], SITES, now=START)
    assert [(a.source_id, a.qty) for a in plan] == [("sit_cp_02", 30)]


def test_items_split_when_no_single_site_has_enough() -> None:
    need = ITEMS_NEED.model_copy(update={"items": [NeedLine(item_type=ItemType.blanket, size=Size.adult, qty=100)]})
    plan = match_items(need, STOCK, SITES, now=START)
    assert [(a.source_id, a.qty) for a in plan] == [("sit_cp_02", 48), ("sit_cp_01", 52)]
    assert max(a.qty for a in match_items(need, STOCK, SITES, now=START, max_load=40)) == 40


def test_stale_need_penalised() -> None:
    fresh = meals("ned_z", 80, urgency=1)
    ageing = meals("ned_y", 80, urgency=1, updated_at=START - timedelta(hours=2))
    stale = meals("ned_a", 80, urgency=3, updated_at=START - timedelta(hours=3, minutes=1))
    lot = LOT.model_copy(update={"portions": 240})
    assert [a.need_id for a in match_meals(lot, [stale, ageing, fresh], START)] == ["ned_z", "ned_y", "ned_a"]
    assert sorted([stale, fresh], key=lambda n: matcher.need_order(n, START)) == [fresh, stale]


def test_unvetted_never_outreach() -> None:
    task = OUTREACH.model_copy(update={"qty": 1})
    chosen = pick_volunteer(task, VOLS)
    assert chosen
    assert all(v.vetted for v in chosen)
    assert "vol_06" not in {v.volunteer_id for v in chosen}


def test_volunteer_rules() -> None:
    ids = [v.volunteer_id for v in pick_volunteer(TASK, VOLS)]
    assert ids[0] == "vol_02"  # nearest to the pickup
    assert "vol_06" not in ids  # a bike can't carry 30
    assert pick_volunteer(TASK, VOLS, busy={"vol_02"})[-1].volunteer_id == "vol_02"
    off = [v.model_copy(update={"on_shift": False}) for v in VOLS]
    assert pick_volunteer(TASK, off) == []
    food = TASK.model_copy(update={"kind": TaskKind.meals})
    assert {v.org_id for v in pick_volunteer(food, VOLS, fssai_orgs={"org_03"})} == {"org_03"}


def test_explanation_contains_eta_and_age() -> None:
    (item,) = match_items(ITEMS_NEED, STOCK, SITES, now=START)
    assert "Collection point 02" in item.explanation
    assert f"{item.eta_minutes:.0f} min to" in item.explanation
    assert "20 min ago (fresh)" in item.explanation
    (meal,) = match_meals(LOT, [meals("ned_a", 100)], START)
    assert "min away" in meal.explanation
    assert "safe-until 01:00 IST" in meal.explanation


def test_same_inputs_same_plan_whatever_the_order() -> None:
    needs = [meals(f"ned_{i}", 20) for i in range(6)]
    expected = match_meals(LOT, needs, START)
    rng = random.Random(1)
    for _ in range(10):
        rng.shuffle(needs)
        assert match_meals(LOT, needs, START) == expected
        shuffled = rng.sample(VOLS, len(VOLS))
        assert pick_volunteer(TASK, shuffled) == pick_volunteer(TASK, VOLS)


class _Location:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def calculate_route_matrix(self, **request: object) -> dict[str, object]:
        self.calls += 1
        if self.fail:
            raise TimeoutError
        rows, cols = len(request["DeparturePositions"]), len(request["DestinationPositions"])  # type: ignore[arg-type]
        assert rows <= 10
        assert cols <= 10
        cells: list[dict[str, object]] = [{"DurationSeconds": 600.0} for _ in range(cols)]
        cells[-1] = {"Error": {"Code": "RouteNotFound"}}
        return {"RouteMatrix": [cells for _ in range(rows)]}


@pytest.fixture
def location(monkeypatch: pytest.MonkeyPatch) -> _Location:
    fake = _Location()
    monkeypatch.setenv("LOCATION_ROUTE_CALCULATOR", "routes")
    monkeypatch.setattr(config, "client", lambda *a, **k: fake)
    return fake


A, B, C = (28.57, 77.24), (28.58, 77.22), (28.60, 77.25)


def test_route_matrix_is_batched_and_fills_gaps(location: _Location) -> None:
    grid = geo.route_matrix([A] * 12, [B, C])
    assert location.calls == 2
    assert grid[11] == [10.0, geo.estimate_minutes(A, C)]


def test_route_matrix_failure_falls_back_to_haversine(location: _Location) -> None:
    location.fail = True
    assert geo.route_matrix([A], [B, C]) == [[geo.estimate_minutes(A, B), geo.estimate_minutes(A, C)]]
