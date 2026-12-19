"""Travel times: Amazon Location route matrix, with a straight-line fallback.

Any failure (no calculator, throttling, a pair it can't route) falls back to
distance at Delhi night-driving speed, so matching never stops for maps.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final, Protocol

from garmahat_contracts.geo import haversine_m

from . import config
from .notify import logger

Point = tuple[float, float]
"""``(lat, lng)``"""

ROAD_FACTOR: Final = 1.3  # roads vs straight line
SPEED_KMH: Final = 18.0
MATRIX_MAX: Final = 10  # Esri limit per side per request


class HasPosition(Protocol):
    @property
    def lat(self) -> float: ...
    @property
    def lng(self) -> float: ...


def point(place: HasPosition) -> Point:
    return (place.lat, place.lng)


def estimate_minutes(a: Point, b: Point) -> float:
    km = haversine_m(a[0], a[1], b[0], b[1]) / 1000 * ROAD_FACTOR
    return round(km / SPEED_KMH * 60, 1)


def route_matrix(origins: Sequence[Point], dests: Sequence[Point]) -> list[list[float]]:
    """Minutes from every origin to every destination."""
    out = [[estimate_minutes(a, b) for b in dests] for a in origins]
    calculator = config.env("LOCATION_ROUTE_CALCULATOR")
    if not calculator or not origins or not dests:
        return out
    try:
        client = config.client("location", read_timeout=3, retries=0)
        for i in range(0, len(origins), MATRIX_MAX):
            for j in range(0, len(dests), MATRIX_MAX):
                reply = client.calculate_route_matrix(
                    CalculatorName=calculator,
                    DeparturePositions=[[lng, lat] for lat, lng in origins[i : i + MATRIX_MAX]],
                    DestinationPositions=[[lng, lat] for lat, lng in dests[j : j + MATRIX_MAX]],
                    TravelMode="Car",
                    DepartNow=True,
                )
                for r, row in enumerate(reply["RouteMatrix"]):
                    for c, cell in enumerate(row):
                        if "DurationSeconds" in cell:
                            out[i + r][j + c] = round(cell["DurationSeconds"] / 60, 1)
    except Exception:
        logger.exception("route matrix failed; using straight-line estimates")
    return out


def minutes_between(a: Point, b: Point) -> float:
    return route_matrix([a], [b])[0][0]
