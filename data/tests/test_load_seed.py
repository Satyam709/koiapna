"""load_seed.py against in-memory tables with the real keys from infra/shared.yaml."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import boto3
import pytest
import yaml
from moto import mock_aws

import build_seed
import load_seed

SHARED = Path(__file__).resolve().parents[2] / "infra" / "shared.yaml"
SAMPLE = Path(__file__).parent / "sample_snapshot.csv"


class _Cfn(yaml.SafeLoader):
    """Reads CloudFormation tags (!Sub, !Ref...) as their plain value."""


def _plain(loader: yaml.SafeLoader, _suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


_Cfn.add_multi_constructor("!", _plain)


def _create_tables() -> None:
    ddb = boto3.client("dynamodb")
    for resource in yaml.load(SHARED.read_text("utf-8"), _Cfn)["Resources"].values():
        if resource["Type"] == "AWS::DynamoDB::Table":
            p = resource["Properties"]
            keys = {k: p[k] for k in ("AttributeDefinitions", "KeySchema", "GlobalSecondaryIndexes") if k in p}
            name = p["TableName"].replace("${Stage}", "dev")
            ddb.create_table(TableName=name, BillingMode="PAY_PER_REQUEST", **keys)


def test_every_seed_record_loads_into_the_shared_tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seed = build_seed.build(SAMPLE, date(2026, 12, 19), tmp_path)
    monkeypatch.setattr(load_seed, "SEED", tmp_path)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-2")
    for name, env in load_seed.TABLES.items():
        monkeypatch.setenv(env, f"garmahat-dev-{name}")
    with mock_aws():
        _create_tables()
        load_seed.main()
        ddb = boto3.resource("dynamodb")
        stored = {name: ddb.Table(f"garmahat-dev-{name}").scan()["Items"] for name in load_seed.TABLES}
    assert {name: len(rows) for name, rows in stored.items()} == {name: len(rows) for name, rows in seed.items()}
    assert all(row["line"] == f"{row['item_type']}#{row['size']}" for row in stored["stock"])
