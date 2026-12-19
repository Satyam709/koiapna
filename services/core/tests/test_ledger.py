from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from garmahat_contracts.enums import ItemType, Size
from garmahat_contracts.events import Event, EventType
from garmahat_contracts.models import StockLine
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from garmahat_core import ledger
from garmahat_core.db import Repo
from garmahat_core.ledger import InsufficientStock

KEY = ("sit_cp_02", "blanket#adult")
LINE = ("sit_cp_02", ItemType.blanket, Size.adult)


def test_reserve_moves_stock(seeded: Repo) -> None:
    ledger.reserve(seeded, *LINE, 10)
    line = seeded.get(StockLine, KEY)
    assert (line.available, line.reserved, line.is_balanced()) == (38, 40, True)
    evt = seeded.query(Event, eq=("entity_id", "sit_cp_02#blanket#adult"))[-1]
    assert evt.type is EventType.STOCK_CHANGED
    assert evt.payload["stock"] == line.model_dump(mode="json")


def test_reserve_insufficient_raises(seeded: Repo) -> None:
    with pytest.raises(InsufficientStock):
        ledger.reserve(seeded, *LINE, 49)
    assert seeded.get(StockLine, KEY).available == 48


def test_reserve_unknown_line_raises(seeded: Repo) -> None:
    with pytest.raises(InsufficientStock):
        ledger.reserve(seeded, "sit_cp_01", ItemType.jacket, Size.child, 1)


def test_first_receive_creates_the_line(repo: Repo) -> None:
    ledger.receive(repo, "sit_cp_01", ItemType.jacket, Size.child, 3)
    line = repo.get(StockLine, ("sit_cp_01", "jacket#child"))
    assert (line.available, line.received, line.is_balanced()) == (3, 3, True)


def test_parallel_reservations_never_oversell(seeded: Repo) -> None:
    def take(_: int) -> bool:
        try:
            ledger.reserve(seeded, *LINE, 10)
            return True
        except InsufficientStock:
            return False

    with ThreadPoolExecutor(8) as pool:
        wins = sum(pool.map(take, range(8)))
    line = seeded.get(StockLine, KEY)
    assert wins == 4  # 48 available
    assert (line.available, line.is_balanced()) == (8, True)


OPS = st.lists(
    st.tuples(st.sampled_from(["receive", "reserve", "release", "consume"]), st.integers(1, 30)), max_size=14
)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(ops=OPS)
def test_ledger_invariant_property(repo: Repo, ops: list[tuple[str, int]]) -> None:
    """Any sequence of operations keeps the books balanced and nothing goes negative."""
    start = StockLine(
        site_id="sit_cp_02", item_type=ItemType.blanket, size=Size.adult,
        available=20, reserved=0, delivered=0, received=20,
    )  # fmt: skip
    repo.put(start)
    available, reserved, delivered, received = 20, 0, 0, 20
    for op, n in ops:
        try:
            getattr(ledger, op)(repo, *LINE, n)
        except InsufficientStock:
            assert n > (available if op == "reserve" else reserved)
        else:
            if op == "receive":
                available, received = available + n, received + n
            elif op == "reserve":
                available, reserved = available - n, reserved + n
            elif op == "release":
                available, reserved = available + n, reserved - n
            else:
                reserved, delivered = reserved - n, delivered + n
        line = repo.get(StockLine, KEY)  # parsing also rejects negatives
        assert line.is_balanced()
        assert (line.available, line.reserved, line.delivered, line.received) == (
            available, reserved, delivered, received,
        )  # fmt: skip
