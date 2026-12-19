"""Moto tables built from infra/shared.yaml, so tests fail if the deployed key design drifts."""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
import yaml
from botocore.client import BaseClient
from garmahat_contracts import fixtures
from garmahat_contracts.events import Event, EventType
from garmahat_contracts.models import Org, Site, StockLine, Volunteer
from moto import mock_aws

from garmahat_core import clock, config, deps, notify
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.api.app import handler
from garmahat_core.db import Repo

ROOT = Path(__file__).resolve().parents[3]
START = datetime.fromisoformat("2026-12-17T17:30:00+00:00")  # 23:00 IST
BUCKETS = {"RAW_BUCKET": "t-raw", "MEDIA_BUCKET": "t-media", "CACHE_BUCKET": "t-cache"}

# moto isn't atomic across threads; DynamoDB is, per request. One lock per API call restores that
# while still letting threads interleave between calls, which is where real races live.
_api_lock = threading.RLock()
_real_call = BaseClient._make_api_call


def _atomic_call(self: Any, *args: Any, **kwargs: Any) -> Any:
    with _api_lock:
        return _real_call(self, *args, **kwargs)


class _Cfn(yaml.SafeLoader):
    pass


_Cfn.add_multi_constructor("!", lambda loader, suffix, node: getattr(node, "value", None))


def shared_tables() -> dict[str, dict[str, Any]]:
    resources = yaml.load((ROOT / "infra/shared.yaml").read_text(), Loader=_Cfn)["Resources"]
    out = {}
    for res in resources.values():
        if res["Type"] == "AWS::DynamoDB::Table":
            props = res["Properties"]
            name = props["TableName"].removeprefix("garmahat-${Stage}-")
            out[name] = {
                k: props[k]
                for k in ("AttributeDefinitions", "KeySchema", "GlobalSecondaryIndexes", "BillingMode")
                if k in props
            }
    return out


TABLES = shared_tables()


@pytest.fixture(autouse=True)
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(key, "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("STAGE", "test")
    monkeypatch.setenv("AI_MODE", "fake")
    for name in TABLES:
        monkeypatch.setenv(f"TABLE_{name.upper().replace('-', '_')}", f"t-{name}")
    for env, bucket in BUCKETS.items():
        monkeypatch.setenv(env, bucket)
    monkeypatch.setattr(BaseClient, "_make_api_call", _atomic_call)
    with mock_aws():
        config.reset_clients()
        notify.reset_allow_list()
        ddb = boto3.client("dynamodb", region_name="us-east-1")
        for name, props in TABLES.items():
            ddb.create_table(TableName=f"t-{name}", **props)
        s3 = boto3.client("s3", region_name="us-east-1")
        for bucket in BUCKETS.values():
            s3.create_bucket(Bucket=bucket)
        yield
        deps.override(None)
        config.reset_clients()


@dataclass
class Clock:
    at: datetime = START

    def __call__(self) -> datetime:
        return self.at

    def advance(self, **delta: float) -> None:
        self.at += timedelta(**delta)


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(clock, "now", fake)
    return fake


@pytest.fixture
def published() -> list[Event]:
    return []


@pytest.fixture
def repo(published: list[Event]) -> Repo:
    return Repo(publisher=published.append)


@pytest.fixture
def ai() -> FakeAiClient:
    return FakeAiClient()


def seed(repo: Repo, *, stock: bool = True) -> None:
    for name in ("orgs.json", "sites.json", "volunteers.json", *(["stock.json"] if stock else [])):
        for record in fixtures.validate(name):
            repo.put(record)


@pytest.fixture
def seeded(repo: Repo) -> Repo:
    seed(repo)
    return repo


def claims(role: str, **ids: str) -> dict[str, str]:
    return {"sub": f"{role}-{ids}", "cognito:groups": role, **{f"custom:{k}": v for k, v in ids.items()}}


COORDINATOR = claims("coordinator", org_id="org_01")
SHELTER = claims("org", org_id="org_02")
COLLECTION = claims("org", org_id="org_01")


def van(n: int) -> dict[str, str]:
    return claims("volunteer", org_id="org_01", volunteer_id=f"vol_{n:02}")


@dataclass
class Reply:
    status: int
    headers: dict[str, Any]
    text: str
    json: Any = field(default=None)


CONTEXT = SimpleNamespace(
    function_name="core", memory_limit_in_mb=512, invoked_function_arn="arn:test", aws_request_id="req"
)


class Api:
    """Calls the real Lambda handler with API Gateway proxy events."""

    def __call__(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        auth: dict[str, str] | None = None,
        key: str | None = None,
        files: dict[str, tuple[bytes, str]] | None = None,
        boundary: str = "xxBOUNDARYxx",
        **query: Any,
    ) -> Reply:
        headers = {"Content-Type": "application/json"}
        raw = json.dumps(body).encode() if body is not None else b""
        if files is not None:
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            raw = b""
            for name, value in (body or {}).items():
                raw += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name, (data, ctype) in files.items():
                disposition = f'Content-Disposition: form-data; name="{name}"; filename="f"'
                raw += f"--{boundary}\r\n{disposition}\r\nContent-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n"
            raw += f"--{boundary}--\r\n".encode()
        if key:
            headers["Idempotency-Key"] = key
        event = {
            "resource": path,
            "path": path,
            "httpMethod": method,
            "headers": headers,
            "multiValueHeaders": {k: [v] for k, v in headers.items()},
            "queryStringParameters": {k: str(v) for k, v in query.items()} or None,
            "multiValueQueryStringParameters": {k: [str(v)] for k, v in query.items()} or None,
            "pathParameters": None,
            "requestContext": {"requestId": "req", "authorizer": {"claims": auth} if auth else None},
            "body": base64.b64encode(raw).decode() if raw else None,
            "isBase64Encoded": bool(raw),
        }
        out = handler(event, CONTEXT)
        headers_out = {k: v[0] if isinstance(v, list) else v for k, v in (out.get("multiValueHeaders") or {}).items()}
        text = out.get("body") or ""
        is_json = "json" in headers_out.get("Content-Type", "")
        return Reply(out["statusCode"], headers_out, text, json.loads(text) if text and is_json else None)


@pytest.fixture
def api(repo: Repo, ai: FakeAiClient) -> Api:
    deps.override(deps.Deps(repo=repo, ai=ai))
    return Api()


def events(repo: Repo, entity_id: str) -> list[EventType]:
    return [e.type for e in repo.query(Event, eq=("entity_id", entity_id))]


def media(name: str) -> bytes:
    return (fixtures.FIXTURES_DIR / "media" / name).read_bytes()


__all__ = ["Org", "Site", "StockLine", "Volunteer"]
