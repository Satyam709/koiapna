"""What every client relies on: sign-in, roles, one error shape, safe retries."""

from __future__ import annotations

from typing import Any

import pytest
import requests

from garmahat import MEDIA, Api, Night, later, new_key


def refused(reply: requests.Response, status: int, code: str) -> None:
    assert (reply.status_code, reply.json()["error"]["code"]) == (status, code), reply.text[:400]
    assert reply.json()["error"]["message"]


def test_an_offer_reaches_a_van(ignored_offer: tuple[Night, dict]) -> None:
    _, task = ignored_offer
    assert task["status"] == "offered"
    assert task["offered_to"].startswith("vol_")


def test_staff_routes_need_a_login(api: Api) -> None:
    refused(api.send("GET", "/map/state"), 401, "UNAUTHORIZED")
    refused(api.send("GET", "/map/state", headers={"Authorization": "Bearer forged.token.here"}), 401, "UNAUTHORIZED")


def test_roles_are_enforced(api: Api) -> None:
    refused(api.send("GET", "/map/state", "shelter"), 403, "FORBIDDEN")
    refused(api.send("GET", "/needs", "vol_01"), 403, "FORBIDDEN")
    assert api.ok("GET", "/me", "desk")["role"] == "coordinator"
    assert api.ok("GET", "/me", "vol_01")["volunteer_id"] == "vol_01"


def test_a_volunteer_cannot_act_as_another(api: Api, ignored_offer: tuple[Night, dict]) -> None:
    _, task = ignored_offer
    body = {"volunteer_id": "vol_02", "version": task["version"]}
    refused(api.send("POST", f"/tasks/{task['task_id']}/claim", "vol_01", json=body), 403, "FORBIDDEN")


def photo_upload(data: bytes, kind: str) -> dict[str, Any]:
    return {"files": {"image": ("upload", data, kind)}}


TEXT_FILE = photo_upload((MEDIA / "not_an_image.txt").read_bytes(), "text/plain")
HUGE_PHOTO = photo_upload(b"\xff\xd8\xff" + bytes(4_200_000), "image/jpeg")


@pytest.mark.parametrize(
    ("path", "send", "status", "code"),
    [
        ("/food-offers", {"json": {}}, 422, "VALIDATION_ERROR"),
        ("/items/check", TEXT_FILE, 415, "UNSUPPORTED_MEDIA_TYPE"),
        ("/items/check", HUGE_PHOTO, 413, "PAYLOAD_TOO_LARGE"),
    ],
    ids=["missing fields", "not an image", "photo too large"],
)
def test_bad_requests_share_one_error_shape(api: Api, path: str, send: dict, status: int, code: str) -> None:
    refused(api.send("POST", path, **send), status, code)


def test_unknown_record(api: Api) -> None:
    refused(api.send("GET", "/items/GM-0000"), 404, "NOT_FOUND")


def test_a_retried_post_creates_one_record(night: Night) -> None:
    body = {"type": "meals", "meals": 1, "site_id": "sit_shelter_03", "deadline": later(hours=1), "urgency": 1}
    key = {"Idempotency-Key": new_key()}
    first = night.api.send("POST", "/needs", "shelter", json=body, headers=key)
    night.needs.append(first.json()["need_id"])
    again = night.api.send("POST", "/needs", "shelter", json=body, headers=key)
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    other = night.api.send("POST", "/needs", "shelter", json={**body, "meals": 2}, headers=key)
    refused(other, 422, "IDEMPOTENCY_KEY_REUSED")
