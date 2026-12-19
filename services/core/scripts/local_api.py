"""The real API on http://localhost:8787, in memory, seeded with the fixtures. No AWS account needed.

``make -C services/core local``. Sign in with a made-up token:

    Authorization: Bearer dev:volunteer:vol_02     (or dev:org:org_02, dev:coordinator:org_01, dev:admin)

AI answers come from the fixtures; the task workflow and the sweep run for real
(``TIME_SCALE=20`` shortens the 180 s claim wait to 9 s). Listens on localhost only.
"""

from __future__ import annotations

import argparse
import base64
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import local_aws
from garmahat_contracts import fixtures
from local_workflow import LocalWorkflow

from garmahat_core import clock, deps, dispatch, notify, sweep
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.api.app import handler
from garmahat_core.db import Repo

CONTEXT = SimpleNamespace(
    function_name="core", memory_limit_in_mb=512, invoked_function_arn="arn:local", aws_request_id="local"
)


def claims(header: str) -> dict[str, str] | None:
    """``Bearer dev:<role>[:<id>]`` -> the claims Cognito would send."""
    parts = header.removeprefix("Bearer ").split(":")
    if len(parts) < 2 or parts[0] != "dev":
        return None
    out = {"sub": ":".join(parts), "cognito:groups": parts[1]}
    if len(parts) > 2:
        out["custom:volunteer_id" if parts[2].startswith("vol_") else "custom:org_id"] = parts[2]
    return out


class Handler(BaseHTTPRequestHandler):
    def _serve(self) -> None:
        url = urlsplit(self.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        who = claims(self.headers.get("Authorization", ""))
        event: dict[str, Any] = {
            "resource": url.path,
            "path": url.path,
            "httpMethod": self.command,
            "headers": dict(self.headers),
            "queryStringParameters": query or None,
            "multiValueQueryStringParameters": {k: [v] for k, v in query.items()} or None,
            "requestContext": {"requestId": "local", "authorizer": {"claims": who} if who else None},
            "body": base64.b64encode(body).decode() if body else None,
            "isBase64Encoded": bool(body),
        }
        reply = handler(event, CONTEXT)
        payload = (reply.get("body") or "").encode()
        self.send_response(reply["statusCode"])
        for name, values in (reply.get("multiValueHeaders") or {}).items():
            for value in values:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = do_PATCH = do_OPTIONS = _serve


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # the default of 5 drops connections when many volunteers claim at once


def seed_tonight(repo: Repo) -> None:
    """The fixture needs, moved to tonight so nothing is already past its deadline."""
    from datetime import timedelta

    local_aws.seed(repo)
    now = clock.now()
    for need in fixtures.validate("needs.json"):
        if need.case_id is None:
            fresh = {"deadline": now + timedelta(hours=4), "created_at": now, "updated_at": now}
            repo.put(need.model_copy(update=fresh))


def background(repo: Repo, flow: LocalWorkflow) -> None:
    last_sweep = 0.0
    while True:
        time.sleep(1)
        try:
            flow.tick()
            if time.monotonic() - last_sweep > 30:
                last_sweep = time.monotonic()
                sweep.run(repo)
        except Exception:
            notify.logger.exception("background step failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8787)
    port = parser.parse_args().port
    local_aws.install_environment()
    os.environ["STAGE"] = "local"
    notify.logger.setLevel("ERROR")
    with local_aws.fake_aws():
        repo = Repo()
        deps.override(deps.Deps(repo=repo, ai=FakeAiClient()))
        flow = LocalWorkflow(repo).install()
        seed_tonight(repo)
        dispatch.dispatch_open_needs(repo)
        threading.Thread(target=background, args=(repo, flow), daemon=True).start()
        print(f"Garmahat API on http://localhost:{port} (in memory; Ctrl-C to stop)", flush=True)
        Server(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
