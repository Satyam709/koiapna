"""Setting up a stage for a replay: empty the tables, then load the fixture orgs, sites and vans.

Vans are loaded for the night (``Scenario.kit``) and put on shift; shelves start empty, so every
blanket in stock is one the replay's donors gave.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from garmahat_contracts import fixtures
from garmahat_contracts.models import Kit, Volunteer

from .scenario import Scenario

KEEP = {"TABLE_REPLAYS"}  # the run's own status row survives the reset


def seed_records(scenario: Scenario, now: datetime) -> list[Any]:
    records: list[Any] = [*fixtures.validate("orgs.json"), *fixtures.validate("sites.json")]
    for vol in fixtures.validate("volunteers.json"):
        assert isinstance(vol, Volunteer)
        kit = Kit(**scenario.kit) if vol.vetted and vol.vehicle.value == "van" else vol.kit
        records.append(vol.model_copy(update={"kit": kit, "on_shift": True,
                                              "location_updated_at": now - timedelta(minutes=1)}))  # fmt: skip
    return records


def reset_tables(ddb: Any, table_names: dict[str, str]) -> int:
    """Delete every item from each table (demo stage only; the caller checks the stage)."""
    deleted = 0
    for env, name in table_names.items():
        if env in KEEP:
            continue
        keys = [k["AttributeName"] for k in ddb.describe_table(TableName=name)["Table"]["KeySchema"]]
        projection = ", ".join(f"#k{i}" for i in range(len(keys)))
        names = {f"#k{i}": k for i, k in enumerate(keys)}
        pages = ddb.get_paginator("scan").paginate(TableName=name, ProjectionExpression=projection,
                                                   ExpressionAttributeNames=names)  # fmt: skip
        for page in pages:
            for item in page.get("Items", []):
                ddb.delete_item(TableName=name, Key={k: item[k] for k in keys})
                deleted += 1
    return deleted
