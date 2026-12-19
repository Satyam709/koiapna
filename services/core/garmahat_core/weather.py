"""Temperature and wind for the risk rules, city-wide.

Only a fixed city-centre point is ever sent out: where a person is sleeping must
not leave our systems. WEATHER_TEMP_C / WEATHER_WIND_KMH pin the values for the
replay and the demo.
"""

from __future__ import annotations

import json
import time
import urllib.request

from . import config
from .notify import logger

_URL = "https://api.open-meteo.com/v1/forecast?latitude=28.61&longitude=77.21&current=temperature_2m,wind_speed_10m"
FALLBACK = (8.0, 5.0)  # a typical December night, used when the service is down
_cache: tuple[float, tuple[float, float]] | None = None


def current() -> tuple[float, float]:
    """``(temp_c, wind_kmh)``, cached 15 minutes."""
    global _cache
    if config.env("WEATHER_TEMP_C"):
        return float(config.env("WEATHER_TEMP_C")), float(config.env("WEATHER_WIND_KMH", "5"))
    if _cache and time.monotonic() - _cache[0] < 900:
        return _cache[1]
    try:
        with urllib.request.urlopen(_URL, timeout=2) as response:
            now = json.load(response)["current"]
        value = (float(now["temperature_2m"]), max(0.0, float(now["wind_speed_10m"])))
    except Exception:
        logger.exception("weather unavailable; assuming a typical winter night")
        value = FALLBACK
    _cache = (time.monotonic(), value)
    return value
