"""An in-memory AWS (moto) with the tables from infra/shared.yaml and the fixture seed.

Used by the tests, scenario.py and local_api.py. Never talks to real AWS.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import boto3
import yaml
from botocore.client import BaseClient
from garmahat_contracts import fixtures
from moto import mock_aws

from garmahat_core import config, notify
from garmahat_core.db import Repo

ROOT = Path(__file__).resolve().parents[3]
BUCKETS = {"RAW_BUCKET": "t-raw", "MEDIA_BUCKET": "t-media", "CACHE_BUCKET": "t-cache"}

# moto isn't atomic across threads; DynamoDB is, per request. One lock per API call restores that
# while still letting threads interleave between calls, which is where real races live.
_api_lock = threading.RLock()
_real_call = BaseClient._make_api_call


def atomic_call(self: Any, *args: Any, **kwargs: Any) -> Any:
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
            keep = ("AttributeDefinitions", "KeySchema", "GlobalSecondaryIndexes", "BillingMode")
            out[name] = {k: props[k] for k in keep if k in props}
    return out


TABLES = shared_tables()


def environment() -> dict[str, str]:
    """Fake credentials on purpose: even a bug here could not reach a real account."""
    return {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_REGION": "us-east-1",
        "STAGE": "test",
        "AI_MODE": "fake",
        "WEATHER_TEMP_C": "4",  # no network
        **{f"TABLE_{name.upper().replace('-', '_')}": f"t-{name}" for name in TABLES},
        **BUCKETS,
    }


@contextmanager
def fake_aws() -> Iterator[None]:
    """Expects :func:`environment` to be set already."""
    with mock_aws():
        config.reset_clients()
        notify.reset_allow_list()
        ddb = boto3.client("dynamodb", region_name="us-east-1")
        for name, props in TABLES.items():
            ddb.create_table(TableName=f"t-{name}", **props)
        s3 = boto3.client("s3", region_name="us-east-1")
        for bucket in BUCKETS.values():
            s3.create_bucket(Bucket=bucket)
        try:
            yield
        finally:
            config.reset_clients()


def install_environment() -> None:
    """For scripts (tests use monkeypatch)."""
    os.environ.pop("AWS_PROFILE", None)
    os.environ.update(environment())
    BaseClient._make_api_call = atomic_call


def seed(repo: Repo, *, stock: bool = True) -> None:
    for name in ("orgs.json", "sites.json", "volunteers.json", *(["stock.json"] if stock else [])):
        for record in fixtures.validate(name):
            repo.put(record)
