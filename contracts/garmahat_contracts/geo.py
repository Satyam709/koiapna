"""Geohash and distance helpers shared by core, seed data and dedup.

Precision guide: geohash-6 cells are about 1.2 km x 0.6 km (site lookups),
geohash-7 about 150 m x 150 m (duplicate street reports).
"""

from __future__ import annotations

import math
from typing import Final

_BASE32: Final = "0123456789bcdefghjkmnpqrstuvwxyz"
EARTH_RADIUS_M: Final = 6_371_000.0


def geohash_encode(lat: float, lng: float, precision: int = 9) -> str:
    lat_lo, lat_hi = -90.0, 90.0
    lng_lo, lng_hi = -180.0, 180.0
    out: list[str] = []
    bits = 0
    bit_count = 0
    even = True
    while len(out) < precision:
        if even:
            mid = (lng_lo + lng_hi) / 2
            if lng >= mid:
                bits = (bits << 1) | 1
                lng_lo = mid
            else:
                bits <<= 1
                lng_hi = mid
        else:
            mid = (lat_lo + lat_hi) / 2
            if lat >= mid:
                bits = (bits << 1) | 1
                lat_lo = mid
            else:
                bits <<= 1
                lat_hi = mid
        even = not even
        bit_count += 1
        if bit_count == 5:
            out.append(_BASE32[bits])
            bits = 0
            bit_count = 0
    return "".join(out)


def geohash_decode(gh: str) -> tuple[float, float]:
    """Centre of the cell as ``(lat, lng)``."""
    lat_lo, lat_hi = -90.0, 90.0
    lng_lo, lng_hi = -180.0, 180.0
    even = True
    for ch in gh:
        value = _BASE32.index(ch)
        for shift in range(4, -1, -1):
            bit = (value >> shift) & 1
            if even:
                mid = (lng_lo + lng_hi) / 2
                lng_lo, lng_hi = (mid, lng_hi) if bit else (lng_lo, mid)
            else:
                mid = (lat_lo + lat_hi) / 2
                lat_lo, lat_hi = (mid, lat_hi) if bit else (lat_lo, mid)
            even = not even
    return (lat_lo + lat_hi) / 2, (lng_lo + lng_hi) / 2


def geohash_neighbors(gh: str) -> list[str]:
    """The cell itself plus its 8 neighbours (same precision)."""
    lat, lng = geohash_decode(gh)
    # cell size at this precision
    lat_bits = (len(gh) * 5) // 2
    lng_bits = len(gh) * 5 - lat_bits
    dlat = 180.0 / (2**lat_bits)
    dlng = 360.0 / (2**lng_bits)
    cells: list[str] = []
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            cell = geohash_encode(lat + i * dlat, lng + j * dlng, len(gh))
            if cell not in cells:
                cells.append(cell)
    return cells


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))
