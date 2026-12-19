"""Closing a food lot honestly: what was delivered, and what expired."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.enums import FoodLotStatus
from garmahat_contracts.events import EventType, FoodPayload
from garmahat_contracts.models import FoodLot

from . import clock, food, notify
from .db import Repo, retrying
from .needs import save_lot_in

OPEN = (FoodLotStatus.open, FoodLotStatus.matched)


def settle(repo: Repo, offer_id: str, reason: str | None = None) -> FoodLot:
    """Close the lot once nothing is moving and no more of it can be sent. Safe to call any time."""

    def attempt() -> FoodLot:
        row = repo.get_row(FoodLot, offer_id)
        lot = row.value
        moving = row.extra.get("open_tasks") or 0
        sendable = lot.portions > lot.portions_allocated and not food.is_too_late(lot.safe_until, 0, clock.now())
        if lot.status not in OPEN or moving or sendable:
            return lot
        expired = lot.portions - lot.portions_delivered
        why = reason or "No volunteer could reach it 30 minutes before safe-until."
        changes: dict[str, Any] = {"updated_at": clock.now()}
        if lot.portions_delivered:
            changes["status"] = FoodLotStatus.delivered
            changes["status_reason"] = f"{expired} portions were not delivered in time." if expired else None
        else:
            changes["status"] = FoodLotStatus.expired_unclaimed
            changes["status_reason"] = why
        tx = repo.tx()
        after = save_lot_in(tx, row, changes)
        if expired:
            tx.event(
                EventType.FOOD_EXPIRED,
                offer_id,
                FoodPayload(food_lot=after, reason=changes["status_reason"], portions=expired),
            )
        if lot.portions_delivered:
            tx.event(EventType.FOOD_DELIVERED, offer_id, FoodPayload(food_lot=after))
            tx.after_commit(
                lambda: notify.donor(
                    row.extra.get("notify"),
                    "Your food arrived",
                    f"Your food fed about {lot.portions_delivered} people tonight. Thank you! - Garmahat",
                )
            )
        tx.commit()
        return after

    return retrying(attempt)
