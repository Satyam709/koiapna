"""REST request and response bodies that are not domain records themselves.

Multipart uploads (``/items/check``, ``/reports``, ``/food-offers/voice``,
``/uploads/proof``) have no model here; their form fields are declared in
``scripts/build_openapi.py`` and appear in ``openapi.yaml``.
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .common import (
    CaseId,
    CheckId,
    ContractModel,
    DraftId,
    Lat,
    Lng,
    NonEmptyStr,
    OrgId,
    ReplayId,
    S3Key,
    ShortText,
    SiteId,
    TaskId,
    UtcDateTime,
    VolunteerId,
)
from .enums import (
    FollowupAnswer,
    Handoff,
    ItemType,
    NeedStatus,
    NeedType,
    NotifyChannel,
    Outcome,
    ReplayState,
    Role,
    ScanEvent,
    Size,
    Storage,
)
from .events import Event
from .models import (
    Case,
    FoodLot,
    Invariants,
    Item,
    ItemDecision,
    ItemFacts,
    Need,
    NeedLineInput,
    Site,
    StockLine,
    Task,
    Volunteer,
)

PositiveInt = Annotated[int, Field(ge=1)]


# --------------------------------------------------------------------------- system


class Health(ContractModel):
    status: Literal["ok"]
    stage: str
    version: str


class Me(ContractModel):
    """Who the bearer token belongs to (Cognito groups and custom attributes)."""

    role: Role
    org_id: OrgId | None
    volunteer_id: VolunteerId | None
    display_name: str | None


class UploadResponse(ContractModel):
    key: S3Key = Field(description="Face-blurred copy in the media bucket. Pass it as `proof_key`.")
    faces_blurred: int = Field(ge=0)


class NotifyTarget(ContractModel):
    """Where to send "your blanket reached..." / "your food fed...". Never returned by the API."""

    channel: NotifyChannel
    to: Annotated[str, Field(min_length=3, max_length=254, description="E.164 phone or email address.")]


# --------------------------------------------------------------------------- items


class ItemCheckResponse(ContractModel):
    check_id: CheckId = Field(description="Pass to POST /items. The server keeps the facts and decision.")
    facts: ItemFacts | None
    decision: ItemDecision
    expires_at: UtcDateTime


class PickupRequest(ContractModel):
    slot_start: UtcDateTime
    slot_end: UtcDateTime
    address: NonEmptyStr = Field(description="Visible only to the assigned volunteer; deleted after pickup.")
    lat: Lat
    lng: Lng

    @model_validator(mode="after")
    def _slot_order(self) -> Self:
        if self.slot_end <= self.slot_start:
            raise ValueError("slot_end must be after slot_start")
        return self


class CreateItemRequest(ContractModel):
    check_id: CheckId
    item_type: ItemType = Field(description="Prefilled from the facts; the donor may correct it.")
    size: Size
    quantity: PositiveInt = 1
    handoff: Handoff
    drop_site_id: SiteId | None = Field(default=None, description="Required when handoff == drop_off.")
    pickup: PickupRequest | None = Field(default=None, description="Required when handoff == pickup.")
    notify: NotifyTarget | None = None

    @model_validator(mode="after")
    def _handoff_details(self) -> Self:
        if self.handoff is Handoff.drop_off and self.drop_site_id is None:
            raise ValueError("drop_site_id is required for a drop-off")
        if self.handoff is Handoff.pickup and self.pickup is None:
            raise ValueError("pickup is required for a pickup request")
        return self


class ScanRequest(ContractModel):
    event: ScanEvent
    site_id: SiteId | None = Field(default=None, description="Required for received, bundled and rejected.")
    task_id: TaskId | None = None
    volunteer_id: VolunteerId | None = None
    reason: ShortText | None = Field(default=None, description="For rejected.")

    @model_validator(mode="after")
    def _site_for_site_events(self) -> Self:
        if self.event in (ScanEvent.received, ScanEvent.bundled, ScanEvent.rejected) and self.site_id is None:
            raise ValueError(f"site_id is required for a {self.event} scan")
        return self


class ItemTracking(ContractModel):
    item: Item
    timeline: list[Event] = Field(description="Item events, oldest first. The custody chain.")


# --------------------------------------------------------------------------- needs


class SummaryLine(ContractModel):
    item_type: ItemType
    size: Size
    qty: PositiveInt


class NeedsSummary(ContractModel):
    """ "Most needed now" totals of open needs near a point."""

    lines: list[SummaryLine] = Field(description="Largest first.")
    meals: int = Field(ge=0)
    radius_km: float = Field(gt=0)
    updated_at: UtcDateTime


class CreateNeedRequest(ContractModel):
    type: NeedType
    site_id: SiteId | None = Field(default=None, description="Shelter or outreach point. Gives lat/lng.")
    case_id: CaseId | None = None
    lat: Lat | None = None
    lng: Lng | None = None
    items: list[NeedLineInput] | None = None
    meals: PositiveInt | None = None
    deadline: UtcDateTime
    urgency: Annotated[int, Field(ge=1, le=3)] = 2
    note: ShortText | None = None

    @model_validator(mode="after")
    def _where_and_what(self) -> Self:
        if self.site_id is None and (self.lat is None or self.lng is None):
            raise ValueError("give site_id, or both lat and lng")
        if self.type is NeedType.items and not self.items:
            raise ValueError("an items need must have at least one line in `items`")
        if self.type is NeedType.meals and not self.meals:
            raise ValueError("a meals need must set `meals`")
        if self.type is NeedType.outreach and self.case_id is None:
            raise ValueError("an outreach need must set `case_id`")
        return self


class PatchNeedRequest(ContractModel):
    """Any subset of fields. A cut while a van is en route triggers the re-planner."""

    items: list[NeedLineInput] | None = None
    meals: PositiveInt | None = None
    deadline: UtcDateTime | None = None
    urgency: Annotated[int, Field(ge=1, le=3)] | None = None
    status: Literal[NeedStatus.cancelled, NeedStatus.fulfilled] | None = None
    note: ShortText | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        return self


# --------------------------------------------------------------------------- food


class CreateFoodOfferRequest(ContractModel):
    lat: Lat
    lng: Lng
    address: ShortText | None = Field(default=None, description="Kitchen address; volunteer-only.")
    dishes: list[NonEmptyStr] = Field(min_length=1)
    portions: PositiveInt
    veg: bool
    cooked_at: UtcDateTime
    storage: Storage
    pickup_by: UtcDateTime | None = None
    checklist_ok: bool = Field(description="Untouched kitchen surplus, covered. Must be true.")
    draft_id: DraftId | None = Field(default=None, description="Set when confirming a voice draft.")
    notify: NotifyTarget | None = None


# --------------------------------------------------------------------------- street reports


class DusibHandoff(ContractModel):
    call: Literal["14461"]
    whatsapp: str
    whatsapp_url: str = Field(description="https://wa.me/<number>?text=<url-encoded prefill_text>")
    prefill_text: str


class ChildEscalation(ContractModel):
    childline: Literal["1098"]
    police: Literal["112"]
    message_en: str
    message_hi: str


class ReportResponse(ContractModel):
    case: Case
    dusib: DusibHandoff
    child_escalation: ChildEscalation | None


class FollowupRequest(ContractModel):
    answer: FollowupAnswer


class DusibHandoffRequest(ContractModel):
    channel: Literal["call", "whatsapp"]


class CaseReviewRequest(ContractModel):
    """Coordinator decision on a possible duplicate."""

    action: Literal["merge", "keep_separate"]
    merge_into: CaseId | None = None

    @model_validator(mode="after")
    def _target(self) -> Self:
        if self.action == "merge" and self.merge_into is None:
            raise ValueError("merge_into is required to merge")
        return self


# --------------------------------------------------------------------------- tasks and volunteers


class TaskActionRequest(ContractModel):
    """Body of claim, decline, pickup, deliver and release."""

    volunteer_id: VolunteerId
    version: int = Field(ge=0, description="The task version the client last saw.")
    proof_key: S3Key | None = Field(default=None, description="deliver: from POST /uploads/proof.")
    outcome: Outcome | None = Field(default=None, description="deliver: required for outreach tasks.")
    delivered_qty: int | None = Field(default=None, ge=0, description="deliver: defaults to the task qty.")
    lat: Lat | None = None
    lng: Lng | None = None
    client_ts: UtcDateTime | None = Field(default=None, description="When the action happened (offline queue).")


class AssignRequest(ContractModel):
    volunteer_id: VolunteerId
    version: int = Field(ge=0)


class CancelRequest(ContractModel):
    version: int = Field(ge=0)
    reason: NonEmptyStr


class ReceiptRequest(ContractModel):
    qty_received: int = Field(ge=0)
    condition_ok: bool
    note: ShortText | None = None


class VolunteerPatch(ContractModel):
    lat: Lat | None = None
    lng: Lng | None = None
    on_shift: bool | None = None

    @model_validator(mode="after")
    def _pair(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("send lat and lng together")
        return self


# --------------------------------------------------------------------------- console


class MapState(ContractModel):
    sites: list[Site]
    stock: list[StockLine]
    needs: list[Need] = Field(description="Open and partially fulfilled needs.")
    food_lots: list[FoodLot] = Field(description="Open and matched lots.")
    cases: list[Case] = Field(description="Cases from tonight that are not closed.")
    tasks: list[Task] = Field(description="Tasks that are not terminal.")
    volunteers: list[Volunteer] = Field(description="On-shift volunteers.")
    cold_night: bool
    generated_at: UtcDateTime


class ReplayStartRequest(ContractModel):
    speed: int = Field(default=20, ge=1, le=60)
    seed: int = 42


class ReplayStarted(ContractModel):
    replay_id: ReplayId
    status: ReplayState


class ReplayStatus(ContractModel):
    replay_id: ReplayId
    status: ReplayState
    speed: int
    seed: int
    started_at: UtcDateTime
    finished_at: UtcDateTime | None
    progress: float = Field(ge=0, le=1)
    invariants: Invariants | None
    error: str | None
