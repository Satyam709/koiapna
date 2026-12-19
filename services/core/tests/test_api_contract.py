"""The running API and the deployed routes match contracts/openapi.yaml."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import COORDINATOR, ROOT, Api

from garmahat_core.api.http import ROUTES

OPENAPI = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text())
CONTRACT = {
    (method.upper(), path): tuple(op["x-roles"]) if op["x-roles"] != ["public"] else ()
    for path, ops in OPENAPI["paths"].items()
    for method, op in ops.items()
    if method in ("get", "post", "patch")
}
REGISTERED = {(r.method, r.path): tuple(x.value for x in r.roles) for r in ROUTES}


def test_every_route_is_in_the_contract_with_the_same_roles() -> None:
    for key, roles in REGISTERED.items():
        assert sorted(CONTRACT[key]) == sorted(roles), key


def test_template_routes_are_fresh() -> None:
    script = Path(__file__).resolve().parent.parent / "scripts/gen_routes.py"
    result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("method,path", sorted(k for k, roles in REGISTERED.items() if roles))
def test_protected_routes_refuse_anonymous_callers(api: Api, method: str, path: str) -> None:
    url = path.replace("{", "").replace("}", "")
    reply = api(method, url, {})
    assert (reply.status, reply.json["error"]["code"]) == (401, "UNAUTHORIZED")


def test_wrong_role_is_forbidden(api: Api) -> None:
    reply = api("GET", "/stock", auth={"sub": "x", "cognito:groups": "citizen"})
    assert (reply.status, reply.json["error"]["code"]) == (403, "FORBIDDEN")


def test_unknown_path_has_the_error_shape(api: Api) -> None:
    reply = api("GET", "/nothing/here")
    assert (reply.status, reply.json["error"]["code"]) == (404, "NOT_FOUND")


def test_me(api: Api) -> None:
    assert api("GET", "/me", auth=COORDINATOR).json["role"] == "coordinator"
