"""The three journeys end to end, and the two hard parts: simultaneous claims and a need that changes mid-route."""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor

from garmahat import ITEM_PHOTO, SHELTER, SHELTER_LAT, SHELTER_LNG, Night, eventually, later


def test_a_donated_item_reaches_the_shelter(night: Night) -> None:
    item = night.donate("cap_socks", "child", 2)
    assert item["status"] == "received"
    # Ask for everything on the shelf, so a leftover from an earlier run can't travel instead of this item.
    need = night.ask_items("cap_socks", "child", night.available("cap_socks", "child"))
    task = night.task_for(need_id=need["need_id"])
    assert item["item_code"] in task["item_codes"]
    assert task["explanation"]

    done = night.carry(task["task_id"], "vol_01")

    assert done["status"] == "delivered"
    tracking = night.api.ok("GET", f"/items/{item['item_code']}")  # what the donor sees, without a login
    assert tracking["item"]["status"] == "delivered"
    assert tracking["item"]["delivered_to"]
    assert night.need(need["need_id"])["status"] == "fulfilled"


def test_wedding_food_reaches_the_shelter(night: Night) -> None:
    need = night.ask(type="meals", meals=20)
    offer = {
        "lat": SHELTER_LAT, "lng": SHELTER_LNG, "dishes": ["dal makhani", "roti"], "portions": 20, "veg": True,
        "cooked_at": later(minutes=-10), "storage": "hot_held", "checklist_ok": True,
    }  # fmt: skip
    lot = night.api.ok("POST", "/food-offers", json=offer)
    task = night.task_for(offer_id=lot["offer_id"])
    assert (task["need_id"], task["qty"]) == (need["need_id"], 20)

    night.carry(task["task_id"], "vol_04")  # food only travels with an FSSAI-registered organisation

    assert night.need(need["need_id"])["status"] == "fulfilled"
    assert night.api.ok("GET", f"/food-offers/{lot['offer_id']}")["portions_delivered"] == 20


def test_food_that_is_already_unsafe_is_refused(night: Night) -> None:
    offer = {
        "lat": SHELTER_LAT, "lng": SHELTER_LNG, "dishes": ["kheer"], "portions": 20, "veg": True,
        "cooked_at": later(hours=-13), "storage": "chilled", "checklist_ok": True,
    }  # fmt: skip
    reply = night.api.send("POST", "/food-offers", json=offer)
    assert (reply.status_code, reply.json()["error"]["code"]) == (422, "TOO_LATE")


def test_a_street_report_brings_a_van(night: Night) -> None:
    # A random spot, so it is never within 150 m of another report from the last 45 minutes.
    where = {"lat": f"{random.uniform(28.45, 28.70):.5f}", "lng": f"{random.uniform(77.05, 77.30):.5f}"}
    with ITEM_PHOTO.open("rb") as image:
        report = night.api.ok("POST", "/reports", data=where, files={"image": ("p.jpg", image, "image/jpeg")})
    case = report["case"]
    assert report["dusib"]["call"] == "14461"
    assert case["triage"]["risk"] in ("LOW", "MEDIUM", "HIGH")
    assert case["triage"]["reasons"]
    assert "raw/" not in str(report)  # only the blurred copy may ever be named
    task = night.task_for(case_id=case["case_id"])
    night.needs.append(task["need_id"])

    night.carry(task["task_id"], "vol_02", outcome="accepted_shelter")  # this outcome doesn't use up the van's kit

    closed = night.api.ok("GET", f"/cases/{case['case_id']}", "desk")
    assert (closed["status"], closed["outcome"]) == ("closed", "accepted_shelter")


def test_two_vans_claim_at_once_and_one_wins(night: Night) -> None:
    night.donate("jacket", "adult", 1)
    need = night.ask_items("jacket", "adult", 1)
    task_id = night.task_for(need_id=need["need_id"])["task_id"]
    version = night.offered(task_id)["version"]  # nothing else changes the task until the offer runs out

    def claim(van: str) -> tuple[int, dict]:
        body = {"volunteer_id": van, "version": version}
        reply = night.api.send("POST", f"/tasks/{task_id}/claim", van, json=body)
        return reply.status_code, reply.json()

    vans = ["vol_01", "vol_02", "vol_03", "vol_05"]
    for van in vans:
        night.api.token(van)  # sign in first, so the claims really leave together
    with ThreadPoolExecutor(len(vans)) as pool:
        replies = list(pool.map(claim, vans))

    assert sorted(status for status, _ in replies) == [200, 409, 409, 409]
    winner = next(body for status, body in replies if status == 200)["volunteer_id"]
    for status, body in replies:
        if status == 409:
            assert body["error"]["code"] == "ALREADY_CLAIMED"
            assert body["current"]["volunteer_id"] == winner
    night.act(task_id, "pickup", winner)
    night.act(task_id, "deliver", winner)


def test_a_need_cut_mid_route_changes_the_load(night: Night) -> None:
    """On AWS this goes through the Needs table stream, which no unit test can cover."""
    for _ in range(3 - night.available("blanket", "child")):  # the 2 brought back are there for the next run
        night.donate("blanket", "child", 1)
    need = night.ask_items("blanket", "child", 3)
    task_id = night.task_for(need_id=need["need_id"])["task_id"]
    assert night.task(task_id)["qty"] == 3
    before = night.available("blanket", "child")
    night.act(task_id, "claim", "vol_03")
    night.act(task_id, "pickup", "vol_03")

    cut = {"items": [{"item_type": "blanket", "size": "child", "qty": 1}]}
    night.api.ok("PATCH", f"/needs/{need['need_id']}", "shelter", json=cut)

    eventually("the van's load to drop to 1", lambda: night.task(task_id)["qty"] == 1)
    night.act(task_id, "deliver", "vol_03")
    assert night.need(need["need_id"])["status"] == "fulfilled"
    assert night.available("blanket", "child") == before + 2
    assert night.task(task_id)["drop"]["site_id"] == SHELTER
