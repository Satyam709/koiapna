from __future__ import annotations

import re
from typing import Any

import pytest
from garmahat_contracts.models import TriageFacts

from garmahat_vision.risk_rules import score_risk
from tests.conftest import PERSON_AT_RISK

POINTS = re.compile(r"\(\+(\d+)\)$")


def facts(**kw: Any) -> TriageFacts:
    return TriageFacts(**{**PERSON_AT_RISK, **kw})


@pytest.mark.parametrize("confidence", [0.95, 0.3])
def test_child_always_escalates(confidence: float) -> None:
    calm = facts(apparent_age_group="child", posture="standing", covering="blanket", confidence=confidence)
    r = score_risk(calm, temp_c=20, wind_kmh=0, hour_ist=14)
    assert r.score == 0
    assert r.risk == "HIGH"
    assert r.escalate_child
    assert "Childline" in r.reasons[0]


@pytest.mark.parametrize(
    ("f", "temp", "wind", "hour"),
    [
        (facts(), 4, 20, 2),
        (facts(apparent_age_group="elderly", covering="thin", posture="sitting"), 7, 16, 23),
        (facts(covering="blanket", posture="standing"), 12, 30, 12),
        (None, 3, 5, 4),
        (facts(apparent_age_group="child"), 6, 0, 1),
    ],
)
def test_reasons_match_points(f: TriageFacts | None, temp: float, wind: float, hour: int) -> None:
    r = score_risk(f, temp, wind, hour)
    assert sum(int(m.group(1)) for x in r.reasons if (m := POINTS.search(x))) == r.score


def test_ai_failure_temperature_only_needs_review() -> None:
    r = score_risk(None, temp_c=3, wind_kmh=20, hour_ist=2)
    assert r.score == 3 + 1 + 1
    assert r.risk == "MEDIUM"
    assert r.needs_review
    assert not r.escalate_child


def test_all_weights_reach_high() -> None:
    r = score_risk(facts(apparent_age_group="elderly"), temp_c=4, wind_kmh=20, hour_ist=3)
    assert r.score == 3 + 1 + 1 + 3 + 2 + 3
    assert r.risk == "HIGH"
    assert not r.needs_review


@pytest.mark.parametrize(
    ("temp", "wind", "hour", "expected"),
    [
        (4.9, 0, 12, 3),
        (5.0, 0, 12, 1),
        (9.9, 16, 12, 2),
        (10.0, 30, 12, 0),
        (8, 15, 12, 1),
        (20, 0, 0, 1),
        (20, 0, 5, 1),
        (20, 0, 6, 0),
    ],
)
def test_weather_and_hour_boundaries(temp: float, wind: float, hour: int, expected: int) -> None:
    assert score_risk(None, temp, wind, hour).score == expected


@pytest.mark.parametrize(
    ("score_facts", "temp", "expected"), [((3, 2), 20, "MEDIUM"), ((3, 2), 4, "HIGH"), ((1, 0), 8, "LOW")]
)
def test_levels(score_facts: tuple[int, int], temp: float, expected: str) -> None:
    covering = {3: "none", 1: "thin"}[score_facts[0]]
    posture = "lying" if score_facts[1] else "standing"
    assert score_risk(facts(covering=covering, posture=posture), temp, 0, 12).risk == expected


@pytest.mark.parametrize("f", [facts(person_visible=False), facts(confidence=0.3)])
def test_unsure_facts_add_no_points_and_need_review(f: TriageFacts) -> None:
    r = score_risk(f, temp_c=20, wind_kmh=0, hour_ist=12)
    assert r.score == 0
    assert r.needs_review
