"""AI-2 risk rules (team plan weights). Every point added becomes a reason the coordinator sees."""

from __future__ import annotations

from garmahat_contracts.models import TriageFacts, TriageResult

HIGH_AT = 7
MEDIUM_AT = 4
MIN_CONFIDENCE = 0.5
CHILD_REASON = "a child may be in the photo: escalated to the coordinator (Childline 1098)"


def score_risk(facts: TriageFacts | None, temp_c: float, wind_kmh: float, hour_ist: int) -> TriageResult:
    points: list[tuple[int, str]] = []
    if temp_c < 5:
        points.append((3, f"temperature {temp_c:.1f} °C is below 5 °C"))
    elif temp_c < 10:
        points.append((1, f"temperature {temp_c:.1f} °C is below 10 °C"))
    if wind_kmh > 15 and temp_c < 10:
        points.append((1, f"wind {wind_kmh:.0f} km/h makes it feel colder"))
    if 0 <= hour_ist <= 5:
        points.append((1, f"{hour_ist:02d}:00 IST is in the coldest hours"))

    # Only use the photo facts when the AI saw a person and is reasonably sure.
    usable = facts is not None and facts.person_visible and facts.confidence >= MIN_CONFIDENCE
    if usable and facts is not None:
        if facts.covering == "none":
            points.append((3, "no blanket or warm covering"))
        elif facts.covering == "thin":
            points.append((1, "only a thin covering"))
        if facts.posture == "lying":
            points.append((2, "lying down"))
        if facts.apparent_age_group == "elderly":
            points.append((3, "looks elderly"))

    # A possible child always escalates, even on a low-confidence answer: erring that way is safe.
    escalate_child = facts is not None and facts.apparent_age_group == "child"
    score = sum(p for p, _ in points)
    risk = "HIGH" if escalate_child or score >= HIGH_AT else "MEDIUM" if score >= MEDIUM_AT else "LOW"

    reasons = [f"{text} (+{p})" for p, text in points]
    if escalate_child:
        reasons.insert(0, CHILD_REASON)
    if facts is None:
        reasons.append("photo check unavailable: scored on weather and time only, needs review")
    elif not facts.person_visible:
        reasons.append("no person visible in the photo: needs review")
    elif facts.confidence < MIN_CONFIDENCE:
        reasons.append(f"photo check confidence {facts.confidence:.2f} is low: needs review")

    return TriageResult(
        facts=facts,
        risk=risk,
        score=score,
        reasons=reasons,
        escalate_child=escalate_child,
        needs_review=not usable,
    )
