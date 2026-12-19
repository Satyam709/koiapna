"""Every enum in the contracts. Values are the exact JSON strings."""

from __future__ import annotations

from enum import StrEnum


class OrgType(StrEnum):
    outreach = "outreach"
    shelter_operator = "shelter_operator"
    collection = "collection"
    food_recovery = "food_recovery"


class SiteKind(StrEnum):
    shelter = "shelter"
    collection_point = "collection_point"
    van_kit = "van_kit"
    outreach_point = "outreach_point"


class ShelterType(StrEnum):
    men = "men"
    women = "women"
    family = "family"
    general = "general"


class DataSource(StrEnum):
    """Where a site record came from. ``dusib_snapshot`` rows must be credited."""

    dusib_snapshot = "dusib_snapshot"
    fictional = "fictional"


class ItemType(StrEnum):
    blanket = "blanket"
    jacket = "jacket"
    sweater = "sweater"
    cap_socks = "cap_socks"


class SeenItemType(StrEnum):
    """What the AI saw. Superset of ``ItemType``."""

    blanket = "blanket"
    jacket = "jacket"
    sweater = "sweater"
    cap_socks = "cap_socks"
    not_warm_item = "not_warm_item"
    unclear = "unclear"


class Size(StrEnum):
    adult = "adult"
    child = "child"


class Condition(StrEnum):
    new = "new"
    good = "good"
    worn = "worn"
    torn = "torn"


class Decision(StrEnum):
    accept = "accept"
    wash_first = "wash_first"
    reject = "reject"
    needs_review = "needs_review"


class ItemStatus(StrEnum):
    checked = "checked"  # created after the photo check, not yet handed over
    received = "received"  # scanned in at a collection point
    bundled = "bundled"  # packed into a bundle for a task
    in_transit = "in_transit"  # picked up by a volunteer
    delivered = "delivered"  # handed over at the destination (terminal)
    rejected = "rejected"  # rejected at the collection point (terminal)


class Handoff(StrEnum):
    drop_off = "drop_off"
    pickup = "pickup"


class ScanEvent(StrEnum):
    """What a QR scan records. ``picked`` moves the item to ``in_transit``."""

    received = "received"
    bundled = "bundled"
    picked = "picked"
    delivered = "delivered"
    rejected = "rejected"


class NeedType(StrEnum):
    items = "items"
    meals = "meals"
    outreach = "outreach"


class NeedStatus(StrEnum):
    open = "open"
    partially_fulfilled = "partially_fulfilled"
    fulfilled = "fulfilled"
    expired = "expired"
    cancelled = "cancelled"


class Storage(StrEnum):
    hot_held = "hot_held"
    room_temp = "room_temp"
    chilled = "chilled"


class FoodLotStatus(StrEnum):
    open = "open"
    matched = "matched"
    delivered = "delivered"
    expired_unclaimed = "expired_unclaimed"
    rejected = "rejected"


class Posture(StrEnum):
    lying = "lying"
    sitting = "sitting"
    standing = "standing"
    unclear = "unclear"


class Covering(StrEnum):
    none = "none"
    thin = "thin"
    blanket = "blanket"
    unclear = "unclear"


class AgeGroup(StrEnum):
    child = "child"
    adult = "adult"
    elderly = "elderly"
    unclear = "unclear"


class Risk(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class CaseStatus(StrEnum):
    new = "new"
    possible_duplicate = "possible_duplicate"
    merged = "merged"
    handed_to_dusib = "handed_to_dusib"
    outreach_dispatched = "outreach_dispatched"
    closed = "closed"


class Outcome(StrEnum):
    """Outcome of an outreach task, recorded by the volunteer on delivery."""

    accepted_shelter = "accepted_shelter"
    declined_helped = "declined_helped"
    not_found = "not_found"
    medical = "medical"


class FollowupAnswer(StrEnum):
    yes = "yes"
    no = "no"
    unknown = "unknown"


class TaskKind(StrEnum):
    items = "items"
    meals = "meals"
    outreach = "outreach"
    pickup_batch = "pickup_batch"


class TaskStatus(StrEnum):
    offered = "offered"
    claimed = "claimed"
    picked = "picked"
    delivered = "delivered"
    expired = "expired"
    escalated = "escalated"
    cancelled = "cancelled"


class TaskAction(StrEnum):
    """The POST /tasks/{task_id}/<action> verbs."""

    claim = "claim"
    decline = "decline"
    pickup = "pickup"
    deliver = "deliver"
    release = "release"
    assign = "assign"
    cancel = "cancel"


class Vehicle(StrEnum):
    bike = "bike"
    van = "van"


class DedupVerdict(StrEnum):
    merge = "merge"
    possible = "possible"
    none = "none"


class Role(StrEnum):
    """Cognito groups. Public callers (donor, reporter) have no token."""

    public = "public"
    citizen = "citizen"
    org = "org"
    volunteer = "volunteer"
    coordinator = "coordinator"
    admin = "admin"


class NotifyChannel(StrEnum):
    sms = "sms"
    email = "email"


class ReplayState(StrEnum):
    running = "running"
    done = "done"
    failed = "failed"


class EntityType(StrEnum):
    item = "item"
    need = "need"
    task = "task"
    case = "case"
    food_lot = "food_lot"
    stock = "stock"
    volunteer = "volunteer"
    system = "system"
