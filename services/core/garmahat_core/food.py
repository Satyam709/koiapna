"""Food safety rules. Times are UTC instants, so midnight and IST need no special case."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final

from garmahat_contracts.enums import Storage
from garmahat_contracts.rules import FOOD_MARGIN_MINUTES

# Minutes after cooking. PLACEHOLDERS pending the FSSAI Schedule 1 check (spec section 15).
WINDOWS: Final[dict[Storage, int]] = {Storage.hot_held: 240, Storage.room_temp: 120, Storage.chilled: 720}


def compute_safe_until(cooked_at: datetime, storage: Storage) -> datetime:
    return cooked_at + timedelta(minutes=WINDOWS[storage])


def latest_arrival(safe_until: datetime) -> datetime:
    """Food must arrive 30 minutes before it stops being safe."""
    return safe_until - timedelta(minutes=FOOD_MARGIN_MINUTES)


def is_too_late(safe_until: datetime, eta_minutes: float, now: datetime) -> bool:
    return now + timedelta(minutes=eta_minutes) > latest_arrival(safe_until)
