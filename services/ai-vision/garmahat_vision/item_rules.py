"""AI-1 decision rules. The AI gives facts; this code decides, and says why."""

from __future__ import annotations

from garmahat_contracts.models import ItemDecision, ItemFacts

MIN_CONFIDENCE = 0.5

_NAME_EN = {"blanket": "blanket", "jacket": "jacket", "sweater": "sweater", "cap_socks": "cap or pair of socks"}
_NAME_HI = {"blanket": "कंबल", "jacket": "जैकेट", "sweater": "स्वेटर", "cap_socks": "टोपी या मोज़े"}

_REVIEW_EN = "We couldn't check this photo automatically. A volunteer will check the item when you hand it over."
_REVIEW_HI = "हम इस फ़ोटो की जाँच अपने-आप नहीं कर सके। सामान सौंपते समय एक स्वयंसेवक इसे जाँच लेगा।"
_UNSEEN_EN = "We couldn't see a blanket or warm clothing in this photo. Please take another photo in good light."
_UNSEEN_HI = "इस फ़ोटो में हमें कंबल या गर्म कपड़े नहीं दिखे। कृपया अच्छी रोशनी में दूसरी फ़ोटो लें।"
_TORN_EN = "This item looks torn, so we can't pass it on. Thank you for thinking of others tonight."
_TORN_HI = "यह सामान फटा हुआ लग रहा है, इसलिए हम इसे आगे नहीं दे सकते। आज रात दूसरों के बारे में सोचने के लिए धन्यवाद।"
_WASH_EN = "Thank you! Please wash it before you hand it over."
_WASH_HI = "धन्यवाद! कृपया सौंपने से पहले इसे धो लें।"


def unseen() -> ItemDecision:
    """For a blank photo or one with no warm item in it: a kind reject, never an error."""
    return ItemDecision(
        decision="reject",
        reasons=["couldn't see a blanket or warm clothing"],
        message_en=_UNSEEN_EN,
        message_hi=_UNSEEN_HI,
    )


def decide_item(facts: ItemFacts | None) -> ItemDecision:
    if facts is None:
        return ItemDecision(
            decision="needs_review",
            reasons=["automatic check unavailable"],
            message_en=_REVIEW_EN,
            message_hi=_REVIEW_HI,
        )
    if facts.confidence < MIN_CONFIDENCE:
        return ItemDecision(
            decision="needs_review",
            reasons=[f"confidence {facts.confidence:.2f} is below {MIN_CONFIDENCE}"],
            message_en=_REVIEW_EN,
            message_hi=_REVIEW_HI,
        )
    if facts.item_type in ("not_warm_item", "unclear"):
        return unseen()
    if facts.condition == "torn":
        return ItemDecision(decision="reject", reasons=["condition: torn"], message_en=_TORN_EN, message_hi=_TORN_HI)
    if facts.condition is None:  # nobody saw whether it's torn: a person checks
        return ItemDecision(
            decision="needs_review",
            reasons=["condition could not be seen"],
            message_en=_REVIEW_EN,
            message_hi=_REVIEW_HI,
        )
    if facts.stains:
        return ItemDecision(decision="wash_first", reasons=["stains visible"], message_en=_WASH_EN, message_hi=_WASH_HI)
    return ItemDecision(
        decision="accept",
        reasons=[f"{facts.size or 'size unclear'} {facts.item_type}, condition {facts.condition}, no stains"],
        message_en=f"Thank you! Your {_NAME_EN[facts.item_type]} is good to give.",
        message_hi=f"धन्यवाद! आपका दान ({_NAME_HI[facts.item_type]}) देने लायक है।",
    )
