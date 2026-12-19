"""AI-5 morning report: the model writes the words, the numbers come only from NightMetrics.

write_report(metrics) -> ReportText
  1. ask the configured provider (Gemini now, Bedrock later) for English and Hindi text;
  2. verify_numbers: every number in both texts must equal a metric value (or the date);
  3. on a mismatch retry once, then use the deterministic bilingual template.
The template always contains every metric, so the report never depends on a model.
"""

from __future__ import annotations

import re
from typing import Any

from garmahat_contracts.ai import ReportText
from garmahat_contracts.models import NightMetrics

from .llm import LlmUnavailable, extract_json

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]  # fmt: skip
MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर",
             "अक्टूबर", "नवंबर", "दिसंबर"]  # fmt: skip

REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "text_en": {"type": "string", "description": "4-6 short sentences in English"},
        "text_hi": {"type": "string", "description": "the same report in simple Hindi"},
    },
    "required": ["text_en", "text_hi"],
}
REPORT_SYSTEM = (
    "You write a short, warm morning report for Delhi NGO coordinators about last night's work "
    "getting blankets and food to people sleeping outside. Use ONLY the numbers given, written "
    "as digits exactly as given (never as words, never rounded, never added up). Do not mention "
    "any number that is not in the data. No blame, no exaggeration. Mention that double claims "
    "and expired food delivered must be zero and say whether they were."
)


def _allowed_numbers(m: NightMetrics) -> set[float]:
    night = m.night_of
    allowed: set[float] = {float(night.day), float(night.year), float(night.month)}
    for value in m.model_dump().values():
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, int | float):
            allowed.add(round(float(value), 1))
            allowed.add(float(round(value)))
    return allowed


def numbers_in(text: str) -> list[float]:
    plain = text.translate(DEVANAGARI_DIGITS)
    return [float(n.replace(",", "")) for n in _NUMBER.findall(plain)]


def verify_numbers(text: str, m: NightMetrics) -> list[float]:
    """Numbers in `text` that are not metric values (empty list = verified)."""
    allowed = _allowed_numbers(m)
    return [n for n in numbers_in(text) if round(n, 1) not in allowed]


def template_report(m: NightMetrics) -> ReportText:
    night = m.night_of
    day_en = f"{night.day} {MONTHS_EN[night.month - 1]} {night.year}"
    day_hi = f"{night.day} {MONTHS_HI[night.month - 1]} {night.year}"
    wait = f"{m.median_minutes_to_help} minutes" if m.median_minutes_to_help is not None else "n/a"
    wait_hi = f"{m.median_minutes_to_help} मिनट" if m.median_minutes_to_help is not None else "—"
    ok_en = "all checks passed" if _clean(m) else "a check FAILED, see the dashboard"
    ok_hi = "सभी जाँच ठीक रहीं" if _clean(m) else "एक जाँच विफल रही, डैशबोर्ड देखें"
    text_en = (
        f"Night of {day_en}. Blankets delivered: {m.blankets_delivered}. "
        f"Meals rescued: {m.meals_rescued}; meals expired: {m.meals_expired}. "
        f"Median time to help: {wait}. Duplicate street reports: {m.duplicate_pct}%. "
        f"Reroutes after a need changed: {m.reroutes}. "
        f"People who declined a shelter but got warmth: {m.declined_helped}. "
        f"Double claims: {m.double_claims}; expired food delivered: {m.expired_food_delivered}; "
        f"stock ledger balanced: {'yes' if m.ledger_balanced else 'NO'} ({ok_en})."
    )
    text_hi = (
        f"{day_hi} की रात। पहुँचाए गए कंबल: {m.blankets_delivered}। "
        f"बचाया गया खाना: {m.meals_rescued} थाली; ख़राब हुआ: {m.meals_expired}। "
        f"मदद पहुँचने का औसत समय: {wait_hi}। दोहराई गई रिपोर्ट: {m.duplicate_pct}%। "
        f"ज़रूरत बदलने पर रास्ता बदला: {m.reroutes} बार। "
        f"शेल्टर नहीं गए पर गर्माहट मिली: {m.declined_helped} लोग। "
        f"डबल क्लेम: {m.double_claims}; ख़राब खाना पहुँचा: {m.expired_food_delivered}; "
        f"स्टॉक का हिसाब: {'सही' if m.ledger_balanced else 'गड़बड़'} ({ok_hi})।"
    )
    return ReportText(text_en=text_en, text_hi=text_hi, used_template=True)


def _clean(m: NightMetrics) -> bool:
    return m.double_claims == 0 and m.expired_food_delivered == 0 and m.ledger_balanced


def write_report(m: NightMetrics, *, bedrock: Any = None, attempts: int = 2) -> ReportText:
    night = m.night_of
    data = (
        f"Night: {night.isoformat()}\n"
        + "\n".join(f"{k}: {v}" for k, v in m.model_dump().items() if k != "night_of")
        + "\n(duplicate_pct is a percentage; median_minutes_to_help is minutes)"
    )
    for _ in range(attempts):
        try:
            out, _provider = extract_json(
                system=REPORT_SYSTEM,
                user=data,
                tool_name="morning_report",
                schema=REPORT_SCHEMA,
                bedrock_client=bedrock,
            )
        except LlmUnavailable:
            break
        text_en, text_hi = str(out.get("text_en", "")).strip(), str(out.get("text_hi", "")).strip()
        if not text_en or not text_hi:
            continue
        if verify_numbers(text_en, m) or verify_numbers(text_hi, m):
            continue  # a number we did not give it: try again, then fall back
        return ReportText(text_en=text_en, text_hi=text_hi, used_template=False)
    return template_report(m)
