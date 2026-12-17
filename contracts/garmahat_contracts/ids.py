"""Id generation: ``<prefix>_<ULID>`` and ``GM-XXXX`` item codes.

ULIDs sort by creation time, so ids double as a rough creation order.
"""

from __future__ import annotations

import secrets
import time
from typing import Final, Literal

_CROCKFORD: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
# Item codes are read aloud and typed by hand: no 0/O, 1/I/L, U.
ITEM_CODE_ALPHABET: Final = "23456789ABCDEFGHJKMNPQRSTVWXYZ"

Prefix = Literal["org", "sit", "ned", "ofr", "tsk", "cas", "vol", "chk", "drf", "dnr", "bnd", "evt", "rpl"]


def ulid(now_ms: int | None = None) -> str:
    """26-character Crockford base32 ULID: 48-bit ms timestamp + 80 random bits."""
    ts = int(time.time() * 1000) if now_ms is None else now_ms
    value = (ts << 80) | secrets.randbits(80)
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def new_id(prefix: Prefix, now_ms: int | None = None) -> str:
    return f"{prefix}_{ulid(now_ms)}"


def new_item_code() -> str:
    """Random ``GM-XXXX``. Callers must insert with a uniqueness condition and retry on collision."""
    return "GM-" + "".join(secrets.choice(ITEM_CODE_ALPHABET) for _ in range(4))
