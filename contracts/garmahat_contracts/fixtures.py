"""Canonical fixtures: one JSON file per example, each mapped to its model.

``FakeAiClient``, MSW handlers, Prism (via the OpenAPI examples) and every
test load these exact files. Ids match the seed data (``sit_shelter_01``,
``sit_cp_01``, ``org_01``, ``vol_01``...), so code written against fixtures
runs unchanged on the real seed.

Add a fixture: drop the JSON into ``contracts/fixtures/`` and add a line to
``MANIFEST``. ``pytest contracts/`` fails for an unlisted or invalid file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, TypeAdapter

from . import ai, api, errors, events, models

FIXTURES_DIR: Final = Path(__file__).resolve().parent.parent / "fixtures"


@dataclass(frozen=True)
class ListOf:
    """A fixture that is a JSON array of ``model``."""

    model: type[BaseModel]

    @property
    def adapter(self) -> TypeAdapter[list[Any]]:
        return TypeAdapter(list[self.model])  # type: ignore[name-defined]


def _list(model: type[BaseModel]) -> ListOf:
    return ListOf(model)


# file name -> model (or ListOf(model) for arrays)
MANIFEST: Final[dict[str, type[BaseModel] | ListOf]] = {
    # reference data (same ids as data/seed)
    "orgs.json": _list(models.Org),
    "sites.json": _list(models.Site),
    "volunteers.json": _list(models.Volunteer),
    "stock.json": _list(models.StockLine),
    # system
    "health.json": api.Health,
    "me_volunteer.json": api.Me,
    "me_coordinator.json": api.Me,
    "upload_proof.json": api.UploadResponse,
    # items
    "item_check_accept.json": api.ItemCheckResponse,
    "item_check_wash_first.json": api.ItemCheckResponse,
    "item_check_reject.json": api.ItemCheckResponse,
    "item_check_needs_review.json": api.ItemCheckResponse,
    "create_item_request_drop_off.json": api.CreateItemRequest,
    "create_item_request_pickup.json": api.CreateItemRequest,
    "item_checked.json": models.Item,
    "item_received.json": models.Item,
    "item_delivered.json": models.Item,
    "scan_request_received.json": api.ScanRequest,
    "item_tracking.json": api.ItemTracking,
    # needs
    "needs_summary.json": api.NeedsSummary,
    "needs.json": _list(models.Need),
    "need_items.json": models.Need,
    "need_items_cut.json": models.Need,
    "create_need_request.json": api.CreateNeedRequest,
    "patch_need_request.json": api.PatchNeedRequest,
    # food
    "create_food_offer_request.json": api.CreateFoodOfferRequest,
    "food_lot_open.json": models.FoodLot,
    "food_lot_expired.json": models.FoodLot,
    "food_lot_draft.json": ai.FoodLotDraft,
    # street reports
    "report_response_high.json": api.ReportResponse,
    "report_response_child.json": api.ReportResponse,
    "cases.json": _list(models.Case),
    "case_possible_duplicate.json": models.Case,
    "followup_request.json": api.FollowupRequest,
    "case_review_request.json": api.CaseReviewRequest,
    # tasks
    "tasks.json": _list(models.Task),
    "task_offered.json": models.Task,
    "task_claimed.json": models.Task,
    "task_delivered_outreach.json": models.Task,
    "task_action_claim.json": api.TaskActionRequest,
    "task_action_deliver_outreach.json": api.TaskActionRequest,
    "assign_request.json": api.AssignRequest,
    "cancel_request.json": api.CancelRequest,
    "receipt_request.json": api.ReceiptRequest,
    "volunteer_patch.json": api.VolunteerPatch,
    "reroute.json": models.Reroute,
    # console
    "map_state.json": api.MapState,
    "night_metrics.json": models.NightMetrics,
    "replay_start_request.json": api.ReplayStartRequest,
    "replay_started.json": api.ReplayStarted,
    "replay_status_running.json": api.ReplayStatus,
    "replay_status_done.json": api.ReplayStatus,
    "events_night.json": _list(events.Event),
    # AI Lambdas (inputs and outputs)
    "ai_item_check_request.json": ai.ItemCheckRequest,
    "ai_item_check_accept.json": ai.ItemCheckResult,
    "ai_item_check_wash_first.json": ai.ItemCheckResult,
    "ai_item_check_reject.json": ai.ItemCheckResult,
    "ai_item_check_needs_review.json": ai.ItemCheckResult,
    "ai_triage_request.json": ai.TriageRequest,
    "ai_triage_high.json": ai.TriageResponse,
    "ai_triage_medium.json": ai.TriageResponse,
    "ai_triage_low.json": ai.TriageResponse,
    "ai_triage_child.json": ai.TriageResponse,
    "ai_triage_needs_review.json": ai.TriageResponse,
    "ai_blur_request.json": ai.BlurRequest,
    "ai_blur_response.json": ai.BlurResponse,
    "ai_dedup_request.json": ai.DedupRequest,
    "ai_dedup_merge.json": ai.DedupResponse,
    "ai_dedup_possible.json": ai.DedupResponse,
    "ai_dedup_none.json": ai.DedupResponse,
    "ai_voice_food_request.json": ai.VoiceFoodRequest,
    "ai_tts_request.json": ai.TtsRequest,
    "ai_tts_response.json": ai.TtsResponse,
    "ai_report_request.json": ai.ReportRequest,
    "ai_report_text.json": ai.ReportText,
    # errors
    "error_validation.json": errors.ErrorResponse,
    "error_not_found.json": errors.ErrorResponse,
    "error_unauthorized.json": errors.ErrorResponse,
    "error_forbidden.json": errors.ErrorResponse,
    "error_internal.json": errors.ErrorResponse,
    "error_payload_too_large.json": errors.ErrorResponse,
    "error_unsupported_media_type.json": errors.ErrorResponse,
    "error_idempotency_key_reused.json": errors.ErrorResponse,
    "error_too_late.json": errors.ErrorResponse,
    "error_checklist_required.json": errors.ErrorResponse,
    "error_item_rejected.json": errors.ErrorResponse,
    "error_rate_limited.json": errors.ErrorResponse,
    "error_not_demo_stage.json": errors.ErrorResponse,
    "error_replay_already_running.json": errors.ErrorResponse,
    "error_invalid_scan.json": errors.ErrorResponse,
    "error_conflict_already_claimed.json": errors.ConflictResponse,
    "error_conflict_invalid_transition.json": errors.ConflictResponse,
    "error_conflict_kit_empty.json": errors.ConflictResponse,
}


def fixture_path(name: str) -> Path:
    return FIXTURES_DIR / name


def load_raw(name: str) -> Any:
    """The fixture's JSON as plain Python data."""
    with fixture_path(name).open(encoding="utf-8") as fh:
        return json.load(fh)


def load[M: BaseModel](name: str, model: type[M]) -> M:
    """The fixture parsed into ``model``, e.g. ``load("task_offered.json", Task)``."""
    return model.model_validate(load_raw(name))


def validate(name: str) -> Any:
    """Validate a fixture against its manifest entry and return the parsed value."""
    target = MANIFEST[name]
    data = load_raw(name)
    if isinstance(target, ListOf):
        return target.adapter.validate_python(data)
    return target.model_validate(data)


def dump(name: str, value: Any) -> Any:
    """Serialise a value parsed by :func:`validate` back to JSON-ready data."""
    target = MANIFEST[name]
    if isinstance(target, ListOf):
        return target.adapter.dump_python(value, mode="json")
    return value.model_dump(mode="json")
