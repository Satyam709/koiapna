"""Generate ``contracts/openapi.yaml`` and ``contracts/ts/constants.ts`` from the Pydantic models.

    python scripts/build_openapi.py          # write the files
    python scripts/build_openapi.py --check  # fail if the committed files are stale (CI)

Schemas come from the models; examples come from ``fixtures/``; operations are
declared in ``OPERATIONS`` below. Edit this file and the models, never the YAML.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from garmahat_contracts import __version__, ai, api, enums, errors, events, fixtures, models, rules  # noqa: E402

OPENAPI_PATH = ROOT / "openapi.yaml"
CONSTANTS_PATH = ROOT / "ts" / "constants.ts"

Role = Literal["citizen", "org", "volunteer", "coordinator", "admin"]


@dataclass(frozen=True)
class Multipart:
    fields: dict[str, dict[str, Any]]
    required: tuple[str, ...]


ListOf = fixtures.ListOf

Body = type[BaseModel] | Multipart | None
Resp = type[BaseModel] | ListOf | Literal["csv"] | None


@dataclass(frozen=True)
class Param:
    name: str
    where: Literal["query", "path"]
    schema: dict[str, Any]
    description: str
    required: bool = False


@dataclass(frozen=True)
class Op:
    method: Literal["get", "post", "patch"]
    path: str
    op_id: str
    tag: str
    summary: str
    roles: tuple[Role, ...] = ()  # () = public, no token
    body: Body = None
    body_examples: tuple[str, ...] = ()
    status: int = 200
    response: Resp = None
    examples: tuple[str, ...] = ()
    errors: tuple[tuple[int, tuple[str, ...]], ...] = ()  # (status, fixture names), beyond the shared ones
    conflict: bool = False  # 409 returns ConflictResponse (with `current`)
    params: tuple[Param, ...] = ()
    description: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


IMAGE = {"type": "string", "format": "binary", "description": "JPEG, PNG or WebP, at most 4 MB (compress to <= 2 MB)."}
AUDIO = {"type": "string", "format": "binary", "description": "Voice note: webm, ogg, mp4, mpeg or wav, at most 4 MB."}

P_LAT = Param("lat", "query", {"type": "number", "minimum": -90, "maximum": 90}, "Latitude.", True)
P_LNG = Param("lng", "query", {"type": "number", "minimum": -180, "maximum": 180}, "Longitude.", True)


def path_param(name: str, pattern: str, desc: str) -> Param:
    return Param(name, "path", {"type": "string", "pattern": pattern}, desc, True)


P_CODE = path_param("item_code", r"^GM-[A-Z0-9]{4}$", "Item code from the QR label.")
P_NEED = path_param("need_id", r"^ned_[0-9A-Za-z_]{2,40}$", "Need id.")
P_TASK = path_param("task_id", r"^tsk_[0-9A-Za-z_]{2,40}$", "Task id.")
P_CASE = path_param("case_id", r"^cas_[0-9A-Za-z_]{2,40}$", "Case (street report) id.")
P_OFFER = path_param("offer_id", r"^ofr_[0-9A-Za-z_]{2,40}$", "Food lot id.")
P_SITE = path_param("site_id", r"^sit_[0-9A-Za-z_]{2,40}$", "Site id.")
P_VOL = path_param("volunteer_id", r"^vol_[0-9A-Za-z_]{2,40}$", "Volunteer id.")
P_REPLAY = path_param("replay_id", r"^rpl_[0-9A-Za-z_]{2,40}$", "Replay id.")


def enum_param(name: str, enum: type[Any], desc: str) -> Param:
    return Param(name, "query", {"type": "string", "enum": [e.value for e in enum]}, desc)


def id_param(name: str, prefix: str, desc: str) -> Param:
    return Param(name, "query", {"type": "string", "pattern": f"^{prefix}_[0-9A-Za-z_]{{2,40}}$"}, desc)


TASK_ACTION_DOC = (
    "Send the task `version` you last saw. The server applies the action only if the task is still in an allowed "
    "status and the version matches; otherwise it returns **409** with `current` (the task as stored now). "
    "Offline clients replay their queue in order and drop an action that gets 409."
)

OPERATIONS: list[Op] = [
    # ------------------------------------------------------------------ system
    Op("get", "/health", "getHealth", "system", "Liveness and version", response=api.Health, examples=("health.json",)),
    Op(
        "get",
        "/me",
        "getMe",
        "system",
        "Who the bearer token belongs to",
        roles=("citizen", "org", "volunteer", "coordinator", "admin"),
        response=api.Me,
        examples=("me_volunteer.json", "me_coordinator.json"),
    ),
    Op(
        "post",
        "/uploads/proof",
        "uploadProof",
        "system",
        "Upload a delivery proof photo (faces are blurred)",
        roles=("volunteer",),
        body=Multipart({"image": IMAGE}, ("image",)),
        status=201,
        response=api.UploadResponse,
        examples=("upload_proof.json",),
        errors=((413, ("error_payload_too_large.json",)), (415, ("error_unsupported_media_type.json",))),
        description="Stores only the face-blurred copy. Pass the returned `key` as `proof_key` when delivering.",
    ),
    Op(
        "get",
        "/media",
        "getMedia",
        "system",
        "Redirect to a short-lived signed URL for a media key",
        params=(
            Param(
                "key",
                "query",
                {"type": "string", "pattern": "^media/[A-Za-z0-9/_.-]{1,500}$"},
                "A `blurred_image_key`, `proof_key` or TTS `audio_key`. Raw keys are never served.",
                True,
            ),
        ),
        status=302,
        errors=((404, ("error_not_found.json",)),),
        description="Use directly as an `<img src>` or `<audio src>`. The signed URL lives 5 minutes. "
        "Only the media bucket (blurred photos, TTS audio) is reachable.",
    ),
    # ------------------------------------------------------------------ items (Give warmth)
    Op(
        "post",
        "/items/check",
        "checkItem",
        "items",
        "Photo check of a donated item (AI facts + rule decision)",
        body=Multipart(
            {"image": IMAGE, "declared_type": {"type": "string", "enum": [e.value for e in enums.ItemType]}},
            ("image",),
        ),
        response=api.ItemCheckResponse,
        examples=(
            "item_check_accept.json",
            "item_check_wash_first.json",
            "item_check_reject.json",
            "item_check_needs_review.json",
        ),
        errors=(
            (413, ("error_payload_too_large.json",)),
            (415, ("error_unsupported_media_type.json",)),
            (429, ("error_rate_limited.json",)),
        ),
        description="AI failure never fails this call: the decision becomes `needs_review`. "
        "The server keeps the facts and decision under `check_id` for 24 h.",
    ),
    Op(
        "post",
        "/items",
        "createItem",
        "items",
        "Create a donated item from an accepted check; returns its GM- code",
        body=api.CreateItemRequest,
        body_examples=("create_item_request_drop_off.json", "create_item_request_pickup.json"),
        status=201,
        response=models.Item,
        examples=("item_checked.json",),
        errors=((404, ("error_not_found.json",)), (422, ("error_item_rejected.json",))),
        description="Allowed when the check decision is `accept`, `wash_first` or `needs_review`; "
        "`reject` gives 422 ITEM_REJECTED, an expired check 422 CHECK_EXPIRED.",
    ),
    Op(
        "get",
        "/items/{item_code}",
        "trackItem",
        "items",
        "Item plus its chain-of-custody timeline",
        params=(P_CODE,),
        response=api.ItemTracking,
        examples=("item_tracking.json",),
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "post",
        "/items/{item_code}/scan",
        "scanItem",
        "items",
        "Record a QR scan (received, bundled, picked, delivered, rejected)",
        roles=("org", "volunteer", "coordinator"),
        params=(P_CODE,),
        body=api.ScanRequest,
        body_examples=("scan_request_received.json",),
        response=models.Item,
        examples=("item_received.json",),
        errors=((404, ("error_not_found.json",)), (409, ("error_invalid_scan.json",))),
        description="`received` adds the item to the site's stock ledger. "
        "An out-of-order scan gives 409 INVALID_TRANSITION.",
    ),
    # ------------------------------------------------------------------ needs
    Op(
        "get",
        "/needs/summary",
        "getNeedsSummary",
        "needs",
        '"Most needed now" near a point',
        params=(
            P_LAT,
            P_LNG,
            Param(
                "radius_km",
                "query",
                {"type": "number", "exclusiveMinimum": 0, "maximum": 50, "default": 8},
                "Search radius.",
            ),
        ),
        response=api.NeedsSummary,
        examples=("needs_summary.json",),
    ),
    Op(
        "get",
        "/needs",
        "listNeeds",
        "needs",
        "List needs",
        roles=("org", "coordinator"),
        params=(
            id_param("site_id", "sit", "Filter by site."),
            id_param("org_id", "org", "Filter by org."),
            enum_param("status", enums.NeedStatus, "Filter by status."),
            enum_param("type", enums.NeedType, "Filter by type."),
        ),
        response=ListOf(models.Need),
        examples=("needs.json",),
    ),
    Op(
        "post",
        "/needs",
        "createNeed",
        "needs",
        "Post a need (blankets, meals)",
        roles=("org", "coordinator"),
        body=api.CreateNeedRequest,
        body_examples=("create_need_request.json",),
        status=201,
        response=models.Need,
        examples=("need_items.json",),
    ),
    Op(
        "get",
        "/needs/{need_id}",
        "getNeed",
        "needs",
        "Get a need",
        roles=("org", "coordinator"),
        params=(P_NEED,),
        response=models.Need,
        examples=("need_items.json",),
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "patch",
        "/needs/{need_id}",
        "updateNeed",
        "needs",
        "Change a need (a cut mid-route triggers the re-planner)",
        roles=("org", "coordinator"),
        params=(P_NEED,),
        body=api.PatchNeedRequest,
        body_examples=("patch_need_request.json",),
        response=models.Need,
        examples=("need_items_cut.json",),
        errors=((404, ("error_not_found.json",)),),
    ),
    # ------------------------------------------------------------------ sites and stock
    Op(
        "get",
        "/sites",
        "listSites",
        "sites",
        "List sites (shelters, collection points, outreach points)",
        params=(enum_param("kind", enums.SiteKind, "Filter by kind."),),
        response=ListOf(models.Site),
        examples=("sites.json",),
    ),
    Op(
        "get",
        "/sites/{site_id}",
        "getSite",
        "sites",
        "Get a site",
        params=(P_SITE,),
        response=models.Site,
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "get",
        "/stock",
        "listStock",
        "sites",
        "Stock ledger lines",
        roles=("org", "volunteer", "coordinator"),
        params=(id_param("site_id", "sit", "Filter by site."),),
        response=ListOf(models.StockLine),
        examples=("stock.json",),
    ),
    # ------------------------------------------------------------------ food
    Op(
        "post",
        "/food-offers",
        "createFoodOffer",
        "food",
        "Offer surplus food (safe-until computed by the server)",
        body=api.CreateFoodOfferRequest,
        body_examples=("create_food_offer_request.json",),
        status=201,
        response=models.FoodLot,
        examples=("food_lot_open.json",),
        errors=((422, ("error_too_late.json", "error_checklist_required.json")),),
        description="`safe_until = cooked_at + window(storage)`. If no need can be reached 30 minutes before "
        "`safe_until`, the offer is refused with 422 TOO_LATE (`details.safe_until`).",
    ),
    Op(
        "post",
        "/food-offers/voice",
        "draftFoodOfferFromVoice",
        "food",
        "Hindi voice note to a food offer draft",
        body=Multipart({"audio": AUDIO}, ("audio",)),
        response=ai.FoodLotDraft,
        examples=("food_lot_draft.json",),
        errors=((413, ("error_payload_too_large.json",)), (415, ("error_unsupported_media_type.json",))),
        description="Returns a draft to confirm. Nothing is created until the donor submits POST /food-offers.",
    ),
    Op(
        "get",
        "/food-offers/{offer_id}",
        "getFoodOffer",
        "food",
        "Get a food lot (donor's status page)",
        params=(P_OFFER,),
        response=models.FoodLot,
        examples=("food_lot_open.json", "food_lot_expired.json"),
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "get",
        "/food-offers/{offer_id}/fssai-record",
        "getFssaiRecord",
        "food",
        "FSSAI Schedule 2-style donation record (CSV)",
        roles=("org", "coordinator"),
        params=(P_OFFER,),
        response="csv",
        errors=((404, ("error_not_found.json",)),),
    ),
    # ------------------------------------------------------------------ street reports and cases
    Op(
        "post",
        "/reports",
        "createReport",
        "reports",
        "Report a person out in the cold (no login)",
        body=Multipart(
            {
                "image": IMAGE,
                "lat": {"type": "number", "minimum": -90, "maximum": 90},
                "lng": {"type": "number", "minimum": -180, "maximum": 180},
                "note": {"type": "string", "maxLength": 500},
            },
            ("lat", "lng"),
        ),
        status=201,
        response=api.ReportResponse,
        examples=("report_response_high.json", "report_response_child.json"),
        errors=(
            (413, ("error_payload_too_large.json",)),
            (415, ("error_unsupported_media_type.json",)),
            (429, ("error_rate_limited.json",)),
        ),
        description="Faces are blurred before storage; only `blurred_image_key` is ever returned. "
        "A report without a photo is accepted and shown as unverified. AI failure still creates the case "
        "with `triage.needs_review = true`.",
    ),
    Op(
        "post",
        "/reports/{case_id}/followup",
        "answerFollowup",
        "reports",
        '"Did help arrive?"',
        params=(P_CASE,),
        body=api.FollowupRequest,
        body_examples=("followup_request.json",),
        response=models.Case,
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "post",
        "/reports/{case_id}/dusib-handoff",
        "markDusibHandoff",
        "reports",
        "Record that the reporter tapped Call/WhatsApp DUSIB",
        params=(P_CASE,),
        body=api.DusibHandoffRequest,
        response=models.Case,
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "get",
        "/cases",
        "listCases",
        "reports",
        "List street reports",
        roles=("coordinator",),
        params=(enum_param("status", enums.CaseStatus, "Filter by status."),),
        response=ListOf(models.Case),
        examples=("cases.json",),
    ),
    Op(
        "get",
        "/cases/{case_id}",
        "getCase",
        "reports",
        "Get a street report",
        roles=("volunteer", "coordinator"),
        params=(P_CASE,),
        response=models.Case,
        examples=("case_possible_duplicate.json",),
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "post",
        "/cases/{case_id}/review",
        "reviewCase",
        "reports",
        "Coordinator: merge or keep a possible duplicate",
        roles=("coordinator",),
        params=(P_CASE,),
        body=api.CaseReviewRequest,
        body_examples=("case_review_request.json",),
        response=models.Case,
        errors=((404, ("error_not_found.json",)),),
    ),
    # ------------------------------------------------------------------ tasks
    Op(
        "get",
        "/tasks",
        "listTasks",
        "tasks",
        "Tasks for a volunteer (offered to them, or claimed by them)",
        roles=("volunteer", "coordinator"),
        params=(
            id_param("volunteer_id", "vol", "Volunteer."),
            enum_param("status", enums.TaskStatus, "Filter by status."),
        ),
        response=ListOf(models.Task),
        examples=("tasks.json",),
    ),
    Op(
        "get",
        "/tasks/{task_id}",
        "getTask",
        "tasks",
        "Get a task",
        roles=("volunteer", "coordinator", "org"),
        params=(P_TASK,),
        response=models.Task,
        examples=("task_offered.json",),
        errors=((404, ("error_not_found.json",)),),
    ),
    *[
        Op(
            "post",
            f"/tasks/{{task_id}}/{action}",
            f"{action}Task",
            "tasks",
            summary,
            roles=("volunteer",),
            params=(P_TASK,),
            body=api.TaskActionRequest,
            body_examples=body_ex,
            response=models.Task,
            examples=ok_ex,
            conflict=True,
            errors=((404, ("error_not_found.json",)),),
            description=TASK_ACTION_DOC + extra_doc,
        )
        for action, summary, body_ex, ok_ex, extra_doc in [
            (
                "claim",
                "Claim an offered task (exactly one volunteer wins)",
                ("task_action_claim.json",),
                ("task_claimed.json",),
                " A losing claim gets 409 ALREADY_CLAIMED.",
            ),
            ("decline", "Decline an offer (the workflow asks the next candidate)", (), ("task_offered.json",), ""),
            ("pickup", "Mark picked up", (), (), ""),
            (
                "deliver",
                "Mark delivered (outreach tasks need `outcome`)",
                ("task_action_deliver_outreach.json",),
                ("task_delivered_outreach.json",),
                " For outreach, `declined_helped` uses one blanket and one meal from the van kit "
                "(409 KIT_EMPTY if none).",
            ),
            ("release", "Give a claimed task back (it is offered again)", (), (), ""),
        ]
    ],
    Op(
        "post",
        "/tasks/{task_id}/assign",
        "assignTask",
        "tasks",
        "Coordinator override: assign to a volunteer",
        roles=("coordinator",),
        params=(P_TASK,),
        body=api.AssignRequest,
        body_examples=("assign_request.json",),
        response=models.Task,
        conflict=True,
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "post",
        "/tasks/{task_id}/cancel",
        "cancelTask",
        "tasks",
        "Coordinator: cancel a task (reservations released)",
        roles=("coordinator",),
        params=(P_TASK,),
        body=api.CancelRequest,
        body_examples=("cancel_request.json",),
        response=models.Task,
        conflict=True,
        errors=((404, ("error_not_found.json",)),),
    ),
    Op(
        "post",
        "/tasks/{task_id}/receipt",
        "confirmReceipt",
        "tasks",
        "Receiving org confirms quantity and condition",
        roles=("org",),
        params=(P_TASK,),
        body=api.ReceiptRequest,
        body_examples=("receipt_request.json",),
        response=models.Task,
        conflict=True,
        errors=((404, ("error_not_found.json",)),),
        description="Only for delivered items and meals tasks. Meals receipts generate the FSSAI record.",
    ),
    # ------------------------------------------------------------------ volunteers
    Op(
        "get",
        "/volunteers",
        "listVolunteers",
        "volunteers",
        "List volunteers",
        roles=("coordinator",),
        params=(
            id_param("org_id", "org", "Filter by org."),
            Param("on_shift", "query", {"type": "boolean"}, "Filter by shift."),
        ),
        response=ListOf(models.Volunteer),
        examples=("volunteers.json",),
    ),
    Op(
        "patch",
        "/volunteers/{volunteer_id}",
        "updateVolunteer",
        "volunteers",
        "Update position or shift",
        roles=("volunteer", "coordinator"),
        params=(P_VOL,),
        body=api.VolunteerPatch,
        body_examples=("volunteer_patch.json",),
        response=models.Volunteer,
        errors=((404, ("error_not_found.json",)),),
    ),
    # ------------------------------------------------------------------ console
    Op(
        "get",
        "/map/state",
        "getMapState",
        "console",
        "Everything the live map needs, in one call",
        roles=("coordinator",),
        response=api.MapState,
        examples=("map_state.json",),
        description="Load once, then apply AppSync `onMapEvent` events (upsert the entity snapshot in each payload).",
    ),
    Op(
        "get",
        "/metrics/night",
        "getNightMetrics",
        "console",
        "The night's numbers",
        params=(
            Param(
                "night_of",
                "query",
                {"type": "string", "format": "date"},
                "Night of D = 18:00 IST on D to 08:00 IST on D+1. Defaults to the current night.",
            ),
        ),
        response=models.NightMetrics,
        examples=("night_metrics.json",),
    ),
    Op(
        "post",
        "/replay/start",
        "startReplay",
        "replay",
        'Public "Replay a cold night" (demo stage only)',
        body=api.ReplayStartRequest,
        body_examples=("replay_start_request.json",),
        status=202,
        response=api.ReplayStarted,
        examples=("replay_started.json",),
        errors=(
            (403, ("error_not_demo_stage.json",)),
            (409, ("error_replay_already_running.json",)),
            (429, ("error_rate_limited.json",)),
        ),
        description="Resets the demo stage's tables and runs the simulator with `AI_MODE=cache`.",
    ),
    Op(
        "get",
        "/replay/{replay_id}",
        "getReplay",
        "replay",
        "Replay progress and invariants",
        params=(P_REPLAY,),
        response=api.ReplayStatus,
        examples=("replay_status_running.json", "replay_status_done.json"),
        errors=((404, ("error_not_found.json",)),),
    ),
]

TAGS = [
    ("system", "Health, identity, uploads"),
    ("items", "Give warmth: photo check, item codes, chain of custody"),
    ("needs", "Needs posted by shelters and outreach orgs"),
    ("sites", "Shelters, collection points and the stock ledger"),
    ("food", "Wedding food: offers, safe-until, FSSAI record"),
    ("reports", "Street reports, DUSIB hand-off, follow-up"),
    ("tasks", "Volunteer tasks: claim, pick up, deliver (409 on conflicts)"),
    ("volunteers", "Volunteer position and shift"),
    ("console", "Coordinator map and metrics"),
    ("replay", "Public replay of a cold night"),
]

DESCRIPTION = """\
REST API of the Garmahat core. **Generated** from `garmahat_contracts` by `scripts/build_openapi.py`; do not edit.

Conventions:
- JSON bodies, snake_case fields. Every time is UTC ISO-8601 (`2026-12-17T17:30:00Z`); show IST in the UI.
- Errors are always `{"error": {"code": "<SNAKE_CASE>", "message": "...", "details": {...}?}}`.
  A 409 on a task action adds `current` (the task as stored now).
- Every POST accepts an `Idempotency-Key` header (8-128 chars). A retry with the same key and body returns the
  stored response (header `Idempotent-Replayed: true`); the same key with a different body gives 422
  IDEMPOTENCY_KEY_REUSED. Keys live 24 h. Clients must keep the key stable across retries of one action.
- An invalid body or query gives 422 VALIDATION_ERROR (`details.fields`).
- Authentication: Cognito JWT in `Authorization: Bearer <token>`. Operations with no security requirement are public.
  `x-roles` lists the Cognito groups allowed.
- Mocks: `npx @stoplight/prism-cli mock contracts/openapi.yaml` serves the fixture examples
  (pick one with `Prefer: example=<name>`).
"""


def shared_components() -> dict[str, Any]:
    def err_resp(desc: str, fixture: str) -> dict[str, Any]:
        return {
            "description": desc,
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                    "examples": {fixture.removesuffix(".json"): {"value": fixtures.load_raw(fixture)}},
                }
            },
        }

    return {
        "parameters": {
            "IdempotencyKey": {
                "name": "Idempotency-Key",
                "in": "header",
                "required": False,
                "description": "Same key on every retry of the same action. Strongly recommended for all POSTs.",
                "schema": {"type": "string", "minLength": 8, "maxLength": 128},
            }
        },
        "responses": {
            "Unauthorized": err_resp("Missing or invalid token (UNAUTHORIZED).", "error_unauthorized.json"),
            "Forbidden": err_resp("Role not allowed (FORBIDDEN, NOT_VETTED).", "error_forbidden.json"),
            "RateLimited": err_resp(
                "Throttled by API Gateway or a per-device limit (RATE_LIMITED).", "error_rate_limited.json"
            ),
            "ServerError": err_resp(
                "Unexpected error (INTERNAL). Never contains a stack trace.", "error_internal.json"
            ),
        },
        "securitySchemes": {
            "cognito": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
                "description": "Cognito user pool id token. Groups: citizen, org, volunteer, coordinator, admin.",
            }
        },
    }


def schema_ref(model: type[BaseModel]) -> dict[str, Any]:
    return {"$ref": f"#/components/schemas/{model.__name__}"}


def examples_obj(names: tuple[str, ...]) -> dict[str, Any]:
    return {n.removesuffix(".json"): {"value": fixtures.load_raw(n)} for n in names}


def error_response(names: tuple[str, ...]) -> dict[str, Any]:
    codes = dict.fromkeys(fixtures.load_raw(n)["error"]["code"] for n in names)
    return {
        "description": ", ".join(codes),
        "content": {
            "application/json": {
                "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                "examples": examples_obj(names),
            }
        },
    }


def build_operation(op: Op) -> dict[str, Any]:
    out: dict[str, Any] = {
        "operationId": op.op_id,
        "tags": [op.tag],
        "summary": op.summary,
    }
    if op.description:
        out["description"] = op.description
    out["security"] = [{"cognito": []}] if op.roles else []
    out["x-roles"] = list(op.roles) if op.roles else ["public"]

    params: list[dict[str, Any]] = [
        {"name": p.name, "in": p.where, "required": p.required, "description": p.description, "schema": p.schema}
        for p in op.params
    ]
    if op.method == "post":
        params.append({"$ref": "#/components/parameters/IdempotencyKey"})
    if params:
        out["parameters"] = params

    if isinstance(op.body, Multipart):
        out["requestBody"] = {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {"type": "object", "properties": op.body.fields, "required": list(op.body.required)}
                }
            },
        }
    elif op.body is not None:
        content: dict[str, Any] = {"schema": schema_ref(op.body)}
        if op.body_examples:
            content["examples"] = examples_obj(op.body_examples)
        out["requestBody"] = {"required": True, "content": {"application/json": content}}

    responses: dict[str, Any] = {}
    ok: dict[str, Any] = {"description": "OK"}
    if op.status == 302:
        ok = {
            "description": "Found: redirect to a signed S3 URL.",
            "headers": {"Location": {"description": "Signed URL (5 minutes).", "schema": {"type": "string"}}},
        }
    if op.response == "csv":
        ok["content"] = {
            "text/csv": {
                "schema": {"type": "string"},
                "example": "donor,recipient,date,items,quantity,time\n"
                "dnr_02,Shelter 02 · Jangpura (fixture),2026-12-18,dal makhani; jeera rice; roti,80,01:58\n",
            }
        }
    elif op.response is not None:
        schema = (
            {"type": "array", "items": schema_ref(op.response.model)}
            if isinstance(op.response, ListOf)
            else schema_ref(op.response)
        )
        media: dict[str, Any] = {"schema": schema}
        if op.examples:
            media["examples"] = examples_obj(op.examples)
        ok["content"] = {"application/json": media}
    if op.method == "post":
        ok["headers"] = {
            "Idempotent-Replayed": {
                "description": "`true` when this is a stored response for a repeated Idempotency-Key.",
                "schema": {"type": "string", "enum": ["true"]},
            }
        }
    responses[str(op.status)] = ok

    if op.roles:
        responses["401"] = {"$ref": "#/components/responses/Unauthorized"}
        responses["403"] = {"$ref": "#/components/responses/Forbidden"}
    custom_422: tuple[str, ...] = ()
    for status, names in op.errors:
        if status == 422:
            custom_422 = names
            continue
        responses[str(status)] = error_response(names)
    # 422: request validation first (Prism serves the first example for an invalid request),
    # then business-rule errors, then a reused Idempotency-Key.
    names_422 = (
        *(("error_validation.json",) if (op.body is not None or op.params) else ()),
        *custom_422,
        *(("error_idempotency_key_reused.json",) if op.method == "post" else ()),
    )
    if names_422:
        responses["422"] = error_response(names_422)
    if op.conflict:
        responses["409"] = {
            "description": (
                "ALREADY_CLAIMED, VERSION_CONFLICT, INVALID_TRANSITION or KIT_EMPTY. `current` is the stored task."
            ),
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ConflictResponse"},
                    "examples": examples_obj(
                        (
                            "error_conflict_already_claimed.json",
                            "error_conflict_invalid_transition.json",
                            "error_conflict_kit_empty.json",
                        )
                    ),
                }
            },
        }
    if "429" not in responses:
        responses["429"] = {"$ref": "#/components/responses/RateLimited"}
    responses["500"] = {"$ref": "#/components/responses/ServerError"}
    out["responses"] = dict(sorted(responses.items()))
    return out


def component_schemas() -> dict[str, Any]:
    request_models: set[type[BaseModel]] = set()
    response_models: set[type[BaseModel]] = {errors.ErrorResponse, errors.ConflictResponse, events.Event}
    for op in OPERATIONS:
        if isinstance(op.body, type):
            request_models.add(op.body)
        if isinstance(op.response, ListOf):
            response_models.add(op.response.model)
        elif isinstance(op.response, type):
            response_models.add(op.response)
    # Event payloads are documented so TS gets a type for each.
    payloads = {m for _, m in events.EVENT_SCHEMA.values()}
    response_models |= payloads
    # AI Lambda I/O travels Lambda-to-Lambda, not over REST, but TS and docs benefit from the types.
    lambda_models: set[type[BaseModel]] = {
        ai.ItemCheckRequest,
        ai.ItemCheckResult,
        ai.TriageRequest,
        ai.TriageResponse,
        ai.BlurRequest,
        ai.BlurResponse,
        ai.DedupRequest,
        ai.DedupResponse,
        ai.VoiceFoodRequest,
        ai.TtsRequest,
        ai.TtsResponse,
        ai.ReportRequest,
        ai.ReportText,
        models.Reroute,
        models.Org,
    }
    response_models |= lambda_models

    overlap = request_models & response_models
    if overlap:
        raise SystemExit(f"models used as both request and response: {sorted(m.__name__ for m in overlap)}")

    entries: list[tuple[type[BaseModel], Literal["validation", "serialization"]]] = [
        *((m, "validation") for m in sorted(request_models, key=lambda m: m.__name__)),
        *((m, "serialization") for m in sorted(response_models, key=lambda m: m.__name__)),
    ]
    _, top = models_json_schema(entries, ref_template="#/components/schemas/{model}")
    defs: dict[str, Any] = top.get("$defs", {})
    bad = [name for name in defs if name.endswith(("-Input", "-Output"))]
    if bad:
        raise SystemExit(
            f"schemas differ between request and response use: {bad}. Split the model (see NeedLineInput)."
        )
    return dict(sorted(defs.items()))


def _manifest_model(name: str) -> Any:
    return fixtures.MANIFEST[name]


def check_examples_match_models() -> None:
    """Every example attached to an operation must be a fixture of that operation's model."""
    problems: list[str] = []
    for op in OPERATIONS:
        for name in op.body_examples:
            if _manifest_model(name) is not op.body:
                problems.append(f"{op.op_id}: request example {name} is not a {op.body}")
        for name in op.examples:
            if _manifest_model(name) != op.response:
                problems.append(f"{op.op_id}: response example {name} is not a {op.response}")
        for _, names in op.errors:
            problems += [
                f"{op.op_id}: {n} is not an ErrorResponse"
                for n in names
                if _manifest_model(n) is not errors.ErrorResponse
            ]
    if problems:
        raise SystemExit("\n".join(problems))


def build_spec() -> dict[str, Any]:
    check_examples_match_models()
    paths: dict[str, dict[str, Any]] = {}
    for op in OPERATIONS:
        paths.setdefault(op.path, {})[op.method] = build_operation(op)
    components = shared_components()
    components["schemas"] = component_schemas()
    return {
        "openapi": "3.1.0",
        "info": {"title": "Garmahat API", "version": __version__, "description": DESCRIPTION},
        "servers": [
            {
                "url": "https://{api_id}.execute-api.ap-southeast-2.amazonaws.com/{stage}",
                "variables": {
                    "api_id": {"default": "replace-me", "description": "From the garmahat-core stack output ApiId."},
                    "stage": {"default": "dev", "enum": ["dev", "int", "demo"]},
                },
            },
            {"url": "http://localhost:4010", "description": "Prism mock"},
        ],
        "tags": [{"name": n, "description": d} for n, d in TAGS],
        "paths": paths,
        "components": components,
    }


def build_constants_ts() -> str:
    def enum_union(name: str, enum: type[Any]) -> str:
        values = [e.value for e in enum]
        return f"export const {name} = {json.dumps(values)} as const;\n"

    lines = [
        "// GENERATED by contracts/scripts/build_openapi.py from garmahat_contracts.rules. Do not edit.\n",
        "\n",
        f"export const CLAIM_WAIT_SECONDS = {rules.CLAIM_WAIT_SECONDS};\n",
        f"export const MAX_CANDIDATES = {rules.MAX_CANDIDATES};\n",
        f"export const DEDUP_RADIUS_M = {rules.DEDUP_RADIUS_M};\n",
        f"export const DEDUP_WINDOW_MINUTES = {rules.DEDUP_WINDOW_MINUTES};\n",
        f"export const FOOD_MARGIN_MINUTES = {rules.FOOD_MARGIN_MINUTES};\n",
        f"export const COLD_NIGHT_THRESHOLD_C = {rules.COLD_NIGHT_THRESHOLD_C};\n",
        f"export const FOLLOWUP_AFTER_MINUTES = {rules.FOLLOWUP_AFTER_MINUTES};\n",
        f"export const REPLAY_SPEED = {rules.REPLAY_SPEED};\n",
        f"export const MAX_UPLOAD_BYTES = {rules.MAX_UPLOAD_BYTES};\n",
        f"export const IMAGE_CONTENT_TYPES = {json.dumps(list(rules.IMAGE_CONTENT_TYPES))} as const;\n",
        f"export const AUDIO_CONTENT_TYPES = {json.dumps(list(rules.AUDIO_CONTENT_TYPES))} as const;\n",
        f'export const DUSIB_HELPLINE = "{rules.DUSIB_HELPLINE}";\n',
        f'export const DUSIB_WHATSAPP = "{rules.DUSIB_WHATSAPP}";\n',
        f'export const CHILDLINE = "{rules.CHILDLINE}";\n',
        f'export const POLICE = "{rules.POLICE}";\n',
        f'export const AMBULANCE = "{rules.AMBULANCE}";\n',
        "\n",
        enum_union("TASK_STATUSES", enums.TaskStatus),
        "export type TaskStatus = (typeof TASK_STATUSES)[number];\n",
        enum_union("EVENT_TYPES", events.EventType),
        "export type EventType = (typeof EVENT_TYPES)[number];\n",
        enum_union("ERROR_CODES", errors.ErrorCode),
        "export type ErrorCode = (typeof ERROR_CODES)[number];\n",
        "\n",
        "/** Allowed task status transitions; the server returns 409 for anything else. */\n",
        "export const TASK_TRANSITIONS: Record<TaskStatus, readonly TaskStatus[]> = {\n",
    ]
    for status, targets in rules.TASK_TRANSITIONS.items():
        lines.append(f"  {status.value}: {json.dumps(sorted(t.value for t in targets))},\n")
    lines.append("};\n\n")
    lines.append(
        "/** Which task statuses each action is allowed from, and the status it leads to (null = unchanged). */\n"
    )
    lines.append("export const TASK_ACTIONS = {\n")
    for action, (sources, target) in rules.TASK_ACTION_EFFECT.items():
        to = json.dumps(target.value if target else None)
        lines.append(f"  {action.value}: {{ from: {json.dumps(sorted(s.value for s in sources))}, to: {to} }},\n")
    lines.append("} as const;\n\n")
    lines.append("/** HTTP status for each error code. */\n")
    lines.append("export const ERROR_STATUS: Record<ErrorCode, number> = {\n")
    for code, http_status in errors.ERROR_STATUS.items():
        lines.append(f"  {code.value}: {http_status},\n")
    lines.append("};\n")
    return "".join(lines)


class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_presenter)


def render_openapi() -> str:
    header = "# GENERATED by contracts/scripts/build_openapi.py from garmahat_contracts. Do not edit by hand.\n"
    body = yaml.dump(build_spec(), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=120)
    return header + body


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if generated files are out of date")
    args = parser.parse_args()
    outputs = {OPENAPI_PATH: render_openapi(), CONSTANTS_PATH: build_constants_ts()}
    stale = [p for p, text in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    if args.check:
        if stale:
            print("stale generated files (run `make gen`):", *[str(p.relative_to(ROOT)) for p in stale], sep="\n  ")
            return 1
        print("generated files are up to date")
        return 0
    for path, text in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print("wrote", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
