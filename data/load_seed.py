"""OPS-2: load data/seed/*.json into the DynamoDB tables (`make seed ENV=dev` calls this).

Table names come from env vars set from the garmahat-shared stack outputs (OPS-1):
TABLE_ORGS, TABLE_SITES, TABLE_STOCK, TABLE_VOLUNTEERS, TABLE_NEEDS.

shortcut: writes each model as one item with its fields as attributes, which assumes the
tables are keyed on the model's id field (stock on site_id + item_type#size). If OPS-1 chose a
single-table design, change `_item` here only.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3

SEED = Path(__file__).parent / "seed"
TABLES = {
    "orgs": "TABLE_ORGS",
    "sites": "TABLE_SITES",
    "stock": "TABLE_STOCK",
    "volunteers": "TABLE_VOLUNTEERS",
    "needs": "TABLE_NEEDS",
}


def _item(name: str, row: dict[str, Any]) -> dict[str, Any]:
    if name == "stock":
        row = {**row, "sku": f"{row['item_type']}#{row['size']}"}
    return {k: v for k, v in row.items() if v is not None}  # DynamoDB rejects empty index keys


def main() -> None:
    ddb = boto3.resource("dynamodb")
    for name, env in TABLES.items():
        rows = json.loads((SEED / f"{name}.json").read_text(encoding="utf-8"), parse_float=Decimal)
        table = ddb.Table(os.environ[env])
        with table.batch_writer() as batch:
            for row in rows:
                batch.put_item(Item=_item(name, row))
        print(f"{name}: {len(rows)} -> {table.name}")


if __name__ == "__main__":
    main()
