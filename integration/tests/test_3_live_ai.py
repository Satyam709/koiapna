"""Only real models can pass these. Run with LIVE_AI=1 against a stage whose core has AiMode=live."""

from __future__ import annotations

import os
import random
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

from garmahat import ITEM_PHOTO, Api, Night

pytestmark = pytest.mark.live_ai
# Each check holds two Lambdas, and the AWS account allows 10 at once until its quota is raised.
BURST = int(os.environ.get("BURST") or 4)


def test_a_burst_of_photo_checks_is_not_rate_limited(api: Api) -> None:
    photo = ITEM_PHOTO.read_bytes()

    def check(_: int) -> dict:
        return dict(api.ok("POST", "/items/check", files={"image": ("p.jpg", photo, "image/jpeg")}))

    with ThreadPoolExecutor(BURST) as pool:
        answers = list(pool.map(check, range(16)))
    unanswered = [a for a in answers if a["facts"] is None]  # facts are empty when the model gave no answer
    assert not unanswered, f"{len(unanswered)} of {len(answers)} checks got no answer from the model"


def test_a_report_photo_is_blurred_and_viewable(night: Night) -> None:
    api = night.api
    where = {"lat": f"{random.uniform(28.45, 28.70):.5f}", "lng": f"{random.uniform(77.05, 77.30):.5f}"}
    photo = {"image": ("p.jpg", ITEM_PHOTO.read_bytes(), "image/jpeg")}
    case = api.ok("POST", "/reports", data=where, files=photo)["case"]
    task = night.task_for(case_id=case["case_id"])
    night.needs.append(task["need_id"])
    night.carry(task["task_id"], "vol_02", outcome="accepted_shelter")  # nobody is left waiting on the map
    assert case["triage"]["facts"] is not None
    assert case["blurred_image_key"].startswith("media/")
    link = api.send("GET", f"/media?key={case['blurred_image_key']}")
    assert link.status_code == 302
    assert requests.get(link.headers["Location"], timeout=20).headers["Content-Type"] == "image/jpeg"
