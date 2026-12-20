from __future__ import annotations

from typing import Any

import pytest

from garmahat_sim.local import run_local
from garmahat_sim.scenario import generate


def test_mini_night_holds_the_invariants() -> None:
    lines: list[str] = []
    result = run_local(generate(42, "mini"), log=lines.append)
    assert result.errors == [], result.errors
    assert result.invariants.all_hold(), (result.line(), lines)
    assert sorted(result.double_claim.values()) == [200, 409]  # two vans, one bundle: exactly one wins
    assert result.need_change and result.need_change["ok"]  # the van on the road is re-planned
    assert result.too_late == ["food_02"]  # the safety gate refused the late lot
    assert result.passed


@pytest.mark.slow
def test_full_night_holds_the_invariants() -> None:
    result = run_local(log=print)
    print(f"{result.minutes} scenario minutes, {result.calls} API calls\n{result.line()}")
    assert result.passed, result.errors[:10]


def test_same_seed_same_night() -> None:
    """OPS-3 acceptance: core's ids are random, but two runs of one seed make the same choices."""
    first, second = (run_local(generate(42, "mini"), log=lambda _: None) for _ in range(2))
    assert first.choices and first.choices == second.choices
    assert (first.minutes, first.calls, first.line()) == (second.minutes, second.calls, second.line())


def test_reports_send_their_street_photo_and_item_checks_the_blanket(monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib

    from garmahat_sim import transport
    from garmahat_sim.scenario import PHOTO_DIR

    sent: list[tuple[str, str]] = []
    real = transport.photo_bytes

    def spy(photo: bool | str) -> bytes:
        data = real(photo)
        sent.append((str(photo), hashlib.sha256(data).hexdigest()))
        return data

    monkeypatch.setattr(transport, "photo_bytes", spy)
    scenario = generate(42, "mini")
    run_local(scenario, log=lambda _: None)
    street = {h for p, h in sent if p.endswith(".jpg")}
    expected = {hashlib.sha256((PHOTO_DIR / r.photo).read_bytes()).hexdigest() for r in scenario.reports}
    assert street == expected
    assert hashlib.sha256(transport.PHOTO).hexdigest() not in street  # no report sends the blanket photo
    assert sum(p == "True" for p, _ in sent) == len(scenario.donations)


def test_food_that_goes_unsafe_on_the_van_is_expired_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A gap in the contract: core moves a picked food task to expired when its safe-until passes on the van.
    The replay treats that as a normal end: no error, no delivery, and the invariants still hold."""
    from garmahat_contracts.models import Task
    from garmahat_core import tasks
    from garmahat_core.db import Repo

    from garmahat_sim import local

    expired: list[str] = []
    real_advance = local.VirtualClock.advance

    def advance(self: local.VirtualClock, minutes: int) -> None:
        real_advance(self, minutes)
        if not expired:  # the first meals task on a van goes unsafe (as sweep.expire_tasks does after safe_until)
            picked = [t for t in self.repo.scan(Task) if t.kind == "meals" and t.status == "picked"]
            if picked:
                expired.append(picked[0].task_id)
                tasks.expire(self.repo, picked[0].task_id, "food went unsafe on the van")

    monkeypatch.setattr(local.VirtualClock, "advance", advance)
    final: dict[str, Any] = {}

    def after(repo: Repo) -> None:
        final["status"] = repo.get(Task, expired[0]).status.value

    result = run_local(generate(42, "mini"), log=lambda _: None, after=after)
    assert expired, "no meals task was ever picked up in the mini night"
    assert final["status"] == "expired"
    assert len(result.expired_on_van) == 1 and result.expired_on_van[0].startswith("meals:")
    assert result.errors == [] and result.invariants.all_hold(), (result.errors, result.line())
    assert result.invariants.expired_food_delivered == 0


def test_the_desk_reviews_possible_duplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    """Core's fallback frees an unreviewed duplicate after 10 REAL minutes. At 20x that is longer than the night,
    so on the demo stage only the desk can close one. With the fallback off, the night must still end clean."""
    from garmahat_contracts.models import Case
    from garmahat_core import sweep
    from garmahat_core.db import Repo

    monkeypatch.setattr(sweep, "review_duplicates", lambda repo: None)
    scenario = generate(42, "mini")
    first = scenario.reports[0]
    again = first.model_copy(
        update={"key": "rep_again", "t": first.t + 1, "lat": first.lat + 0.0002, "repeat_of": first.key}
    )
    other = first.model_copy(update={"key": "rep_other", "t": first.t + 1, "lat": first.lat + 0.0009})  # 100 m away
    scenario = scenario.model_copy(update={"reports": sorted([*scenario.reports, again, other], key=lambda r: r.t)})
    cases: dict[str, Case] = {}

    def after(repo: Repo) -> None:
        cases.update({c.case_id: c for c in repo.scan(Case)})

    result = run_local(scenario, log=lambda _: None, after=after, dedup="ai_dedup_possible.json")
    assert result.invariants.unresolved == 0, [c.status.value for c in cases.values()]
    assert result.passed, result.errors
    spot = {(round(c.lat, 6), round(c.lng, 6)): c for c in cases.values()}
    original, repeat, stranger = (spot[(round(r.lat, 6), round(r.lng, 6))] for r in (first, again, other))
    assert repeat.merged_into == original.case_id
    assert stranger.merged_into is None and stranger.outcome is not None  # a wrong merge would hide a person
