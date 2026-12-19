"""The append-only event log and the live-map events.

Core writes **every** state change to the Events table and publishes the same
object to AppSync (``publishMapEvent``). The custody timeline, the console
map, the metrics and the replay all read these events, so the payload of each
type is part of the contract. See ``contracts/events.md`` for the prose.

Payload rule: an event about an entity carries the **full snapshot** of that
entity after the change (``task``, ``need``, ``case``...), plus a few extras.
The console just upserts the snapshot by id; metrics read the fields they need.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Final, Self

from pydantic import BaseModel, Field, model_validator

from .common import (
    CaseId,
    CheckId,
    ContractModel,
    EventId,
    ReplayId,
    SiteId,
    TaskId,
    UtcDateTime,
    VolunteerId,
)
from .enums import Decision, EntityType, ItemType, Outcome, ReplayState, SeenItemType
from .models import (
    Case,
    FoodLot,
    Invariants,
    Item,
    ItemFacts,
    Need,
    Receipt,
    Reroute,
    StockLine,
    Task,
    Volunteer,
)


class EventType(StrEnum):
    # items (chain of custody)
    ITEM_CHECKED = "ITEM_CHECKED"
    ITEM_CREATED = "ITEM_CREATED"
    ITEM_RECEIVED = "ITEM_RECEIVED"
    ITEM_BUNDLED = "ITEM_BUNDLED"
    ITEM_PICKED = "ITEM_PICKED"
    ITEM_DELIVERED = "ITEM_DELIVERED"
    ITEM_REJECTED = "ITEM_REJECTED"
    # stock ledger
    STOCK_CHANGED = "STOCK_CHANGED"
    # needs
    NEED_CREATED = "NEED_CREATED"
    NEED_CHANGED = "NEED_CHANGED"
    # tasks
    TASK_OFFERED = "TASK_OFFERED"
    TASK_CLAIMED = "TASK_CLAIMED"
    TASK_DECLINED = "TASK_DECLINED"
    TASK_TIMEOUT = "TASK_TIMEOUT"
    TASK_ESCALATED = "TASK_ESCALATED"
    TASK_ASSIGNED = "TASK_ASSIGNED"
    TASK_RELEASED = "TASK_RELEASED"
    TASK_PICKED = "TASK_PICKED"
    TASK_DELIVERED = "TASK_DELIVERED"
    TASK_RECEIPT_CONFIRMED = "TASK_RECEIPT_CONFIRMED"
    TASK_REROUTED = "TASK_REROUTED"
    TASK_EXPIRED = "TASK_EXPIRED"
    TASK_CANCELLED = "TASK_CANCELLED"
    # food
    FOOD_OFFERED = "FOOD_OFFERED"
    FOOD_MATCHED = "FOOD_MATCHED"
    FOOD_DELIVERED = "FOOD_DELIVERED"
    FOOD_EXPIRED = "FOOD_EXPIRED"
    FOOD_REJECTED = "FOOD_REJECTED"
    # street reports
    CASE_CREATED = "CASE_CREATED"
    CASE_POSSIBLE_DUPLICATE = "CASE_POSSIBLE_DUPLICATE"
    CASE_MERGED = "CASE_MERGED"
    CASE_HANDED_TO_DUSIB = "CASE_HANDED_TO_DUSIB"
    CASE_OUTREACH_DISPATCHED = "CASE_OUTREACH_DISPATCHED"
    CASE_FOLLOWUP = "CASE_FOLLOWUP"
    CASE_CLOSED = "CASE_CLOSED"
    # volunteers
    VOLUNTEER_UPDATED = "VOLUNTEER_UPDATED"
    # system
    COLD_NIGHT_ON = "COLD_NIGHT_ON"
    COLD_NIGHT_OFF = "COLD_NIGHT_OFF"
    REPLAY_STARTED = "REPLAY_STARTED"
    REPLAY_FINISHED = "REPLAY_FINISHED"


# --------------------------------------------------------------------------- payloads


class ItemCheckedPayload(ContractModel):
    check_id: CheckId
    item_type: SeenItemType | None
    facts: ItemFacts | None
    decision: Decision


class ItemPayload(ContractModel):
    item: Item
    site_id: SiteId | None = None
    site_name: str | None = Field(default=None, description="For the custody timeline text.")
    task_id: TaskId | None = None
    volunteer_id: VolunteerId | None = None


class StockOp(StrEnum):
    receive = "receive"
    reserve = "reserve"
    release = "release"
    consume = "consume"
    adjust = "adjust"


class StockPayload(ContractModel):
    stock: StockLine
    op: StockOp
    qty: int = Field(ge=0)
    task_id: TaskId | None = None


class NeedPayload(ContractModel):
    need: Need
    previous: Need | None = Field(default=None, description="Snapshot before the change (NEED_CHANGED).")


class TaskPayload(ContractModel):
    task: Task
    volunteer_id: VolunteerId | None = Field(default=None, description="Who declined, timed out, was released...")
    reason: str | None = None
    eta_minutes: float | None = Field(default=None, ge=0, description="TASK_OFFERED: ETA of the candidate.")
    delivered_qty: int | None = Field(default=None, ge=0, description="TASK_DELIVERED.")
    outcome: Outcome | None = Field(default=None, description="TASK_DELIVERED, outreach tasks.")
    item_type: ItemType | None = None
    receipt: Receipt | None = None
    reroute: Reroute | None = Field(default=None, description="TASK_REROUTED.")


class FoodPayload(ContractModel):
    food_lot: FoodLot
    reason: str | None = None
    portions: int | None = Field(default=None, ge=0, description="FOOD_EXPIRED: portions that went undelivered.")


class CasePayload(ContractModel):
    case: Case
    other_case_id: CaseId | None = Field(default=None, description="Merge target or possible duplicate.")
    similarity: float | None = Field(default=None, ge=0, le=1)


class VolunteerPayload(ContractModel):
    volunteer: Volunteer


class ColdNightPayload(ContractModel):
    forecast_min_c: float
    threshold_c: float


class ReplayPayload(ContractModel):
    replay_id: ReplayId
    status: ReplayState
    invariants: Invariants | None = None


_ITEM = (EntityType.item, ItemPayload)
_TASK = (EntityType.task, TaskPayload)
_FOOD = (EntityType.food_lot, FoodPayload)
_CASE = (EntityType.case, CasePayload)
_NEED = (EntityType.need, NeedPayload)

EVENT_SCHEMA: Final[dict[EventType, tuple[EntityType, type[BaseModel]]]] = {
    EventType.ITEM_CHECKED: (EntityType.item, ItemCheckedPayload),
    EventType.ITEM_CREATED: _ITEM,
    EventType.ITEM_RECEIVED: _ITEM,
    EventType.ITEM_BUNDLED: _ITEM,
    EventType.ITEM_PICKED: _ITEM,
    EventType.ITEM_DELIVERED: _ITEM,
    EventType.ITEM_REJECTED: _ITEM,
    EventType.STOCK_CHANGED: (EntityType.stock, StockPayload),
    EventType.NEED_CREATED: _NEED,
    EventType.NEED_CHANGED: _NEED,
    EventType.TASK_OFFERED: _TASK,
    EventType.TASK_CLAIMED: _TASK,
    EventType.TASK_DECLINED: _TASK,
    EventType.TASK_TIMEOUT: _TASK,
    EventType.TASK_ESCALATED: _TASK,
    EventType.TASK_ASSIGNED: _TASK,
    EventType.TASK_RELEASED: _TASK,
    EventType.TASK_PICKED: _TASK,
    EventType.TASK_DELIVERED: _TASK,
    EventType.TASK_RECEIPT_CONFIRMED: _TASK,
    EventType.TASK_REROUTED: _TASK,
    EventType.TASK_EXPIRED: _TASK,
    EventType.TASK_CANCELLED: _TASK,
    EventType.FOOD_OFFERED: _FOOD,
    EventType.FOOD_MATCHED: _FOOD,
    EventType.FOOD_DELIVERED: _FOOD,
    EventType.FOOD_EXPIRED: _FOOD,
    EventType.FOOD_REJECTED: _FOOD,
    EventType.CASE_CREATED: _CASE,
    EventType.CASE_POSSIBLE_DUPLICATE: _CASE,
    EventType.CASE_MERGED: _CASE,
    EventType.CASE_HANDED_TO_DUSIB: _CASE,
    EventType.CASE_OUTREACH_DISPATCHED: _CASE,
    EventType.CASE_FOLLOWUP: _CASE,
    EventType.CASE_CLOSED: _CASE,
    EventType.VOLUNTEER_UPDATED: (EntityType.volunteer, VolunteerPayload),
    EventType.COLD_NIGHT_ON: (EntityType.system, ColdNightPayload),
    EventType.COLD_NIGHT_OFF: (EntityType.system, ColdNightPayload),
    EventType.REPLAY_STARTED: (EntityType.system, ReplayPayload),
    EventType.REPLAY_FINISHED: (EntityType.system, ReplayPayload),
}
"""Event type -> (entity type, payload model). Every type must be listed."""


class Event(ContractModel):
    """One row of the Events table and one AppSync ``MapEvent``.

    ``entity_id`` is the id of the entity the event is about: an item code,
    ``ned_*``, ``tsk_*``, ``cas_*``, ``ofr_*``, ``vol_*``, ``<site_id>#<item_type>#<size>``
    for stock, or ``system`` for system events.
    """

    event_id: EventId
    entity_id: str = Field(min_length=1, max_length=200)
    entity_type: EntityType
    ts: UtcDateTime
    type: EventType
    payload: dict[str, Any]

    @model_validator(mode="after")
    def _payload_matches_type(self) -> Self:
        expected_entity, payload_model = EVENT_SCHEMA[self.type]
        if self.entity_type is not expected_entity:
            raise ValueError(f"{self.type} events must have entity_type={expected_entity}")
        payload_model.model_validate(self.payload)
        return self

    def typed_payload(self) -> BaseModel:
        """The payload parsed into its model (see ``EVENT_SCHEMA``)."""
        return EVENT_SCHEMA[self.type][1].model_validate(self.payload)


def stock_entity_id(site_id: str, item_type: str, size: str) -> str:
    return f"{site_id}#{item_type}#{size}"


# --------------------------------------------------------------------------- CloudWatch

METRIC_NAMESPACE: Final = "Garmahat"
METRIC_NAMES: Final = (
    "BlanketsDelivered",
    "MealsRescued",
    "MealsExpired",
    "MinutesToHelp",
    "DuplicateReports",
    "Reroutes",
    "DeclinedHelped",
    "DoubleClaims",
    "ExpiredFoodDelivered",
    "LedgerImbalance",
    "TasksEscalated",
)
"""CloudWatch metric names (namespace ``Garmahat``, dimension ``Stage``). See events.md."""
