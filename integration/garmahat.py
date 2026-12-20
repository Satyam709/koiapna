"""A small client for the public API, and the steps the tests share. Nothing here imports core."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import requests

MEDIA = Path(__file__).parent.parent / "contracts/fixtures/media"
# A photo of one clean, whole blanket. With live AI it must be a real one: the fixture is a drawing.
ITEM_PHOTO = Path(os.environ.get("ITEM_PHOTO") or MEDIA / "blanket.jpg")
SHELTER, COLLECTION_POINT = "sit_shelter_01", "sit_cp_02"
SHELTER_LAT, SHELTER_LNG = 28.5747, 77.2236

Json = dict[str, Any]


def later(**delta: float) -> str:
    return (datetime.now(UTC) + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


def eventually[T](what: str, check: Callable[[], T | None], within: float = 30) -> T:
    """Poll until ``check`` returns something truthy."""
    deadline = time.monotonic() + within
    while True:
        if found := check():
            return found
        if time.monotonic() > deadline:
            raise AssertionError(f"waited {within:.0f} s for: {what}")
        time.sleep(0.5)


class Api:
    """``who`` is a login name from services/core/scripts/dev_stack.py, or None for the public."""

    def __init__(self, base_url: str, token: Callable[[str], str]) -> None:
        self.base_url, self.token = base_url.rstrip("/"), token

    def send(self, method: str, path: str, who: str | None = None, **kw: Any) -> requests.Response:
        headers = dict(kw.pop("headers", {}))
        if who:
            headers["Authorization"] = f"Bearer {self.token(who)}"
        return requests.request(method, self.base_url + path, headers=headers, timeout=35, allow_redirects=False, **kw)

    def ok(self, method: str, path: str, who: str | None = None, **kw: Any) -> Any:
        reply = self.send(method, path, who, **kw)
        assert reply.status_code in (200, 201), f"{method} {path} as {who}: {reply.status_code} {reply.text[:400]}"
        return reply.json()


class Night:
    """Steps a real night is made of. Everything it creates is closed again by ``clean_up``."""

    def __init__(self, api: Api) -> None:
        self.api = api
        self.needs: list[str] = []

    # ---- stock and needs
    def donate(self, item_type: str, size: str, quantity: int) -> Json:
        """A citizen donates and the collection point scans it in. Returns the item."""
        with ITEM_PHOTO.open("rb") as image:
            check = self.api.ok("POST", "/items/check", files={"image": ("item.jpg", image, "image/jpeg")})
        body = {
            "check_id": check["check_id"], "item_type": item_type, "size": size, "quantity": quantity,
            "handoff": "drop_off", "drop_site_id": COLLECTION_POINT,
        }  # fmt: skip
        item = self.api.ok("POST", "/items", json=body)
        scan = {"event": "received", "site_id": COLLECTION_POINT}
        return dict(self.api.ok("POST", f"/items/{item['item_code']}/scan", "collection", json=scan))

    def available(self, item_type: str, size: str) -> int:
        lines = self.api.ok("GET", "/stock", "desk")
        return sum(s["available"] for s in lines if (s["item_type"], s["size"]) == (item_type, size))

    def ask(self, **body: Any) -> Json:
        """The shelter posts a need."""
        body = {"site_id": SHELTER, "deadline": later(hours=3), "urgency": 3, "note": "integration test", **body}
        need = self.api.ok("POST", "/needs", "shelter", json=body)
        self.needs.append(need["need_id"])
        return dict(need)

    def ask_items(self, item_type: str, size: str, qty: int) -> Json:
        return self.ask(type="items", items=[{"item_type": item_type, "size": size, "qty": qty}])

    def need(self, need_id: str) -> Json:
        return dict(self.api.ok("GET", f"/needs/{need_id}", "desk"))

    # ---- tasks
    def task(self, task_id: str) -> Json:
        return dict(self.api.ok("GET", f"/tasks/{task_id}", "desk"))

    def live_tasks(self, **match: Any) -> list[Json]:
        tasks = self.api.ok("GET", "/map/state", "desk")["tasks"]
        return [t for t in tasks if all(t[k] == v for k, v in match.items())]

    def task_for(self, **match: Any) -> Json:
        return eventually(f"a task for {match}", lambda: self.live_tasks(**match))[0]

    def offered(self, task_id: str, not_to: str | None = None, within: float = 30) -> Json:
        """Wait until the workflow has asked a van (other than ``not_to``)."""

        def check() -> Json | None:
            task = self.task(task_id)
            return task if task["offered_to"] and task["offered_to"] != not_to else None

        return eventually(f"{task_id} to be offered to a van other than {not_to}", check, within)

    def act(self, task_id: str, action: str, van: str, **body: Any) -> Json:
        """One volunteer action. The workflow may move the version in between, so that conflict is read again."""
        for _ in range(5):
            body = {**body, "volunteer_id": van, "version": self.task(task_id)["version"]}
            reply = self.api.send("POST", f"/tasks/{task_id}/{action}", van, json=body)
            if reply.status_code != 409 or reply.json()["error"]["code"] != "VERSION_CONFLICT":
                break
        assert reply.status_code == 200, f"{action} {task_id} as {van}: {reply.status_code} {reply.text[:400]}"
        return dict(reply.json())

    def carry(self, task_id: str, van: str, **outcome: Any) -> Json:
        self.act(task_id, "claim", van)
        self.act(task_id, "pickup", van)
        return self.act(task_id, "deliver", van, **outcome)

    # ---- afterwards
    def clean_up(self) -> None:
        """Cancel what a failed test left open, and let vans bring back what they carry."""
        for need_id in self.needs:
            if self.need(need_id)["status"] in ("open", "partially_fulfilled"):
                self.api.ok("PATCH", f"/needs/{need_id}", "desk", json={"status": "cancelled"})
            eventually(f"{need_id} to have no open tasks", lambda n=need_id: self._close_tasks(n), within=60)

    def _close_tasks(self, need_id: str) -> bool:
        left = self.live_tasks(need_id=need_id)
        for task in left:
            if task["status"] == "picked":
                body = {"volunteer_id": task["volunteer_id"], "version": task["version"], "delivered_qty": 0}
                self.api.send("POST", f"/tasks/{task['task_id']}/deliver", task["volunteer_id"], json=body)
            else:
                body = {"version": task["version"], "reason": "integration test clean-up"}
                self.api.send("POST", f"/tasks/{task['task_id']}/cancel", "desk", json=body)
        return not left


def new_key() -> str:
    return f"integration-{uuid.uuid4()}"
