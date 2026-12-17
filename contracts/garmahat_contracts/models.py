"""Domain models: the records the engine stores and the API returns.

Source of truth for field names. ``openapi.yaml`` and ``ts/api.d.ts`` are
generated from these classes (``make gen``); never edit them by hand.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Self

from pydantic import Field, model_validator

from .common import (
    BundleId,
    CaseId,
    CheckId,
    ContractModel,
    DonorRef,
    Geohash,
    ItemCode,
    Lat,
    Lng,
    NeedId,
    NonEmptyStr,
    OfferId,
    OrgId,
    S3Key,
    ShortText,
    SiteId,
    TaskId,
    UtcDateTime,
    VolunteerId,
)
from .enums import (
    AgeGroup,
    CaseStatus,
    Condition,
    Covering,
    DataSource,
    Decision,
    FollowupAnswer,
    FoodLotStatus,
    Handoff,
    ItemStatus,
    ItemType,
    NeedStatus,
    NeedType,
    OrgType,
    Outcome,
    Posture,
    Risk,
    SeenItemType,
    ShelterType,
    SiteKind,
    Size,
    Storage,
    TaskKind,
    TaskStatus,
    Vehicle,
)

Count = Annotated[int, Field(ge=0)]
PositiveInt = Annotated[int, Field(ge=1)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


# --------------------------------------------------------------------------- orgs, sites, stock


class Org(ContractModel):
    org_id: OrgId
    name: NonEmptyStr
    type: OrgType
    darpan_id: str | None = Field(description="NGO Darpan id, checked by hand (fictional in the demo).")
    fssai_reg_no: str | None = Field(description="Required for food tasks.")
    verified: bool


class Site(ContractModel):
    site_id: SiteId
    org_id: OrgId | None
    kind: SiteKind
    name: NonEmptyStr
    lat: Lat
    lng: Lng
    geohash: Geohash
    address: ShortText | None = Field(description="Public address. Collection points and outreach points only.")
    opening_hours: ShortText | None = Field(description='Free text, e.g. "18:00-23:00 daily". Collection points.')
    shelter_type: ShelterType | None
    dusib_code: str | None
    capacity: Count | None
    last_night_occupancy: Count | None
    occupancy_snapshot_at: UtcDateTime | None
    data_source: DataSource


class StockLine(ContractModel):
    """One ledger row per (site, item type, size).

    Invariant: ``available + reserved + delivered == received`` and nothing is
    negative. ``ledger.py`` enforces it; :meth:`is_balanced` checks it.
    """

    site_id: SiteId
    item_type: ItemType
    size: Size
    available: Count
    reserved: Count
    delivered: Count
    received: Count

    def is_balanced(self) -> bool:
        return self.available + self.reserved + self.delivered == self.received


# --------------------------------------------------------------------------- needs


class NeedLineInput(ContractModel):
    """A need line as sent by an org (POST /needs, PATCH /needs/{need_id})."""

    item_type: ItemType
    size: Size
    qty: PositiveInt


class NeedLine(ContractModel):
    """A need line as stored and returned: ``fulfilled`` counts what has been delivered."""

    item_type: ItemType
    size: Size
    qty: PositiveInt
    fulfilled: Count = 0


class Need(ContractModel):
    need_id: NeedId
    org_id: OrgId | None = Field(description="None for outreach needs raised from a street report.")
    type: NeedType
    site_id: SiteId | None
    case_id: CaseId | None = Field(description="Set for outreach needs: the street report this need serves.")
    lat: Lat
    lng: Lng
    items: list[NeedLine] | None = Field(description="Set when type == items.")
    meals: PositiveInt | None = Field(description="Set when type == meals.")
    meals_fulfilled: Count = 0
    deadline: UtcDateTime
    urgency: Annotated[int, Field(ge=1, le=3, description="1 = low, 3 = urgent.")]
    status: NeedStatus
    note: ShortText | None = None
    created_at: UtcDateTime
    updated_at: UtcDateTime

    @model_validator(mode="after")
    def _shape_matches_type(self) -> Self:
        if self.type is NeedType.items and not self.items:
            raise ValueError("an items need must have at least one line in `items`")
        if self.type is NeedType.meals and not self.meals:
            raise ValueError("a meals need must set `meals`")
        if self.type is NeedType.outreach and self.case_id is None:
            raise ValueError("an outreach need must set `case_id`")
        return self


# --------------------------------------------------------------------------- items (Give warmth)


class ItemFacts(ContractModel):
    """What the vision model saw. Facts only: no decision."""

    item_type: SeenItemType
    size: Size | None = Field(description="None when the model could not tell.")
    condition: Condition | None
    stains: bool
    quantity: Count
    confidence: Confidence


class ItemDecision(ContractModel):
    """Decided by rules in code (``item_rules.py``), never by the model."""

    decision: Decision
    reasons: list[str]
    message_en: NonEmptyStr
    message_hi: NonEmptyStr


class DeliveredTo(ContractModel):
    site_id: SiteId | None
    name: NonEmptyStr = Field(description='Shown to the donor: "reached Kasturba Nagar shelter".')
    at: UtcDateTime


class Item(ContractModel):
    item_code: ItemCode
    check_id: CheckId
    item_type: ItemType
    size: Size
    quantity: PositiveInt
    condition: Condition | None
    facts: ItemFacts | None
    decision: ItemDecision
    donor_ref: DonorRef
    handoff: Handoff
    drop_site_id: SiteId | None = Field(description="Chosen collection point when handoff == drop_off.")
    holder_site_id: SiteId | None = Field(description="Where the item physically is now, if at a site.")
    task_id: TaskId | None = Field(description="Task currently moving the item.")
    status: ItemStatus
    delivered_to: DeliveredTo | None
    proof_key: S3Key | None = Field(description="Face-blurred delivery photo in the media bucket.")
    created_at: UtcDateTime
    updated_at: UtcDateTime


# --------------------------------------------------------------------------- food


class FoodLot(ContractModel):
    offer_id: OfferId
    donor_ref: DonorRef
    lat: Lat
    lng: Lng
    dishes: list[NonEmptyStr] = Field(min_length=1)
    portions: PositiveInt
    portions_allocated: Count = 0
    portions_delivered: Count = 0
    veg: bool
    cooked_at: UtcDateTime
    storage: Storage
    safe_until: UtcDateTime = Field(description="cooked_at + window(storage). Hard deadline for delivery.")
    pickup_by: UtcDateTime | None
    checklist_ok: bool
    status: FoodLotStatus
    status_reason: ShortText | None = None
    created_at: UtcDateTime
    updated_at: UtcDateTime


# --------------------------------------------------------------------------- street reports


class TriageFacts(ContractModel):
    """What the vision model saw in a street photo. Facts only."""

    person_visible: bool
    count: Count
    posture: Posture
    covering: Covering
    apparent_age_group: AgeGroup
    confidence: Confidence


class TriageResult(ContractModel):
    """Decided by ``risk_rules.py``. Every point added has a reason."""

    facts: TriageFacts | None = Field(description="None when the AI failed; rules then use weather and hour only.")
    risk: Risk
    score: Count
    reasons: list[str]
    escalate_child: bool
    needs_review: bool


class Case(ContractModel):
    """A street report of a person out in the cold."""

    case_id: CaseId
    lat: Lat
    lng: Lng
    geohash: Geohash
    note: ShortText | None
    has_photo: bool = Field(description="Reports without a photo are shown as unverified.")
    blurred_image_key: S3Key | None = Field(description="Face-blurred copy. The raw upload is never returned.")
    triage: TriageResult
    merged_into: CaseId | None
    possible_duplicate_of: CaseId | None
    merged_count: Count = Field(description="How many other reports were merged into this one.")
    status: CaseStatus
    outcome: Outcome | None
    followup_answer: FollowupAnswer | None
    handed_to_dusib_at: UtcDateTime | None
    reported_at: UtcDateTime
    updated_at: UtcDateTime


# --------------------------------------------------------------------------- tasks and volunteers


class Stop(ContractModel):
    site_id: SiteId | None
    name: NonEmptyStr
    lat: Lat
    lng: Lng
    address: ShortText | None = Field(
        description="Home pickup address. Returned only to the assigned volunteer; null for everyone else."
    )


class Receipt(ContractModel):
    qty_received: Count
    condition_ok: bool
    note: ShortText | None
    confirmed_at: UtcDateTime


class Task(ContractModel):
    task_id: TaskId
    kind: TaskKind
    need_id: NeedId
    offer_id: OfferId | None = Field(description="Food lot this task carries (meals tasks).")
    case_id: CaseId | None = Field(description="Street report this task serves (outreach tasks).")
    item_codes: list[ItemCode] = Field(description="Citizen items carried, if any.")
    item_type: ItemType | None
    size: Size | None
    pickup: Stop
    drop: Stop
    qty: PositiveInt
    deadline: UtcDateTime
    safe_until: UtcDateTime | None = Field(description="Food tasks: copied from the food lot.")
    status: TaskStatus
    offered_to: VolunteerId | None = Field(description="Candidate currently being asked by the workflow.")
    volunteer_id: VolunteerId | None = Field(description="Volunteer who holds the claim.")
    volunteer_name: str | None = Field(description='Shown on conflicts: "Already claimed by Van 2".')
    candidates_tried: Count
    version: Count = Field(description="Incremented on every change. Send it back on every action.")
    explanation: str = Field(description="Why the matcher chose this pickup, drop and volunteer.")
    bundle_id: BundleId | None
    outcome: Outcome | None
    proof_key: S3Key | None
    receipt: Receipt | None
    created_at: UtcDateTime
    updated_at: UtcDateTime


class Kit(ContractModel):
    blankets: Count
    meals: Count


class Volunteer(ContractModel):
    volunteer_id: VolunteerId
    org_id: OrgId
    display_name: NonEmptyStr = Field(description='Fictional label, e.g. "Van 2 (Lantern Night Collective)".')
    vetted: bool
    vehicle: Vehicle
    capacity: Count
    lat: Lat
    lng: Lng
    on_shift: bool
    phone_alias: str = Field(description="Alias that maps to an allow-listed team phone. Never a real number.")
    kit: Kit
    location_updated_at: UtcDateTime | None


class Reroute(ContractModel):
    """Output of the re-planner when a need changes mid-route."""

    task_id: TaskId
    volunteer_id: VolunteerId
    from_need_id: NeedId
    drop_qty: Count = Field(description="How many to still drop at the original destination.")
    surplus_qty: Count
    new_need_id: NeedId | None
    new_drop: Stop | None
    extra_minutes: Count | None
    message_en: NonEmptyStr = Field(
        description='"Drop 10 at Shelter 7. Take 20 to Nizamuddin outreach point (+6 min)."'
    )
    message_hi: NonEmptyStr


# --------------------------------------------------------------------------- metrics


class NightMetrics(ContractModel):
    """The night's numbers. Definitions are in ``contracts/events.md``."""

    night_of: date = Field(description="Night of D = 18:00 IST on D to 08:00 IST on D+1.")
    blankets_delivered: Count
    meals_rescued: Count
    meals_expired: Count
    median_minutes_to_help: Annotated[float, Field(ge=0)] | None
    duplicate_pct: Annotated[float, Field(ge=0, le=100)]
    reroutes: Count
    declined_helped: Count
    double_claims: Count
    expired_food_delivered: Count
    ledger_balanced: bool


class Invariants(ContractModel):
    """Must hold after every replay: 0, 0, True, 0."""

    double_claims: Count
    expired_food_delivered: Count
    ledger_balanced: bool
    unresolved: Count = Field(description="Items, cases and tasks not in a terminal state at the end.")

    def all_hold(self) -> bool:
        return (
            self.double_claims == 0
            and self.expired_food_delivered == 0
            and self.ledger_balanced
            and self.unresolved == 0
        )
