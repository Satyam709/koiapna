"""Routing glue shared by every endpoint: auth, idempotency, (de)serialisation, errors."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aws_lambda_powertools.event_handler import APIGatewayRestResolver, CORSConfig, Response
from aws_lambda_powertools.event_handler.exceptions import NotFoundError
from garmahat_contracts.enums import Role
from garmahat_contracts.errors import ErrorCode
from pydantic import BaseModel, TypeAdapter

from .. import deps
from ..db import to_plain
from . import errors, idempotency, multipart
from .auth import Caller, caller_from, require
from .errors import ApiError

app = APIGatewayRestResolver(
    cors=CORSConfig(
        allow_origin="*",
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["Idempotent-Replayed"],
        max_age=600,
    )
)


@dataclass(frozen=True)
class Redirect:
    url: str


@dataclass(frozen=True)
class Text:
    """A non-JSON body, e.g. the FSSAI record as text/csv."""

    body: str
    content_type: str
    filename: str | None = None


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    roles: tuple[Role, ...]


ROUTES: list[Route] = []
"""Every registered endpoint, compared with contracts/openapi.yaml in the tests."""


# --------------------------------------------------------------------------- request helpers
def caller() -> Caller:
    return caller_from(app.current_event.raw_event)


def raw_body() -> bytes:
    event = app.current_event.raw_event
    body = event.get("body") or ""
    return base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()


def header(name: str) -> str:
    headers = app.current_event.raw_event.get("headers") or {}
    return next((v for k, v in headers.items() if k.lower() == name.lower()), "") or ""


def query(name: str) -> str | None:
    params = app.current_event.raw_event.get("queryStringParameters") or {}
    value = params.get(name)
    return str(value) if value not in (None, "") else None


def query_as[T](name: str, type_: Any, default: T) -> T:
    """A typed query parameter; a bad value gives 422 naming the parameter."""
    value = query(name)
    if value is None:
        return default
    try:
        return TypeAdapter(type_).validate_python(value)  # type: ignore[no-any-return]
    except ValueError as exc:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR, "Some fields are missing or invalid.", fields={name: "Invalid value"}
        ) from exc


def json_body[M: BaseModel](model: type[M]) -> M:
    return model.model_validate_json(raw_body() or b"{}")


def form() -> dict[str, multipart.Part]:
    return multipart.parse(header("Content-Type"), raw_body())


# --------------------------------------------------------------------------- response helpers
def render(result: Any, status: int) -> tuple[int, str]:
    if isinstance(result, BaseModel):
        return status, result.model_dump_json()
    if isinstance(result, list):
        return status, json.dumps([to_json(r) for r in result], ensure_ascii=False)
    raise TypeError(f"can't render {type(result).__name__}")


def to_json(value: Any) -> Any:
    return value.model_dump(mode="json") if isinstance(value, BaseModel) else to_plain(value)


def _json_response(status: int, body: str, replayed: bool = False) -> Response[str]:
    headers: dict[str, str | list[str]] = {"Idempotent-Replayed": "true"} if replayed else {}
    return Response(status_code=status, content_type="application/json", body=body, headers=headers)


def _guard(fn: Callable[[], tuple[int, str]]) -> tuple[int, str]:
    try:
        return fn()
    except Exception as exc:
        status, body = errors.to_response(exc)
        return status, json.dumps(body, ensure_ascii=False)


def route(
    method: str, path: str, *, roles: tuple[str, ...] = (), status: int = 200
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register an endpoint. Every POST honours ``Idempotency-Key``."""
    allowed = tuple(Role(r) for r in roles)
    ROUTES.append(Route(method, path, allowed))

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        def endpoint(**params: str) -> Response[str]:
            def authorised() -> tuple[int, str]:
                require(caller(), allowed)
                return 0, ""

            denied = _guard(authorised)
            if denied[0]:
                return _json_response(*denied)
            redirect: list[Redirect] = []
            text: list[Text] = []

            def call() -> tuple[int, str]:
                result = fn(**params)
                if isinstance(result, Redirect):
                    redirect.append(result)
                    return 302, ""
                if isinstance(result, Text):
                    text.append(result)
                    return status, ""
                return render(result, status)

            key = header("Idempotency-Key")
            if method != "POST" or not key:
                code, body = _guard(call)
                if redirect:
                    return Response(status_code=302, headers={"Location": redirect[0].url}, body="")
                if text:
                    extra: dict[str, str | list[str]] = {}
                    if text[0].filename:
                        extra["Content-Disposition"] = f'attachment; filename="{text[0].filename}"'
                    return Response(
                        status_code=code, content_type=text[0].content_type, body=text[0].body, headers=extra
                    )
                return _json_response(code, body)

            replayed = False

            def once() -> tuple[int, str]:
                nonlocal replayed
                if not 8 <= len(key) <= 128:
                    raise ApiError(
                        ErrorCode.VALIDATION_ERROR,
                        "Idempotency-Key must be 8 to 128 characters.",
                        fields={"Idempotency-Key": "8 to 128 characters"},
                    )
                body_hash = idempotency.fingerprint(header("Content-Type"), raw_body(), caller().subject)
                record_id = f"POST {app.current_event.path}#{key}"
                code, body, replayed = idempotency.run(deps.get().repo, record_id, body_hash, lambda: _guard(call))
                return code, body

            code, body = _guard(once)
            return _json_response(code, body, replayed)

        endpoint.__name__ = fn.__name__
        app.route(path.replace("{", "<").replace("}", ">"), method=method)(endpoint)
        return fn

    return decorate


@app.not_found
def _no_route(_: NotFoundError) -> Response[str]:
    return _json_response(
        *_guard(lambda: (_ for _ in ()).throw(ApiError(ErrorCode.NOT_FOUND, "There is nothing at this address.")))
    )
