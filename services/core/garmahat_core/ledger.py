"""The stock ledger: ``available + reserved + delivered == received``, never negative.

Each operation is one conditional update that moves a quantity between columns,
so the balance holds whatever the interleaving. The ``*_in`` forms join a larger
transaction (e.g. create the task **and** reserve its stock).
"""

from __future__ import annotations

from garmahat_contracts.enums import ItemType, Size
from garmahat_contracts.events import EventType, StockOp, StockPayload, stock_entity_id
from garmahat_contracts.models import StockLine

from .db import ConditionFailed, Repo, Tx, make_event, stock_line_key


class InsufficientStock(Exception):
    def __init__(self, site_id: str, item_type: ItemType, size: Size, wanted: int) -> None:
        super().__init__(f"{site_id} does not have {wanted} {size.value} {item_type.value}")


def _record(repo: Repo, key: tuple[str, str], op: StockOp, qty: int, task_id: str | None) -> None:
    """The event carries the line after the operation, read back as one consistent item."""
    line = repo.get(StockLine, key)
    entity = stock_entity_id(line.site_id, line.item_type.value, line.size.value)
    repo.append_event(
        make_event(EventType.STOCK_CHANGED, entity, StockPayload(stock=line, op=op, qty=qty, task_id=task_id))
    )


def _move_in(
    tx: Tx,
    site_id: str,
    item_type: ItemType,
    size: Size,
    ops: list[tuple[StockOp, int]],
    delta: dict[str, int],
    take_from: str,
    taken: int,
    task_id: str | None,
) -> None:
    if any(n < 0 for _, n in ops):
        raise ValueError("ledger quantities can't be negative")
    if not any(n for _, n in ops):
        return
    key = (site_id, stock_line_key(item_type, size))
    tx.update(
        StockLine,
        key,
        add={column: n for column, n in delta.items() if n},
        where=[(take_from, ">=", taken)],
        on_fail=InsufficientStock(site_id, item_type, size, taken),
    )
    for op, n in ops:
        if n:
            tx.after_commit(lambda op=op, n=n: _record(tx.repo, key, op, n, task_id))  # type: ignore[misc]


def reserve_in(tx: Tx, site_id: str, item_type: ItemType, size: Size, n: int, task_id: str | None = None) -> None:
    delta = {"available": -n, "reserved": n}
    _move_in(tx, site_id, item_type, size, [(StockOp.reserve, n)], delta, "available", n, task_id)


def settle_in(
    tx: Tx,
    site_id: str,
    item_type: ItemType,
    size: Size,
    *,
    consume: int = 0,
    release: int = 0,
    task_id: str | None = None,
) -> None:
    """End a reservation: ``consume`` was delivered, ``release`` goes back on the shelf."""
    delta = {"reserved": -(consume + release), "delivered": consume, "available": release}
    ops = [(StockOp.consume, consume), (StockOp.release, release)]
    _move_in(tx, site_id, item_type, size, ops, delta, "reserved", consume + release, task_id)


def write_off_in(tx: Tx, site_id: str, item_type: ItemType, size: Size, n: int) -> None:
    """Remove a received item found unusable at the collection point."""
    delta = {"available": -n, "received": -n}
    _move_in(tx, site_id, item_type, size, [(StockOp.adjust, n)], delta, "available", n, None)


def receive_in(tx: Tx, site_id: str, item_type: ItemType, size: Size, n: int) -> None:
    if n < 1:
        raise ValueError("receive at least one")
    key = (site_id, stock_line_key(item_type, size))
    tx.update(
        StockLine,
        key,
        set_={"item_type": item_type, "size": size},
        add={"available": n, "received": n, "reserved": 0, "delivered": 0},
        upsert=True,
    )
    tx.after_commit(lambda: _record(tx.repo, key, StockOp.receive, n, None))


def _run(tx: Tx) -> None:
    try:
        tx.commit()
    except ConditionFailed as exc:  # pragma: no cover - every op above sets on_fail
        raise RuntimeError("ledger condition without an error") from exc


def reserve(repo: Repo, site_id: str, item_type: ItemType, size: Size, n: int) -> None:
    """Raises :class:`InsufficientStock` unless ``available >= n``."""
    tx = repo.tx()
    reserve_in(tx, site_id, item_type, size, n)
    _run(tx)


def release(repo: Repo, site_id: str, item_type: ItemType, size: Size, n: int) -> None:
    tx = repo.tx()
    settle_in(tx, site_id, item_type, size, release=n)
    _run(tx)


def consume(repo: Repo, site_id: str, item_type: ItemType, size: Size, n: int) -> None:
    tx = repo.tx()
    settle_in(tx, site_id, item_type, size, consume=n)
    _run(tx)


def receive(repo: Repo, site_id: str, item_type: ItemType, size: Size, n: int) -> None:
    tx = repo.tx()
    receive_in(tx, site_id, item_type, size, n)
    _run(tx)
