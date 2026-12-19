from __future__ import annotations

import pytest

from garmahat_core import clock, stepfn


def test_mini_night_holds_every_invariant(monkeypatch: pytest.MonkeyPatch) -> None:
    import scenario

    for module, name in ((clock, "now"), (stepfn, "start"), (stepfn, "answer")):
        monkeypatch.setattr(module, name, getattr(module, name))  # restored after the test
    lines: list[str] = []
    result = scenario.run(lines.append)
    text = "\n".join(lines)
    assert result.all_hold(), text
    assert "Already claimed by Van" in text
    assert "Drop 10 at Shelter 01 · Kasturba Nagar. Take 20 to Outreach point 01 · Nizamuddin (+" in text
