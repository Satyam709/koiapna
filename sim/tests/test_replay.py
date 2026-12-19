from __future__ import annotations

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
