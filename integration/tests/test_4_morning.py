"""Last on purpose: the long wait is over by now, and the promises are checked after everything above."""

from __future__ import annotations

from conftest import Stage
from garmahat import Api, Night


def test_an_unanswered_offer_moves_to_the_next_van(stage: Stage, ignored_offer: tuple[Night, dict]) -> None:
    night, first = ignored_offer
    task = night.offered(first["task_id"], not_to=first["offered_to"], within=stage.claim_wait_s + 60)
    assert task["candidates_tried"] >= 2
    done = night.carry(task["task_id"], task["offered_to"])
    assert done["status"] == "delivered"


def test_the_promises_hold(api: Api) -> None:
    for line in api.ok("GET", "/stock", "desk"):
        assert line["available"] + line["reserved"] + line["delivered"] == line["received"], line
    tonight = api.ok("GET", "/metrics/night", "desk")
    assert tonight["double_claims"] == 0
    assert tonight["expired_food_delivered"] == 0
    assert tonight["ledger_balanced"] is True
