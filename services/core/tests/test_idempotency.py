from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from garmahat_contracts.errors import ErrorCode

from garmahat_core import config
from garmahat_core.api import errors, idempotency
from garmahat_core.api.errors import ApiError
from garmahat_core.api.multipart import parse
from garmahat_core.db import Repo


def _multipart(boundary: str, data: bytes) -> tuple[str, bytes]:
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="a.jpg"\r\n\r\n'.encode()
    return f"multipart/form-data; boundary={boundary}", head + data + f"\r\n--{boundary}--\r\n".encode()


def test_replay_returns_the_stored_response_without_running_again(repo: Repo) -> None:
    calls: list[int] = []

    def handler() -> tuple[int, str]:
        calls.append(1)
        return 201, '{"n": 1}'

    assert idempotency.run(repo, "POST /x#k1234567", "h", handler) == (201, '{"n": 1}', False)
    assert idempotency.run(repo, "POST /x#k1234567", "h", handler) == (201, '{"n": 1}', True)
    assert len(calls) == 1


def test_same_key_different_body_is_refused(repo: Repo) -> None:
    idempotency.run(repo, "POST /x#k", "h1", lambda: (201, "{}"))
    with pytest.raises(ApiError) as exc:
        idempotency.run(repo, "POST /x#k", "h2", lambda: (201, "{}"))
    assert exc.value.code is ErrorCode.IDEMPOTENCY_KEY_REUSED


def test_double_tap_runs_once(repo: Repo) -> None:
    calls: list[int] = []
    barrier = threading.Barrier(5)

    def handler() -> tuple[int, str]:
        calls.append(1)
        time.sleep(0.1)
        return 201, "{}"

    def tap(_: int) -> tuple[int, str, bool]:
        barrier.wait()
        return idempotency.run(repo, "POST /x#tap", "h", handler)

    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(tap, range(5)))
    assert len(calls) == 1
    assert sorted(r[2] for r in results) == [False, True, True, True, True]


@pytest.mark.parametrize("status", [500, 429])
def test_a_failed_request_can_be_retried(repo: Repo, status: int) -> None:
    assert idempotency.run(repo, "POST /x#f", "h", lambda: (status, "{}"))[0] == status
    assert idempotency.run(repo, "POST /x#f", "h", lambda: (201, "{}")) == (201, "{}", False)


def test_a_crashed_request_frees_its_key_after_the_lease(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    assert idempotency._take_lease(repo, "POST /x#c", "h") is None
    real = time.time
    monkeypatch.setattr(idempotency.time, "time", lambda: real() + idempotency.LEASE_SECONDS + 1)
    assert idempotency.run(repo, "POST /x#c", "h", lambda: (201, "{}")) == (201, "{}", False)


def test_keys_expire_after_24_hours_even_before_dynamodb_deletes_them(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    idempotency.run(repo, "POST /x#old", "h1", lambda: (201, "{}"))
    real = time.time
    monkeypatch.setattr(idempotency.time, "time", lambda: real() + 24 * 3600 + 1)
    assert idempotency.run(repo, "POST /x#old", "h2", lambda: (200, "{}")) == (200, "{}", False)


def test_multipart_retry_with_a_new_boundary_is_the_same_request() -> None:
    first = idempotency.fingerprint(*_multipart("aaa", b"photo"), "sub")
    assert first == idempotency.fingerprint(*_multipart("bbb", b"photo"), "sub")
    assert first != idempotency.fingerprint(*_multipart("aaa", b"other"), "sub")
    assert first != idempotency.fingerprint(*_multipart("aaa", b"photo"), "someone-else")


def test_multipart_keeps_binary_bytes_exact() -> None:
    data = bytes(range(256)) + b"\r\n--not-the-boundary\r\n\r\n\n\r"
    assert parse(*_multipart("zz", data))["image"].data == data


def test_unexpected_errors_never_leak_details() -> None:
    status, body = errors.to_response(RuntimeError("secret table name"))
    assert status == 500
    assert "secret" not in str(body)
    assert config.stage() == "test"
