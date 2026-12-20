"""How the replay talks to the API.

``InProcess`` calls core's real API Lambda handler with API Gateway proxy events and Cognito claims
(the same path a browser request takes after API Gateway), so it works in tests, locally, and inside
the replay Lambda on the demo stage without logging in to Cognito or hitting API Gateway's limits.
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Protocol

from garmahat_contracts.fixtures import FIXTURES_DIR

PHOTO = (FIXTURES_DIR / "media" / "blanket.jpg").read_bytes()  # item checks: a donated blanket
STREET_PHOTOS = Path(__file__).resolve().parent / "photos"


def photo_bytes(photo: bool | str) -> bytes:
    """``True``: the donated-blanket photo. A file name: that street photo from ``garmahat_sim/photos``."""
    if isinstance(photo, str):
        if "/" in photo or "\\" in photo or photo.startswith("."):
            raise ValueError(f"bad photo name {photo!r}")
        return (STREET_PHOTOS / photo).read_bytes()
    return PHOTO


CONTEXT = SimpleNamespace(
    function_name="replay", memory_limit_in_mb=1024, invoked_function_arn="arn:replay", aws_request_id="replay"
)

Claims = dict[str, str]
DESK: Claims = {"sub": "replay-desk", "cognito:groups": "coordinator", "custom:org_id": "org_01"}
SHELTER: Claims = {"sub": "replay-shelter", "cognito:groups": "org", "custom:org_id": "org_02"}
COLLECTION: Claims = {"sub": "replay-cp", "cognito:groups": "org", "custom:org_id": "org_01"}


def van(volunteer_id: str) -> Claims:
    return {"sub": f"replay-{volunteer_id}", "cognito:groups": "volunteer", "custom:volunteer_id": volunteer_id}


@dataclass(frozen=True)
class Reply:
    status: int
    data: Any

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def code(self) -> str | None:
        if isinstance(self.data, dict) and isinstance(self.data.get("error"), dict):
            return str(self.data["error"].get("code"))
        return None


class Transport(Protocol):
    def __call__(
        self,
        method: str,
        path: str,
        body: Any = None,
        who: Claims | None = None,
        *,
        photo: bool | str = False,
        key: str | None = None,
        query: dict[str, str] | None = None,
    ) -> Reply: ...


LOGINS = {
    "replay-desk": "desk@example.com",
    "replay-shelter": "shelter@example.com",
    "replay-cp": "collection@example.com",
    **{f"replay-vol_{n:02d}": f"vol_{n:02d}@example.com" for n in range(1, 7)},
}


# The account runs 10 Lambdas at once. Over that, API Gateway answers 500 or 429 without running anything.
BUSY = {0, 429, 500, 502, 503, 504}
RETRY_AFTER_S = (0.5, 1.0, 2.0)


class Http:
    """The deployed API with real Cognito logins (the seeded test users).

    Config, so moving from dev to demo is only a config change:
      REPLAY_API_URL        e.g. https://<id>.execute-api.ap-southeast-2.amazonaws.com/demo
      REPLAY_CLIENT_ID      Cognito app client id of that stage
      STAGE                 dev | demo; the password is read from /garmahat/<stage>/test-user-password
      REPLAY_PASSWORD_PARAM optional override of that SSM name
    """

    def __init__(self, base_url: str | None = None, client_id: str | None = None, session: Any = None) -> None:
        import os

        import boto3

        self.base_url = (base_url or os.environ["REPLAY_API_URL"]).rstrip("/")
        self.client_id = client_id or os.environ["REPLAY_CLIENT_ID"]
        self.session = session or boto3.Session()
        stage = os.environ.get("STAGE", "dev")
        self.password_param = os.environ.get("REPLAY_PASSWORD_PARAM", f"/garmahat/{stage}/test-user-password")
        self._password: str | None = None
        self._tokens: dict[str, str] = {}

    def token(self, who: Claims) -> str:
        user = LOGINS[who["sub"]]
        if user not in self._tokens:
            if self._password is None:
                ssm = self.session.client("ssm")
                self._password = ssm.get_parameter(Name=self.password_param, WithDecryption=True)["Parameter"]["Value"]
            auth = self.session.client("cognito-idp").initiate_auth(
                ClientId=self.client_id,
                AuthFlow="USER_PASSWORD_AUTH",
                AuthParameters={"USERNAME": user, "PASSWORD": self._password},
            )
            self._tokens[user] = auth["AuthenticationResult"]["IdToken"]
        return self._tokens[user]

    def __call__(
        self,
        method: str,
        path: str,
        body: Any = None,
        who: Claims | None = None,
        *,
        photo: bool | str = False,
        key: str | None = None,
        query: dict[str, str] | None = None,
    ) -> Reply:
        from urllib import error, parse, request

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        data = json.dumps(body).encode() if body is not None else None
        if photo:
            headers["Content-Type"] = "multipart/form-data; boundary=replayb"
            parts = [
                f'--replayb\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                for k, v in (body or {}).items()
            ]
            head = '--replayb\r\nContent-Disposition: form-data; name="image"; filename="p.jpg"\r\n'
            head += "Content-Type: image/jpeg\r\n\r\n"
            data = "".join(parts).encode() + head.encode() + photo_bytes(photo) + b"\r\n--replayb--\r\n"
        if key or method == "POST":  # always a key, so a retry can never act twice
            headers["Idempotency-Key"] = key or uuid.uuid4().hex
        if who:
            headers["Authorization"] = self.token(who)
        url = self.base_url + path + (f"?{parse.urlencode(query)}" if query else "")
        for pause in (*RETRY_AFTER_S, None):
            req = request.Request(url, data=data, method=method, headers=headers)
            try:
                with request.urlopen(req, timeout=29) as resp:
                    raw, status = resp.read(), resp.status
            except error.HTTPError as exc:
                raw, status = exc.read(), exc.code
            except (error.URLError, TimeoutError) as exc:
                raw, status = json.dumps({"error": {"code": "NETWORK", "message": str(exc)}}).encode(), 0
            if status not in BUSY or pause is None:
                break
            time.sleep(pause)
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = raw.decode(errors="replace")
        return Reply(status, parsed)


class InProcess:
    def __call__(
        self,
        method: str,
        path: str,
        body: Any = None,
        who: Claims | None = None,
        *,
        photo: bool | str = False,
        key: str | None = None,
        query: dict[str, str] | None = None,
    ) -> Reply:
        from garmahat_core.api.app import handler

        headers = {"Content-Type": "application/json"}
        raw = json.dumps(body).encode() if body is not None else b""
        if photo:
            headers["Content-Type"] = "multipart/form-data; boundary=replayb"
            parts = [
                f'--replayb\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                for k, v in (body or {}).items()
            ]
            head = '--replayb\r\nContent-Disposition: form-data; name="image"; filename="p.jpg"\r\n'
            head += "Content-Type: image/jpeg\r\n\r\n"
            raw = "".join(parts).encode() + head.encode() + photo_bytes(photo) + b"\r\n--replayb--\r\n"
        if key:
            headers["Idempotency-Key"] = key
        event = {
            "resource": path,
            "path": path,
            "httpMethod": method,
            "headers": headers,
            "multiValueHeaders": {k: [v] for k, v in headers.items()},
            "queryStringParameters": query or None,
            "multiValueQueryStringParameters": {k: [v] for k, v in (query or {}).items()} or None,
            "pathParameters": None,
            "requestContext": {"requestId": "replay", "authorizer": {"claims": who} if who else None},
            "body": base64.b64encode(raw).decode() if raw else None,
            "isBase64Encoded": bool(raw),
        }
        out = handler(event, CONTEXT)
        text = out.get("body") or ""
        try:
            data = json.loads(text) if text else None
        except ValueError:
            data = text
        return Reply(int(out["statusCode"]), data)
