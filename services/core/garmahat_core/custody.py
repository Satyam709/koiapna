"""Chain of custody: every hand-over of a donated item is a status change plus an event."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.enums import ItemStatus
from garmahat_contracts.events import EventType, ItemPayload
from garmahat_contracts.models import DeliveredTo, Item
from garmahat_contracts.rules import IST

from . import clock, notify
from .db import Repo, Row, Tx

EVENT_FOR = {
    ItemStatus.received: EventType.ITEM_RECEIVED,
    ItemStatus.bundled: EventType.ITEM_BUNDLED,
    ItemStatus.in_transit: EventType.ITEM_PICKED,
    ItemStatus.delivered: EventType.ITEM_DELIVERED,
    ItemStatus.rejected: EventType.ITEM_REJECTED,
}


def move_in(
    tx: Tx,
    row: Row[Item],
    to: ItemStatus,
    *,
    site_id: str | None = None,
    site_name: str | None = None,
    task_id: str | None = None,
    volunteer_id: str | None = None,
    proof_key: str | None = None,
    keep_task: bool = True,
    extra: dict[str, Any] | None = None,
) -> Item:
    """Caller has checked the transition. Fails (ConditionFailed) if the item moved meanwhile."""
    item = row.value
    now = clock.now()
    changes: dict[str, Any] = {"status": to, "updated_at": now, "holder_site_id": None}
    if to in (ItemStatus.received, ItemStatus.bundled, ItemStatus.rejected, ItemStatus.delivered):
        changes["holder_site_id"] = site_id
    if not keep_task:
        changes["task_id"] = None
    elif task_id:
        changes["task_id"] = task_id
    if to is ItemStatus.delivered:
        changes["delivered_to"] = DeliveredTo(site_id=site_id, name=site_name or "someone who needed it", at=now)
        changes["proof_key"] = proof_key
    # The donor's home address is only for the pickup: forget it as soon as the item has left.
    tx.update(
        Item,
        item.item_code,
        set_={**changes, "pickup": None, **(extra or {})},
        where=[("status", "=", item.status.value)],
    )
    after = item.model_copy(update=changes)
    tx.event(
        EVENT_FOR[to],
        item.item_code,
        ItemPayload(item=after, site_id=site_id, site_name=site_name, task_id=task_id, volunteer_id=volunteer_id),
    )
    if to is ItemStatus.delivered and row.extra.get("notify"):
        tx.after_commit(lambda: tell_donor(row, after))
    return after


def tell_donor(row: Row[Item], item: Item) -> None:
    if item.delivered_to is None:
        return
    noun, at = item.item_type.value.replace("_", " and "), item.delivered_to.at.astimezone(IST)
    notify.donor(
        row.extra.get("notify"),
        "Your gift arrived",
        f"Your {noun} {item.item_code} reached {item.delivered_to.name} at {at:%-I:%M %p}. Thank you! - Garmahat",
    )


def best_fit(items: list[Item], capacity: int) -> list[Item]:
    """The items that fill ``capacity`` as fully as possible without exceeding it, earlier ones first.

    One code can cover several blankets and can't be split, so taking them in order could strand
    a donation that a better combination would have carried.
    """
    fits: dict[int, list[int]] = {0: []}
    for i, item in enumerate(items):
        for total, chosen in sorted(fits.items(), reverse=True):
            fits.setdefault(total + item.quantity, [*chosen, i])
        fits = {total: chosen for total, chosen in fits.items() if total <= capacity}
    return [items[i] for i in fits[max(fits)]]


def rows(repo: Repo, codes: list[str]) -> list[Row[Item]]:
    return [r for code in codes if (r := repo.find_row(Item, code)) is not None]
