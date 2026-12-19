from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest
import requests

from garmahat import Api, Night

REGION = "ap-southeast-2"
STAGE = os.environ.get("INTEGRATION_STAGE") or "local"
LIVE_AI = os.environ.get("LIVE_AI") == "1"
CORE = Path(__file__).parents[2] / "services/core"
LOCAL_TIME_SCALE = 12  # a van gets 15 s to answer instead of 180 s


def pytest_configure() -> None:
    if STAGE not in ("local", "dev"):  # these tests write records: never to a stage people are shown
        pytest.exit(f"integration tests run against local or dev, not {STAGE!r}", returncode=2)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if not LIVE_AI:
        for item in items:
            if item.get_closest_marker("live_ai"):
                item.add_marker(pytest.mark.skip(reason="needs LIVE_AI=1 and a stage with AiMode=live"))


@dataclass(frozen=True)
class Stage:
    api: Api
    claim_wait_s: float
    """How long a van has to answer an offer."""


def _local() -> Iterator[Stage]:
    """The real API, workflow and sweep in memory (services/core/scripts/local_api.py)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "scripts/local_api.py", "--port", str(port)],
        cwd=CORE,
        env={**os.environ, "TIME_SCALE": str(LOCAL_TIME_SCALE)},
        stdout=subprocess.DEVNULL,
    )
    roles = {"desk": "coordinator:org_01", "shelter": "org:org_02", "collection": "org:org_01"}
    api = Api(f"http://127.0.0.1:{port}", lambda who: f"dev:{roles.get(who) or f'volunteer:{who}'}")
    try:
        deadline = time.monotonic() + 60
        while True:
            assert server.poll() is None, "the local API stopped while starting"
            try:
                api.ok("GET", "/health")
                break
            except requests.ConnectionError:
                assert time.monotonic() < deadline, "the local API did not start"
                time.sleep(0.2)
        yield Stage(api, 180 / LOCAL_TIME_SCALE)
    finally:
        server.terminate()
        server.wait(10)


def _deployed() -> Iterator[Stage]:
    import boto3

    stacks = boto3.client("cloudformation", region_name=REGION)

    def output(stack: str, key: str) -> str:
        found = stacks.describe_stacks(StackName=f"garmahat-{stack}-{STAGE}")["Stacks"][0]["Outputs"]
        return next(o["OutputValue"] for o in found if o["OutputKey"] == key)

    name = f"/garmahat/{STAGE}/test-user-password"  # written by `make -C services/core seed`
    ssm = boto3.client("ssm", region_name=REGION)
    password = ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    client_id = output("shared", "WebClientId")
    cognito = boto3.client("cognito-idp", region_name=REGION)

    @cache
    def token(who: str) -> str:
        reply = cognito.initiate_auth(
            ClientId=client_id,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": f"{who}@example.com", "PASSWORD": password},
        )
        return str(reply["AuthenticationResult"]["IdToken"])

    yield Stage(Api(output("core", "ApiUrl"), token), 180)


@pytest.fixture(scope="session")
def stage() -> Iterator[Stage]:
    yield from _local() if STAGE == "local" else _deployed()


@pytest.fixture(scope="session")
def api(stage: Stage) -> Api:
    return stage.api


@pytest.fixture
def night(api: Api) -> Iterator[Night]:
    steps = Night(api)
    yield steps
    steps.clean_up()


@pytest.fixture(scope="session")
def ignored_offer(api: Api) -> Iterator[tuple[Night, dict]]:
    """A task whose first van never answers. Started first and checked last, so its wait overlaps the other tests."""
    steps = Night(api)
    steps.donate("sweater", "child", 1)
    need = steps.ask_items("sweater", "child", 1)
    task = steps.task_for(need_id=need["need_id"])
    yield steps, steps.offered(task["task_id"])
    steps.clean_up()
