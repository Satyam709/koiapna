"""A mini night through the real API, engine and workflow, in memory: ``make -C services/core scenario``.

3 donations, 2 street reports, 1 food lot, 2 vans, one simultaneous claim and
one need cut mid-route. Ends by printing the invariants; exits 1 if any fails.
"""

from __future__ import annotations

import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import local_aws
from garmahat_contracts.enums import SiteKind
from garmahat_contracts.fixtures import FIXTURES_DIR
from garmahat_contracts.models import Invariants, Site, Volunteer
from local_workflow import LocalWorkflow

from garmahat_core import clock, deps, invariants, notify, sweep
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.db import Repo

START = datetime.fromisoformat("2026-12-19T17:30:00+00:00")  # 23:00 IST
CONTEXT = SimpleNamespace(
    function_name="core", memory_limit_in_mb=512, invoked_function_arn="arn:local", aws_request_id="local"
)
DESK = {"sub": "desk", "cognito:groups": "coordinator", "custom:org_id": "org_01"}
SHELTER = {"sub": "shelter", "cognito:groups": "org", "custom:org_id": "org_02"}


def van(volunteer_id: str) -> dict[str, str]:
    return {"sub": volunteer_id, "cognito:groups": "volunteer", "custom:volunteer_id": volunteer_id}


def request(method: str, path: str, body: Any = None, who: dict[str, str] | None = None, photo: bool = False) -> Any:
    from garmahat_core.api.app import handler

    headers, raw = {"Content-Type": "application/json"}, json.dumps(body or {}).encode()
    if photo:
        headers["Content-Type"] = "multipart/form-data; boundary=b"
        parts = [f'--b\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in (body or {}).items()]
        image = (FIXTURES_DIR / "media/blanket.jpg").read_bytes()
        head = '--b\r\nContent-Disposition: form-data; name="image"; filename="p.jpg"\r\n\r\n'
        raw = "".join(parts).encode() + head.encode() + image + b"\r\n--b--\r\n"
    reply = handler(
        {
            "resource": path, "path": path, "httpMethod": method, "headers": headers,
            "queryStringParameters": None, "multiValueQueryStringParameters": None,
            "requestContext": {"requestId": "local", "authorizer": {"claims": who} if who else None},
            "body": base64.b64encode(raw).decode(), "isBase64Encoded": True,
        },
        CONTEXT,
    )  # fmt: skip
    data = json.loads(reply["body"])
    return data if reply["statusCode"] < 400 else {"status": reply["statusCode"], **data}


class Night:
    def __init__(self, repo: Repo, say: Any = print) -> None:
        self.repo, self.say, self.at = repo, say, START
        self.flow = LocalWorkflow(repo).install()
        clock.now = lambda: self.at

    def log(self, text: str) -> None:
        self.say(f"{(self.at + timedelta(hours=5, minutes=30)):%H:%M}  {text}")

    def wait(self, minutes: int) -> None:
        for _ in range(minutes):
            self.at += timedelta(minutes=1)
            self.flow.tick()
            sweep.run(self.repo)

    def act(self, task: dict[str, Any], action: str, volunteer_id: str, **body: Any) -> Any:
        body = {"volunteer_id": volunteer_id, "version": task["version"], **body}
        return request("POST", f"/tasks/{task['task_id']}/{action}", body, van(volunteer_id))

    def tasks(self, **match: Any) -> list[dict[str, Any]]:
        live = request("GET", "/map/state", who=DESK)["tasks"]
        return [t for t in live if all(t[k] == v for k, v in match.items())]


def setup(repo: Repo) -> None:
    """Fixture sites and orgs, empty shelves, and just two vans."""
    local_aws.seed(repo, stock=False)
    for volunteer in repo.scan(Volunteer):
        if volunteer.volunteer_id not in ("vol_02", "vol_04"):
            repo.put(volunteer.model_copy(update={"on_shift": False}))


def run(say: Any = print) -> Invariants:
    repo = Repo(publisher=lambda evt: None)
    deps.override(deps.Deps(repo=repo, ai=FakeAiClient()))
    setup(repo)
    night = Night(repo, say)
    collection = {"sub": "cp", "cognito:groups": "org", "custom:org_id": "org_01"}

    for quantity in (10, 12, 8):
        check = request("POST", "/items/check", photo=True)
        item = request("POST", "/items", {
            "check_id": check["check_id"], "item_type": "blanket", "size": "adult", "quantity": quantity,
            "handoff": "drop_off", "drop_site_id": "sit_cp_02",
        })  # fmt: skip
        scan = {"event": "received", "site_id": "sit_cp_02"}
        request("POST", f"/items/{item['item_code']}/scan", scan, collection)
        night.log(f"Donation {item['item_code']}: {quantity} blankets received at collection point 02")

    def need(site: str, **body: Any) -> dict[str, Any]:
        deadline = clock.iso(night.at + timedelta(hours=3))
        who = SHELTER if repo.get(Site, site).kind is SiteKind.shelter else DESK
        return dict(request("POST", "/needs", {"site_id": site, "deadline": deadline, **body}, who))

    blankets = [{"item_type": "blanket", "size": "adult", "qty": 30}]
    first = need("sit_shelter_01", type="items", items=blankets, urgency=3)
    night.log("Shelter 01 needs 30 blankets")
    (task,) = night.tasks(need_id=first["need_id"])
    night.log(task["explanation"])

    with ThreadPoolExecutor(2) as pool:  # two volunteers, same bundle
        replies = list(pool.map(lambda v: night.act(task, "claim", v), ("vol_02", "vol_04")))
    lost = next(r for r in replies if "error" in r)
    won = next(r for r in replies if "error" not in r)
    night.log(f'Two vans claim at once: {won["volunteer_name"]} wins, the other sees "{lost["error"]["message"]}"')
    night.wait(8)
    picked = night.act(won, "pickup", won["volunteer_id"])
    night.log(f"{won['volunteer_name']} picks up 30 blankets")

    need("sit_op_01", type="items", items=[{**blankets[0], "qty": 25}])
    request("PATCH", f"/needs/{first['need_id']}", {"items": [{**blankets[0], "qty": 10}]}, SHELTER)
    (moved,) = [t for t in night.tasks(volunteer_id=won["volunteer_id"]) if t["task_id"] != task["task_id"]]
    night.log(f"Shelter 01 cuts its need to 10. {moved['explanation']}")
    night.wait(12)
    for stop in (night.tasks(task_id=task["task_id"])[0], moved):
        done = night.act(stop, "deliver", won["volunteer_id"])
        night.log(f"Delivered {done['qty']} at {done['drop']['name']}")
    assert picked["status"] == "picked"

    need("sit_shelter_02", type="meals", meals=60)
    lot = request("POST", "/food-offers", {
        "lat": 28.56, "lng": 77.25, "dishes": ["dal makhani", "roti"], "portions": 80, "veg": True,
        "cooked_at": clock.iso(night.at - timedelta(minutes=20)), "storage": "room_temp", "checklist_ok": True,
    })  # fmt: skip
    (meal,) = night.tasks(offer_id=lot["offer_id"])
    night.log(f"80 wedding meals offered. {meal['explanation']}")
    claimed = night.act(meal, "claim", "vol_04")
    night.wait(10)
    loaded = night.act(claimed, "pickup", "vol_04")
    night.wait(15)
    night.act(loaded, "deliver", "vol_04")
    night.log("60 meals delivered; nobody needs the other 20")

    for lat, outcome in ((28.5689, "declined_helped"), (28.5800, "accepted_shelter")):
        report = request("POST", "/reports", {"lat": lat, "lng": 77.2069}, photo=True)
        case_id = report["case"]["case_id"]
        (visit,) = night.tasks(case_id=case_id)
        night.log(f"Street report, risk {report['case']['triage']['risk']}. {visit['explanation']}")
        claimed = night.act(visit, "claim", "vol_02")
        night.wait(9)
        done = night.act(night.act(claimed, "pickup", "vol_02"), "deliver", "vol_02", outcome=outcome)
        night.log(f"Van 2 arrives after 9 min: {done['outcome']}")

    night.wait(120)
    result = invariants.check(repo)
    say(
        f"\ndouble_claims={result.double_claims} expired_food_delivered={result.expired_food_delivered} "
        f"ledger_balanced={result.ledger_balanced} unresolved={result.unresolved}"
    )
    for id_ in invariants.unresolved(repo):
        say(f"  unresolved: {id_}")
    return result


def main() -> int:
    local_aws.install_environment()
    notify.logger.setLevel("ERROR")
    with local_aws.fake_aws():
        return 0 if run().all_hold() else 1


if __name__ == "__main__":
    sys.exit(main())
