"""Idempotency-Key: a retried or double-tapped POST creates exactly one record.

The first request with a key takes a lease (conditional put), runs, and stores
its response. A retry with the same body gets the stored response back; a
different body gets 422. If the first request is still running, the retry waits
briefly for its answer. A crash or a 5xx frees the key so the retry can run.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from typing import Any

from botocore.exceptions import ClientError
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.rules import IDEMPOTENCY_TTL_HOURS

from .. import config
from ..db import Repo, deserialize, serialize
from .errors import ApiError
from .multipart import parse

LEASE_SECONDS = 35  # longer than the API Lambda can run
WAIT_SECONDS = 8.0
_NOT_STORED = {401, 403, 429}

Result = tuple[int, str]
"""``(status, JSON body)``"""


def fingerprint(content_type: str, body: bytes, subject: str | None) -> str:
    """Hash of who sent what. Multipart is hashed by part: browsers pick a new boundary on every retry."""
    digest = hashlib.sha256(f"{subject or 'public'}\n".encode())
    if content_type.lower().startswith("multipart/form-data"):
        for name, part in sorted(parse(content_type, body).items()):
            digest.update(f"{name}:{len(part.data)}:".encode() + part.data)
    else:
        with contextlib.suppress(ValueError):  # not JSON: hash it as sent
            body = json.dumps(json.loads(body), sort_keys=True).encode()
        digest.update(body)
    return digest.hexdigest()


def _table() -> str:
    return config.env("TABLE_IDEMPOTENCY")


def _take_lease(repo: Repo, record_id: str, body_hash: str) -> Mapping[str, Any] | None:
    """None when we own the key now; otherwise the existing record."""
    now = int(time.time())
    try:
        repo.client.put_item(
            TableName=_table(),
            Item=serialize(
                {
                    "id": record_id,
                    "body_hash": body_hash,
                    "lease_until": now + LEASE_SECONDS,
                    "ttl": now + IDEMPOTENCY_TTL_HOURS * 3600,
                }
            ),
            # Free, expired (TTL deletion lags), or left behind by a crashed request with the same body.
            ConditionExpression=(
                "attribute_not_exists(id) OR #ttl < :now"
                " OR (attribute_not_exists(#response) AND lease_until < :now AND body_hash = :hash)"
            ),
            ExpressionAttributeNames={"#ttl": "ttl", "#response": "response"},
            ExpressionAttributeValues=serialize({":now": now, ":hash": body_hash}),
        )
        return None
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    got = repo.client.get_item(TableName=_table(), Key=serialize({"id": record_id}), ConsistentRead=True)
    return deserialize(got.get("Item", {}))


def run(repo: Repo, record_id: str, body_hash: str, handler: Callable[[], Result]) -> tuple[int, str, bool]:
    """``(status, body, replayed)``."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        existing = _take_lease(repo, record_id, body_hash)
        if existing is None:
            break
        if existing and existing["body_hash"] != body_hash:
            raise ApiError(
                ErrorCode.IDEMPOTENCY_KEY_REUSED, "This Idempotency-Key was already used for a different request."
            )
        if "response" in existing:
            return existing["status"], existing["response"], True
        if time.monotonic() > deadline:
            raise ApiError(ErrorCode.RATE_LIMITED, "Your first request is still being processed. Try again shortly.")
        time.sleep(0.2)

    status, body = 500, ""
    try:
        status, body = handler()
        return status, body, False
    finally:
        key = serialize({"id": record_id})
        if status >= 500 or status in _NOT_STORED:
            repo.client.delete_item(TableName=_table(), Key=key)
        else:
            repo.client.update_item(
                TableName=_table(),
                Key=key,
                UpdateExpression="SET #status = :status, #response = :response",
                ExpressionAttributeNames={"#status": "status", "#response": "response"},
                ExpressionAttributeValues=serialize({":status": status, ":response": body}),
            )
