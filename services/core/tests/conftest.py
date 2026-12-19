"""Moto tables built from infra/shared.yaml, so tests fail if the deployed key design drifts."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from botocore.client import BaseClient
from garmahat_contracts import fixtures
from garmahat_contracts.enums import ItemType, NeedType, Size
from garmahat_contracts.events import Event, EventType
from garmahat_contracts.models import Need, NeedLine, Site
from local_aws import ROOT, atomic_call, environment, fake_aws, seed
from local_workflow import LocalWorkflow

from garmahat_core import clock, deps
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.api.app import handler
from garmahat_core.db import Repo

START = datetime.fromisoformat("2026-12-17T17:30:00+00:00")  # 23:00 IST


@pytest.fixture(autouse=True)
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    for key, value in environment().items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(BaseClient, "_make_api_call", atomic_call)
    with fake_aws():
        yield
        deps.override(None)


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
        params: dict[str, Any] | None = None,
        **query: Any,
    ) -> Reply:
        query = {**query, **(params or {})}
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


@pytest.fixture
def flow(seeded: Repo, now: Clock, ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> LocalWorkflow:
    """Seeded tables plus the real state machine definition, driven by the fake clock."""
    deps.override(deps.Deps(repo=seeded, ai=ai))
    return LocalWorkflow(seeded).install(monkeypatch.setattr)


def need_items(repo: Repo, qty: int = 30, need_id: str = "ned_0a", site: str = "sit_shelter_01", **over: Any) -> Need:
    """An open items need at a fixture site."""
    place = repo.get(Site, site)
    need = fixtures.load("need_items.json", Need).model_copy(
        update={
            "need_id": need_id,
            "site_id": site,
            "lat": place.lat,
            "lng": place.lng,
            "items": [NeedLine(item_type=ItemType.blanket, size=Size.adult, qty=qty)],
            "deadline": START + timedelta(hours=3),
            "updated_at": START - timedelta(minutes=20),
            **over,
        }
    )
    repo.put(need)
    return need


def need_meals(repo: Repo, meals: int = 60, need_id: str = "ned_0m", site: str = "sit_shelter_02", **over: Any) -> Need:
    return need_items(
        repo, need_id=need_id, site=site, **{"type": NeedType.meals, "items": None, "meals": meals, **over}
    )


def events(repo: Repo, entity_id: str) -> list[EventType]:
    return [e.type for e in repo.query(Event, eq=("entity_id", entity_id))]


def media(name: str) -> bytes:
    return (fixtures.FIXTURES_DIR / "media" / name).read_bytes()


__all__ = ["ROOT", "seed"]
