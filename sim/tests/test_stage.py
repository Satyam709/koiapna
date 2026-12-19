from __future__ import annotations

import boto3
from moto import mock_aws

from garmahat_sim.stage import reset_tables


def test_reset_empties_every_table_but_keeps_the_replay_row(monkeypatch: object) -> None:
    with mock_aws():
        ddb = boto3.client("dynamodb", region_name="ap-southeast-2")
        for name, keys in {"t-tasks": ["task_id"], "t-events": ["entity_id", "sk"], "t-replays": ["replay_id"]}.items():
            ddb.create_table(
                TableName=name,
                BillingMode="PAY_PER_REQUEST",
                KeySchema=[{"AttributeName": k, "KeyType": "HASH" if i == 0 else "RANGE"} for i, k in enumerate(keys)],
                AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in keys],
            )
        for i in range(30):
            ddb.put_item(TableName="t-tasks", Item={"task_id": {"S": f"tsk_{i}"}})
            ddb.put_item(TableName="t-events", Item={"entity_id": {"S": "tsk_1"}, "sk": {"S": f"{i:03d}"}})
        ddb.put_item(TableName="t-replays", Item={"replay_id": {"S": "rpl_1"}})

        deleted = reset_tables(
            ddb, {"TABLE_TASKS": "t-tasks", "TABLE_EVENTS": "t-events", "TABLE_REPLAYS": "t-replays"}
        )

        assert deleted == 60
        assert ddb.scan(TableName="t-tasks")["Count"] == 0
        assert ddb.scan(TableName="t-events")["Count"] == 0
        assert ddb.scan(TableName="t-replays")["Count"] == 1
