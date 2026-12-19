"""Data access: one ``Repo`` over the shared tables, and ``Tx`` for atomic writes.

Every state change goes through :class:`Tx`: the record updates **and** the event
that describes them commit in one ``TransactWriteItems``, so the event log can
never disagree with the tables. After the commit the events are published to
the live map (best effort).

Rows may carry derived attributes that are not in the contract model (GSI keys,
workflow tokens, private addresses). :class:`Row` keeps them in ``extra`` so
they never leak into an API response.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError
from garmahat_contracts import rules
from garmahat_contracts.api import ItemCheckResponse, ReplayStatus
from garmahat_contracts.enums import ItemType, Size
from garmahat_contracts.events import EVENT_SCHEMA, Event, EventType
from garmahat_contracts.geo import geohash_neighbors
from garmahat_contracts.models import (
    Case,
    FoodLot,
    Item,
    Need,
    Org,
    Site,
    StockLine,
    Task,
    Volunteer,
)
from pydantic import BaseModel

from . import clock, config

_ser = TypeSerializer()
_de = TypeDeserializer()


# --------------------------------------------------------------------------- errors
class NotFound(Exception):
    def __init__(self, kind: str, key: str) -> None:
        super().__init__(f"{kind} {key} not found")
        self.kind = kind
        self.key = key


class ConditionFailed(Exception):
    """A conditional write lost: someone changed the record first."""


class Contention(Exception):
    """DynamoDB kept reporting transaction conflicts. Safe to retry."""


# --------------------------------------------------------------------------- encoding
def to_plain(value: Any) -> Any:
    """Python / pydantic value -> what DynamoDB stores (floats as Decimal, times as ISO)."""
    if isinstance(value, BaseModel):
        return to_plain(value.model_dump(mode="json"))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, Mapping):
        return {str(k): to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


def from_plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: from_plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_plain(v) for v in value]
    return value


def serialize(item: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _ser.serialize(to_plain(v)) for k, v in item.items() if v is not None}


def deserialize(item: Mapping[str, Any]) -> dict[str, Any]:
    return {k: from_plain(_de.deserialize(v)) for k, v in item.items()}


# --------------------------------------------------------------------------- tables
def stock_line_key(item_type: ItemType | str, size: Size | str) -> str:
    return f"{ItemType(item_type).value}#{Size(size).value}"


@dataclass(frozen=True)
class TableSpec:
    env: str
    pk: str
    sk: str | None = None
    derived: Callable[[Any], dict[str, Any]] = lambda _: {}


TABLES: dict[type[BaseModel], TableSpec] = {
    Org: TableSpec("TABLE_ORGS", "org_id"),
    Site: TableSpec("TABLE_SITES", "site_id"),
    StockLine: TableSpec("TABLE_STOCK", "site_id", "line", lambda m: {"line": stock_line_key(m.item_type, m.size)}),
    Need: TableSpec("TABLE_NEEDS", "need_id"),
    ItemCheckResponse: TableSpec("TABLE_ITEM_CHECKS", "check_id"),
    Item: TableSpec("TABLE_ITEMS", "item_code"),
    FoodLot: TableSpec("TABLE_FOOD_LOTS", "offer_id"),
    Case: TableSpec("TABLE_CASES", "case_id", derived=lambda m: {"gh7": m.geohash[:7]}),
    Task: TableSpec("TABLE_TASKS", "task_id"),
    Volunteer: TableSpec("TABLE_VOLUNTEERS", "volunteer_id"),
    ReplayStatus: TableSpec("TABLE_REPLAYS", "replay_id"),
    Event: TableSpec(
        "TABLE_EVENTS",
        "entity_id",
        "sk",
        lambda m: {"sk": f"{clock.iso(m.ts)}#{m.event_id}", "night_of": rules.night_of(m.ts).isoformat()},
    ),
}


def table_name(model: type[BaseModel]) -> str:
    name = config.env(TABLES[model].env)
    if not name:
        raise RuntimeError(f"{TABLES[model].env} is not set")
    return name


@dataclass(frozen=True)
class Row[M: BaseModel]:
    """A stored record plus the attributes that are not part of its contract model."""

    value: M
    extra: dict[str, Any]


def parse_row[M: BaseModel](model: type[M], raw: Mapping[str, Any]) -> Row[M]:
    fields = model.model_fields
    data: dict[str, Any] = {name: None for name, f in fields.items() if f.is_required()}
    data.update({k: v for k, v in raw.items() if k in fields})
    return Row(model.model_validate(data), {k: v for k, v in raw.items() if k not in fields})


Key = str | tuple[str, str]
Cond = tuple[str, str, Any]
"""``(attribute, operator, value)``; operators ``= <> >= <= < > in exists missing``."""


class _Expr:
    """Builds expression names and values, with dotted paths (``kit.blankets``)."""

    def __init__(self) -> None:
        self.names: dict[str, str] = {}
        self.values: dict[str, Any] = {}

    def path(self, attr: str) -> str:
        parts = []
        for part in attr.split("."):
            alias = f"#{part}"
            self.names[alias] = part
            parts.append(alias)
        return ".".join(parts)

    def value(self, value: Any) -> str:
        alias = f":v{len(self.values)}"
        self.values[alias] = _ser.serialize(to_plain(value))
        return alias

    def condition(self, conds: Sequence[Cond]) -> str:
        out = []
        for attr, op, value in conds:
            path = self.path(attr)
            if op == "exists":
                out.append(f"attribute_exists({path})")
            elif op == "missing":
                out.append(f"attribute_not_exists({path})")
            elif op == "in":
                out.append(f"{path} IN ({', '.join(self.value(v) for v in value)})")
            else:
                out.append(f"{path} {op} {self.value(value)}")
        return " AND ".join(out)

    def attach(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.names:
            request["ExpressionAttributeNames"] = self.names
        if self.values:
            request["ExpressionAttributeValues"] = self.values
        return request


def make_event(type_: EventType, entity_id: str, payload: BaseModel, ts: datetime | None = None) -> Event:
    return Event(
        event_id=clock.new_event_id(),
        entity_id=entity_id,
        entity_type=EVENT_SCHEMA[type_][0],
        ts=ts or clock.now(),
        type=type_,
        payload=payload.model_dump(mode="json"),
    )


Publisher = Callable[[Event], None]


class Repo:
    def __init__(self, client: Any = None, publisher: Publisher | None = None) -> None:
        self._client = client
        self._publisher = publisher

    @property
    def client(self) -> Any:
        return self._client or config.client("dynamodb", read_timeout=5)

    # ------------------------------------------------------------------ reads
    def _key(self, model: type[BaseModel], key: Key) -> dict[str, Any]:
        spec = TABLES[model]
        if spec.sk is None:
            return serialize({spec.pk: key})
        assert isinstance(key, tuple), f"{model.__name__} needs a (partition, sort) key"
        pk, sk = key
        return serialize({spec.pk: pk, spec.sk: sk})

    def find_row[M: BaseModel](self, model: type[M], key: Key) -> Row[M] | None:
        got = self.client.get_item(TableName=table_name(model), Key=self._key(model, key), ConsistentRead=True)
        return parse_row(model, deserialize(got["Item"])) if "Item" in got else None

    def get_row[M: BaseModel](self, model: type[M], key: Key) -> Row[M]:
        row = self.find_row(model, key)
        if row is None:
            raise NotFound(model.__name__, str(key))
        return row

    def find[M: BaseModel](self, model: type[M], key: Key) -> M | None:
        row = self.find_row(model, key)
        return row.value if row else None

    def get[M: BaseModel](self, model: type[M], key: Key) -> M:
        return self.get_row(model, key).value

    def _pages(self, operation: str, request: dict[str, Any]) -> Iterator[dict[str, Any]]:
        while True:
            page = getattr(self.client, operation)(**request)
            yield from (deserialize(i) for i in page["Items"])
            if "LastEvaluatedKey" not in page:
                return
            request["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def scan_rows[M: BaseModel](self, model: type[M]) -> list[Row[M]]:
        """Whole table, in key order. Only for the small tables (sites, orgs, volunteers, stock)."""
        rows = [
            parse_row(model, raw)
            for raw in self._pages("scan", {"TableName": table_name(model), "ConsistentRead": True})
        ]
        spec = TABLES[model]
        return sorted(
            rows,
            key=lambda r: (
                str(getattr(r.value, spec.pk)),
                str(r.extra.get(spec.sk, "")) if spec.sk else "",
            ),
        )

    def scan[M: BaseModel](self, model: type[M]) -> list[M]:
        return [r.value for r in self.scan_rows(model)]

    def query_rows[M: BaseModel](
        self,
        model: type[M],
        *,
        index: str | None = None,
        eq: tuple[str, Any],
        sort: tuple[str, str, Any] | None = None,
    ) -> list[Row[M]]:
        """``sort`` is ``(attribute, operator, value)`` with operator ``begins_with >= <= < >``."""
        expr = _Expr()
        cond = f"{expr.path(eq[0])} = {expr.value(eq[1])}"
        if sort:
            attr, op, value = sort
            if op == "begins_with":
                cond += f" AND begins_with({expr.path(attr)}, {expr.value(value)})"
            else:
                cond += f" AND {expr.path(attr)} {op} {expr.value(value)}"
        request = expr.attach({"TableName": table_name(model), "KeyConditionExpression": cond})
        if index:
            request["IndexName"] = index
        else:
            request["ConsistentRead"] = True
        return [parse_row(model, raw) for raw in self._pages("query", request)]

    def query[M: BaseModel](
        self,
        model: type[M],
        *,
        index: str | None = None,
        eq: tuple[str, Any],
        sort: tuple[str, str, Any] | None = None,
    ) -> list[M]:
        return [r.value for r in self.query_rows(model, index=index, eq=eq, sort=sort)]

    def query_geohash(self, prefix: str, kind: str) -> list[Site]:
        """Sites of ``kind`` in the geohash cell ``prefix`` and its 8 neighbours."""
        found: dict[str, Site] = {}
        for cell in geohash_neighbors(prefix):
            for site in self.query(
                Site, index="by_kind_geohash", eq=("kind", kind), sort=("geohash", "begins_with", cell)
            ):
                found[site.site_id] = site
        return [found[k] for k in sorted(found)]

    # ------------------------------------------------------------------ writes
    def put(self, value: BaseModel, condition: str | None = None, **extra: Any) -> None:
        """Plain put. ``condition="new"`` refuses to overwrite an existing record."""
        tx = self.tx()
        tx.put(value, new=condition == "new", extra=extra)
        tx.commit()

    def append_event(self, evt: Event) -> None:
        tx = self.tx()
        tx.add_event(evt)
        tx.commit()

    def tx(self) -> Tx:
        return Tx(self)

    def publish(self, evt: Event) -> None:
        if self._publisher is not None:
            self._publisher(evt)


@dataclass
class _Op:
    request: dict[str, Any]
    on_fail: Exception | None


@dataclass
class Tx:
    """An atomic unit of work. Nothing is written until :meth:`commit`."""

    repo: Repo
    _ops: list[_Op] = field(default_factory=list)
    _events: list[Event] = field(default_factory=list)
    _after: list[Callable[[], object]] = field(default_factory=list)

    def put(
        self,
        value: BaseModel,
        *,
        new: bool = False,
        extra: Mapping[str, Any] | None = None,
        on_fail: Exception | None = None,
    ) -> None:
        model = type(value)
        spec = TABLES[model]
        item = {**value.model_dump(mode="json"), **spec.derived(value), **(extra or {})}
        request: dict[str, Any] = {"TableName": table_name(model), "Item": serialize(item)}
        if new:
            expr = _Expr()
            request["ConditionExpression"] = expr.condition([(spec.pk, "missing", None)])
            expr.attach(request)
        self._ops.append(_Op({"Put": request}, on_fail))

    def update(
        self,
        model: type[BaseModel],
        key: Key,
        *,
        set_: Mapping[str, Any] | None = None,
        add: Mapping[str, int] | None = None,
        where: Sequence[Cond] = (),
        upsert: bool = False,
        on_fail: Exception | None = None,
    ) -> None:
        """``set_`` values of None remove the attribute (GSI keys can't be NULL)."""
        expr = _Expr()
        sets, removes, adds = [], [], []
        for attr, value in (set_ or {}).items():
            if value is None:
                removes.append(expr.path(attr))
            else:
                sets.append(f"{expr.path(attr)} = {expr.value(value)}")
        for attr, n in (add or {}).items():
            path = expr.path(attr)
            if "." in attr:  # ADD only works on top-level attributes
                sets.append(f"{path} = {path} + {expr.value(n)}")
            else:
                adds.append(f"{path} {expr.value(n)}")
        clauses = [
            f"{verb} {', '.join(parts)}" for verb, parts in (("SET", sets), ("REMOVE", removes), ("ADD", adds)) if parts
        ]
        conds = list(where)
        if not upsert:
            conds.insert(0, (TABLES[model].pk, "exists", None))
        request: dict[str, Any] = {
            "TableName": table_name(model),
            "Key": self.repo._key(model, key),
            "UpdateExpression": " ".join(clauses),
        }
        if conds:
            request["ConditionExpression"] = expr.condition(conds)
        self._ops.append(_Op({"Update": expr.attach(request)}, on_fail))

    def event(self, type_: EventType, entity_id: str, payload: BaseModel) -> Event:
        evt = make_event(type_, entity_id, payload)
        self.add_event(evt)
        return evt

    def add_event(self, evt: Event) -> None:
        self.put(evt)
        self._events.append(evt)

    def after_commit(self, fn: Callable[[], object]) -> None:
        self._after.append(fn)

    def commit(self) -> None:
        """Write everything or nothing. Raises the failed op's ``on_fail``, else ConditionFailed."""
        requests = [op.request for op in self._ops]
        for attempt in range(8):
            try:
                self.repo.client.transact_write_items(TransactItems=requests)
                break
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "TransactionCanceledException":
                    raise
                reasons = [r.get("Code") for r in exc.response.get("CancellationReasons", [])]
                for op, code in zip(self._ops, reasons, strict=False):
                    if code == "ConditionalCheckFailed":
                        raise (op.on_fail or ConditionFailed("the record changed")) from exc
                if not any(c in ("TransactionConflict", "ThrottlingError") for c in reasons):
                    raise
                time.sleep(random.uniform(0, 0.02 * 2**attempt))
        else:
            raise Contention("too many concurrent writes to the same records")
        for evt in self._events:
            self.repo.publish(evt)
        for fn in self._after:
            fn()


def retrying[T](fn: Callable[[], T], attempts: int = 8) -> T:
    """Re-run a read-modify-write that lost an optimistic lock (``ConditionFailed``)."""
    for attempt in range(attempts):
        try:
            return fn()
        except (ConditionFailed, Contention):
            if attempt == attempts - 1:
                raise Contention("the record kept changing") from None
            time.sleep(random.uniform(0, 0.02 * 2**attempt))
    raise AssertionError("unreachable")
