from __future__ import annotations

import io
from email.message import Message
from typing import Any
from urllib import error, request

import pytest

from garmahat_sim.transport import Http


class _Ok(io.BytesIO):
    status = 201


def _serve(monkeypatch: pytest.MonkeyPatch, *statuses: int) -> list[request.Request]:
    """urlopen answers with these statuses in turn; returns the requests it saw."""
    seen: list[request.Request] = []
    left = list(statuses)

    def urlopen(req: request.Request, timeout: float) -> Any:
        seen.append(req)
        status = left.pop(0)
        if status >= 400:
            raise error.HTTPError(req.full_url, status, "x", Message(), io.BytesIO(b'{"message": "busy"}'))
        return _Ok(b'{"ok": true}')

    monkeypatch.setattr(request, "urlopen", urlopen)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return seen


def test_a_throttled_post_is_retried_with_the_same_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The account runs 10 Lambdas at once; over that, API Gateway answers 500 without running anything.
    The same Idempotency-Key makes the retry safe even if the first try did run."""
    seen = _serve(monkeypatch, 500, 429, 201)
    reply = Http("https://api.example/demo", "client", session=object())("POST", "/reports", {"lat": 1})
    assert reply.status == 201
    keys = {r.get_header("Idempotency-key") for r in seen}
    assert len(seen) == 3 and len(keys) == 1 and None not in keys


def test_a_refusal_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _serve(monkeypatch, 409)
    reply = Http("https://api.example/demo", "client", session=object())("POST", "/tasks/t/claim", {}, key="k")
    assert reply.status == 409 and len(seen) == 1 and seen[0].get_header("Idempotency-key") == "k"


def test_it_gives_up_after_a_few_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _serve(monkeypatch, *[500] * 10)
    assert Http("https://api.example/demo", "client", session=object())("GET", "/tasks").status == 500
    assert 2 <= len(seen) <= 5
