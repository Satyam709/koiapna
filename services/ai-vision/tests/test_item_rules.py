from __future__ import annotations

import itertools
import re
from typing import Any

import pytest
from garmahat_contracts.models import ItemFacts

from garmahat_vision.item_rules import decide_item, unseen
from tests.conftest import ITEM_GOOD

DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def facts(**kw: Any) -> ItemFacts:
    return ItemFacts(**{**ITEM_GOOD, **kw})


RULES = [
    (None, "needs_review"),
    (facts(confidence=0.49), "needs_review"),
    (facts(confidence=0.2, condition="torn"), "needs_review"),
    (facts(item_type="not_warm_item"), "reject"),
    (facts(item_type="unclear"), "reject"),
    (facts(condition="torn"), "reject"),
    (facts(condition="torn", stains=True), "reject"),
    (facts(stains=True), "wash_first"),
    (facts(condition="worn", stains=True), "wash_first"),
    (facts(condition="new"), "accept"),
    (facts(condition="good"), "accept"),
    (facts(condition="worn"), "accept"),
    (facts(confidence=0.5), "accept"),
    (facts(item_type="cap_socks", size="child"), "accept"),
]


@pytest.mark.parametrize(("item", "expected"), RULES)
def test_rules_table(item: ItemFacts | None, expected: str) -> None:
    d = decide_item(item)
    assert d.decision == expected
    assert d.reasons
    assert d.message_en
    assert DEVANAGARI.search(d.message_hi)


def test_torn_is_never_accepted() -> None:
    for item_type, condition, stains, conf in itertools.product(
        ["blanket", "jacket", "sweater", "cap_socks"], ["torn"], [True, False], [0.5, 0.75, 1.0]
    ):
        assert (
            decide_item(facts(item_type=item_type, condition=condition, stains=stains, confidence=conf)).decision
            == "reject"
        )


def test_unseen_is_a_kind_reject() -> None:
    d = unseen()
    assert d.decision == "reject"
    assert "couldn't see" in d.message_en
