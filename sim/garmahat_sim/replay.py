"""OPS-3 replay: play the cold-night scenario through the API and check the four invariants.

Each scenario minute: due donations (check, create, later scan-in), needs, food offers and street
reports go in; every van's bot looks at the tasks offered to it and accepts, declines or ignores
them on seeded odds, then picks up and delivers; the coordinator assigns escalated tasks. Two hard
parts are scripted: two vans claiming the same task at once (exactly one wins) and a shelter cutting
its need while the van is on the road. Same seed, same choices: core's ids are random, so every
choice rolls on the scenario's own names (``need_04``, ``food_02``...) and tasks are handled in
the order of those names, never by task id.

The clock is pluggable: tests and local runs use core's LocalWorkflow and a virtual clock; the demo
stage uses real time compressed by TIME_SCALE.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from garmahat_contracts.models import Invariants

from .scenario import Scenario
from .transport import COLLECTION, DESK, SHELTER, Reply, Transport, van

# Refusals that are part of a normal night, not replay errors.
EXPECTED = {"ALREADY_CLAIMED", "VERSION_CONFLICT", "INVALID_TRANSITION", "KIT_EMPTY", "FSSAI_REQUIRED",
            "NOT_VETTED", "TOO_LATE", "INSUFFICIENT_STOCK"}  # fmt: skip
FOOD_VANS = ("vol_04", "vol_05")  # org_03 is the only FSSAI-registered org in the fixtures
OUTREACH_VANS = ("vol_01", "vol_02", "vol_03")  # vetted, with van kits
DRAIN_LIMIT_MIN = 240


class Clock(Protocol):
    def now(self) -> datetime: ...
    def advance(self, minutes: int) -> None: ...


def roll(seed: int, *parts: object) -> float:
    digest = hashlib.sha256(":".join(map(str, (seed, *parts))).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def pick(weights: dict[str, float], r: float) -> str:
    acc = 0.0
    for name, w in weights.items():
        acc += w
        if r < acc:
            return name
    return next(reversed(weights))


@dataclass
class ReplayResult:
    invariants: Invariants
    double_claim: dict[str, int] = field(default_factory=dict)
    need_change: dict[str, Any] | None = None
    too_late: list[str] = field(default_factory=list)
    expired_on_van: list[str] = field(default_factory=list)  # food that went unsafe after pickup (picked -> expired)
    errors: list[str] = field(default_factory=list)
    calls: int = 0
    minutes: int = 0
    choices: list[tuple[int, str, str, str]] = field(default_factory=list)  # (t, task, van, choice)

    @property
    def passed(self) -> bool:
        return self.invariants.all_hold() and not self.errors and sorted(self.double_claim.values()) == [200, 409]

    def line(self) -> str:
        i = self.invariants
        return (
            f"double_claims={i.double_claims} expired_food_delivered={i.expired_food_delivered} "
            f"ledger_balanced={i.ledger_balanced} unresolved={i.unresolved}"
        )


class Replay:
    def __init__(
        self,
        api: Transport,
        scenario: Scenario,
        clock: Clock,
        *,
        invariants: Callable[[], Invariants],
        log: Callable[[str], None] = lambda _: None,
        progress: Callable[[float], None] = lambda _: None,
        stop: Callable[[], bool] = lambda: False,
    ) -> None:
        self.api, self.sc, self.clock, self.check, self.log, self.progress = (
            api, scenario, clock, invariants, log, progress,
        )  # fmt: skip
        self.seed = scenario.seed
        self.stop = stop
        self.t = 0
        self.scans: dict[int, list[tuple[str, str]]] = {}
        self.next_step: dict[str, int] = {}
        self.decided: set[tuple[str, str, int]] = set()
        self.names: dict[str, str] = {}  # core id (need, food lot, case, item code) -> scenario key
        self.task_names: dict[str, str] = {}
        self.on_van: set[str] = set()  # task ids picked up and not yet delivered
        self.result = ReplayResult(invariants=Invariants(double_claims=0, expired_food_delivered=0,
                                                         ledger_balanced=True, unresolved=0))  # fmt: skip

    # ------------------------------------------------------------------ plumbing
    def call(self, method: str, path: str, body: Any = None, who: dict[str, str] | None = None, **kw: Any) -> Reply:
        reply = self.api(method, path, body, who, **kw)
        self.result.calls += 1
        if not reply.ok and reply.code not in EXPECTED:
            self.result.errors.append(f"t={self.t} {method} {path} -> {reply.status} {reply.code}")
        return reply

    def iso(self, minutes_from_now: int = 0) -> str:
        at = self.clock.now() + timedelta(minutes=minutes_from_now)
        return at.strftime("%Y-%m-%dT%H:%M:%SZ")

    def key(self, *parts: object) -> str:
        return hashlib.sha256(":".join(map(str, (self.seed, *parts))).encode()).hexdigest()[:32]

    def remember(self, core_id: Any, scenario_key: str) -> None:
        if isinstance(core_id, str):
            self.names[core_id] = scenario_key

    def _base_name(self, task: dict[str, Any]) -> str:
        source = {"meals": task.get("offer_id"), "outreach": task.get("case_id")}.get(task["kind"]) or task["need_id"]
        items = "+".join(sorted(self.names.get(c, "?") for c in task.get("item_codes") or []))
        return f"{task['kind']}:{self.names.get(source, '?')}:{self.names.get(task['need_id'], '-')}:{items}"

    def _tie_break(self, task: dict[str, Any]) -> tuple[str, ...]:
        stops = [str((task.get(s) or {}).get("site_id")) for s in ("pickup", "drop")]
        return (self._base_name(task), str(task.get("item_type")), str(task.get("size")), str(task.get("qty")), *stops)

    def name(self, task: dict[str, Any]) -> str:
        """A stable name for a task, from the scenario inputs it serves (its id is random)."""
        tid = task["task_id"]
        if tid not in self.task_names:
            base, taken = self._base_name(task), set(self.task_names.values())
            name, n = base, 1
            while name in taken:
                n += 1
                name = f"{base}#{n}"
            self.task_names[tid] = name
        return self.task_names[tid]

    def in_order(self, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for task in sorted((t for t in tasks if t["task_id"] not in self.task_names), key=self._tie_break):
            self.name(task)  # name new tasks in a stable order, so "#2" never depends on the API's order
        return sorted(tasks, key=self.name)

    def live_tasks(self) -> list[dict[str, Any]]:
        reply = self.call("GET", "/map/state", who=DESK)
        return self.in_order(list(reply.data.get("tasks", []))) if reply.ok else []

    # ------------------------------------------------------------------ scenario inputs
    def due_inputs(self) -> None:
        for d in (d for d in self.sc.donations if d.t == self.t):
            check = self.call("POST", "/items/check", photo=True)
            if not check.ok or check.data.get("decision", {}).get("decision") == "reject":
                continue
            item_body = {"check_id": check.data["check_id"], "item_type": d.item_type, "size": d.size,
                         "quantity": d.quantity, "handoff": "drop_off", "drop_site_id": d.drop_site_id}  # fmt: skip
            item = self.call("POST", "/items", item_body, key=self.key(d.key, "create"))
            if item.ok:
                self.remember(item.data.get("item_code"), d.key)
                self.scans.setdefault(self.t + d.scan_after, []).append((item.data["item_code"], d.drop_site_id))
        for code, site in self.scans.pop(self.t, []):
            self.call("POST", f"/items/{code}/scan", {"event": "received", "site_id": site}, COLLECTION)
        for n in (n for n in self.sc.needs if n.t == self.t):
            body: dict[str, Any] = {"type": n.type, "site_id": n.site_id, "deadline": self.iso(n.deadline_after),
                                    "urgency": n.urgency}  # fmt: skip
            body |= {"items": n.items} if n.type == "items" else {"meals": n.meals}
            who = SHELTER if n.site_id.startswith("sit_shelter") else DESK
            need = self.call("POST", "/needs", body, who, key=self.key(n.key))
            if need.ok:
                self.remember(need.data.get("need_id"), n.key)
        for f in (f for f in self.sc.food if f.t == self.t):
            body = {"lat": f.lat, "lng": f.lng, "dishes": f.dishes, "portions": f.portions, "veg": f.veg,
                    "cooked_at": self.iso(-f.cooked_before), "storage": f.storage, "checklist_ok": True}  # fmt: skip
            reply = self.call("POST", "/food-offers", body, key=self.key(f.key))
            if reply.ok:
                self.remember(reply.data.get("offer_id"), f.key)
            if reply.code == "TOO_LATE":
                self.result.too_late.append(f.key)
                if f.expect != "too_late":
                    self.result.errors.append(f"{f.key} refused as too late")
            elif f.expect == "too_late":
                self.result.errors.append(f"{f.key} should have been refused as too late")
        for r in (r for r in self.sc.reports if r.t == self.t):
            report = self.call("POST", "/reports", {"lat": r.lat, "lng": r.lng}, photo=r.photo, key=self.key(r.key))
            if report.ok and isinstance(report.data.get("case"), dict):
                self.remember(report.data["case"].get("case_id"), r.key)

    # ------------------------------------------------------------------ volunteers and the desk
    def act(self, task: dict[str, Any], action: str, vol: str, **extra: Any) -> Reply:
        """On a version conflict, reload the task and retry once with its new version."""
        body = {"volunteer_id": vol, "version": task["version"], **extra}
        reply = self.call("POST", f"/tasks/{task['task_id']}/{action}", body, van(vol))
        if reply.code == "VERSION_CONFLICT":
            fresh = self.call("GET", f"/tasks/{task['task_id']}", who=van(vol))
            if fresh.ok:
                body["version"] = fresh.data["version"]
                reply = self.call("POST", f"/tasks/{task['task_id']}/{action}", body, van(vol))
        return reply

    def bots(self) -> None:
        odds = self.sc.odds
        for vol in self.sc.vans:
            reply = self.call("GET", "/tasks", who=van(vol), query={"volunteer_id": vol})
            if not reply.ok:
                continue
            for task in self.in_order(list(reply.data)):
                tid, status, name = task["task_id"], task["status"], self.name(task)
                if status == "offered" and task.get("offered_to") == vol:
                    mark = (tid, vol, task["version"])
                    if mark in self.decided:
                        continue
                    self.decided.add(mark)
                    choice = pick({"accept": odds.accept, "decline": odds.decline, "ignore": odds.ignore},
                                  roll(self.seed, name, vol, "offer"))  # fmt: skip
                    self.result.choices.append((self.t, name, vol, choice))
                    if choice == "accept":
                        claimed = self.act(task, "claim", vol)
                        if claimed.ok:
                            self.next_step[tid] = self.t + 3 + int(roll(self.seed, name, "go") * 10)
                        else:  # cannot take it (kit, FSSAI, vetting): say no so the next van is asked
                            current = claimed.data.get("current") if isinstance(claimed.data, dict) else None
                            self.act(current or task, "decline", vol)
                    elif choice == "decline":
                        self.act(task, "decline", vol)
                elif status == "claimed" and task.get("volunteer_id") == vol:
                    due = self.t >= self.next_step.setdefault(tid, self.t + 3)
                    if due and self.act(task, "pickup", vol).ok:
                        self.on_van.add(tid)
                        self.next_step[tid] = self.t + 5 + int(roll(self.seed, name, "drive") * 15)
                elif status == "picked" and task.get("volunteer_id") == vol and self.t >= self.next_step.get(tid, 0):
                    extra = {}
                    if task["kind"] == "outreach":
                        extra["outcome"] = pick(odds.outcome, roll(self.seed, name, "outcome"))
                    if self.act(task, "deliver", vol, **extra).ok:
                        self.on_van.discard(tid)
                elif status == "expired" and tid in self.on_van:
                    # Core expires food that goes unsafe on the van (the one system-only move, picked -> expired):
                    # a normal outcome, not an error. The van stops; the food is never delivered.
                    self.on_van.discard(tid)
                    self.result.expired_on_van.append(name)
                    self.log(f"{tid} ({name}) expired on the van: the food went unsafe before delivery")

    def capable(self, task: dict[str, Any]) -> tuple[str, ...]:
        if task["kind"] == "meals":
            return FOOD_VANS
        if task["kind"] == "outreach":
            return OUTREACH_VANS
        return tuple(v for v in self.sc.vans if v != "vol_06")

    def review(self, cases: list[dict[str, Any]]) -> None:
        """Dedup leaves unsure pairs to a person. The desk merges a repeat into that person's open report and
        sends anyone else their own visit. Core's own fallback waits 10 real minutes, longer than a 20x night."""
        person = {r.key: r.repeat_of or r.key for r in self.sc.reports}
        who = {c["case_id"]: person.get(self.names.get(c["case_id"], "")) for c in cases}
        unsure = [c for c in cases if c["status"] == "possible_duplicate"]
        for case in sorted(unsure, key=lambda c: self.names.get(c["case_id"], "")):
            me = who[case["case_id"]]
            same = [c for c in cases if c not in unsure and me is not None and who[c["case_id"]] == me]
            body: dict[str, Any] = {"action": "keep_separate"}
            if same:
                body = {"action": "merge", "merge_into": min(same, key=lambda c: str(c["reported_at"]))["case_id"]}
            self.call("POST", f"/cases/{case['case_id']}/review", body, DESK)

    def desk(self) -> None:
        """The coordinator settles possible duplicates, then assigns what nobody took (TASK_ESCALATED),
        least busy capable van first."""
        reply = self.call("GET", "/map/state", who=DESK)
        if not reply.ok:
            return
        self.review(list(reply.data.get("cases", [])))
        tasks = self.in_order(list(reply.data.get("tasks", [])))
        load = {v: sum(t.get("volunteer_id") == v and t["status"] in ("claimed", "picked") for t in tasks)
                for v in self.sc.vans}  # fmt: skip
        for task in (t for t in tasks if t["status"] == "escalated"):
            for vol in sorted(self.capable(task), key=lambda v: (load[v], v)):
                body = {"volunteer_id": vol, "version": task["version"]}
                if self.call("POST", f"/tasks/{task['task_id']}/assign", body, DESK).ok:
                    load[vol] += 1
                    self.next_step[task["task_id"]] = self.t + 3
                    break

    # ------------------------------------------------------------------ the two hard parts
    def double_claim(self) -> bool:
        task = next((t for t in self.live_tasks() if t["status"] == "offered" and t["kind"] == "items"), None)
        if task is None:
            return False
        vans = [v for v in self.capable(task) if v != task.get("offered_to")][:2]
        statuses: dict[str, int] = {}

        def claim(vol: str) -> None:
            statuses[vol] = self.api("POST", f"/tasks/{task['task_id']}/claim",
                                     {"volunteer_id": vol, "version": task["version"]}, van(vol)).status  # fmt: skip

        threads = [threading.Thread(target=claim, args=(v,)) for v in vans]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self.result.double_claim = statuses
        winner = next((v for v, s in statuses.items() if s == 200), None)
        if winner:
            self.next_step[task["task_id"]] = self.t + 3
        self.log(f"two vans claim {task['task_id']} at once: {statuses}")
        return sorted(statuses.values()) == [200, 409]  # anything else: try again on the next offered task

    def need_change(self) -> bool:
        task = next((t for t in self.live_tasks() if t["status"] == "picked" and t["kind"] == "items"), None)
        if task is None:
            return False
        need = self.call("GET", f"/needs/{task['need_id']}", who=DESK)
        if not need.ok:
            return False
        cut = [{"item_type": ln["item_type"], "size": ln["size"], "qty": max(1, ln["qty"] // 2)}
               for ln in need.data.get("items") or []]  # fmt: skip
        reply = self.call("PATCH", f"/needs/{task['need_id']}", {"items": cut}, DESK)
        self.result.need_change = {"need_id": task["need_id"], "task_id": task["task_id"], "ok": reply.ok}
        self.log(f"{task['need_id']} cut to {cut} while {task['task_id']} is on the road")
        return True

    # ------------------------------------------------------------------ main loop
    def run(self) -> ReplayResult:
        claimed_twice = changed = False
        limit = self.sc.duration_min + DRAIN_LIMIT_MIN
        while self.t <= limit and not self.stop():
            if self.t <= self.sc.duration_min:
                self.due_inputs()
            if not claimed_twice and self.t >= self.sc.double_claim_at:
                claimed_twice = self.double_claim()
            self.bots()
            if not changed and self.t >= self.sc.need_change_at:
                changed = self.need_change()
            if self.t % 5 == 0:
                self.desk()
            self.progress(min(1.0, self.t / self.sc.duration_min))
            settling = self.t >= self.sc.duration_min and self.t % 10 == 0 and not self.scans
            if settling and self.check().unresolved == 0:
                break
            self.clock.advance(1)
            self.t += 1
        if not changed:
            self.result.errors.append("need change: no van was on the road with an items task")
        self.result.invariants = self.check()
        self.result.minutes = self.t
        return self.result
