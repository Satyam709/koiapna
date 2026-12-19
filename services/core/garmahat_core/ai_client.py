"""Core's only door to the AI Lambdas: one method per Lambda.

``AI_MODE=fake`` serves ``contracts/fixtures``; anything else invokes the real
Lambdas (which themselves honour ``AI_MODE=cache`` for the replay). Every
failure becomes :class:`AiUnavailable`, and every caller has a fallback:
an AI outage must never block intake.
"""

from __future__ import annotations

import json
from typing import Protocol

from garmahat_contracts import fixtures
from garmahat_contracts.ai import (
    LAMBDA_NAMES,
    BlurRequest,
    BlurResponse,
    DedupRequest,
    DedupResponse,
    FoodLotDraft,
    ItemCheckRequest,
    ItemCheckResult,
    ReportRequest,
    ReportText,
    TriageRequest,
    TriageResponse,
    TtsRequest,
    TtsResponse,
    VoiceFoodRequest,
)
from garmahat_contracts.models import NightMetrics
from pydantic import BaseModel

from . import config
from .notify import logger


class AiUnavailable(Exception):
    """The AI Lambda failed, timed out, or returned something off-contract."""


class AiClient(Protocol):
    def item_check(self, image_key: str) -> ItemCheckResult: ...
    def triage(self, request: TriageRequest) -> TriageResponse: ...
    def blur(self, image_key: str) -> BlurResponse: ...
    def dedup(self, request: DedupRequest) -> DedupResponse: ...
    def voice_food(self, audio_key: str) -> FoodLotDraft: ...
    def tts(self, text_hi: str) -> str: ...
    def report(self, metrics: NightMetrics) -> ReportText: ...


# API Gateway gives up at 29 s, so one request's AI calls must fit well inside that.
TIMEOUTS = {
    "item_check": 15.0,
    "triage": 15.0,
    "blur": 12.0,
    "dedup": 6.0,
    "voice_food": 25.0,
    "tts": 8.0,
    "report": 60.0,
}


class LambdaAiClient:
    def __init__(self, stage: str | None = None) -> None:
        self._stage = stage or config.stage()

    def _call[R: BaseModel](self, kind: str, request: BaseModel, response: type[R]) -> R:
        name = f"{LAMBDA_NAMES[kind]}-{self._stage}"
        try:
            result = config.client("lambda", read_timeout=TIMEOUTS[kind], retries=0).invoke(
                FunctionName=name, Payload=request.model_dump_json().encode()
            )
            payload = result["Payload"].read()
            if result.get("FunctionError"):
                raise AiUnavailable(f"{name} raised {result['FunctionError']}")
            return response.model_validate(json.loads(payload))
        except AiUnavailable:
            logger.exception("ai call failed", extra={"ai": kind})
            raise
        except Exception as exc:
            logger.exception("ai call failed", extra={"ai": kind})
            raise AiUnavailable(f"{name}: {type(exc).__name__}") from exc

    def item_check(self, image_key: str) -> ItemCheckResult:
        return self._call("item_check", ItemCheckRequest(image_key=image_key), ItemCheckResult)

    def triage(self, request: TriageRequest) -> TriageResponse:
        return self._call("triage", request, TriageResponse)

    def blur(self, image_key: str) -> BlurResponse:
        return self._call("blur", BlurRequest(image_key=image_key), BlurResponse)

    def dedup(self, request: DedupRequest) -> DedupResponse:
        return self._call("dedup", request, DedupResponse)

    def voice_food(self, audio_key: str) -> FoodLotDraft:
        return self._call("voice_food", VoiceFoodRequest(audio_key=audio_key), FoodLotDraft)

    def tts(self, text_hi: str) -> str:
        return self._call("tts", TtsRequest(text_hi=text_hi), TtsResponse).audio_key

    def report(self, metrics: NightMetrics) -> ReportText:
        return self._call("report", ReportRequest(metrics=metrics), ReportText)


class FakeAiClient:
    """Serves the shared fixtures. Override an answer, or make a call fail, per test::

    FakeAiClient(triage="ai_triage_child.json", failing={"dedup"})
    """

    def __init__(self, failing: set[str] | None = None, **answers: str) -> None:
        self.failing = failing or set()
        self.answers = {
            "item_check": "ai_item_check_accept.json",
            "triage": "ai_triage_high.json",
            "blur": "ai_blur_response.json",
            "dedup": "ai_dedup_none.json",
            "voice_food": "food_lot_draft.json",
            "tts": "ai_tts_response.json",
            "report": "ai_report_text.json",
            **answers,
        }
        self.calls: list[str] = []

    def _answer[R: BaseModel](self, kind: str, response: type[R]) -> R:
        self.calls.append(kind)
        if kind in self.failing:
            raise AiUnavailable(f"fake {kind} timeout")
        return fixtures.load(self.answers[kind], response)

    def item_check(self, image_key: str) -> ItemCheckResult:
        return self._answer("item_check", ItemCheckResult)

    def triage(self, request: TriageRequest) -> TriageResponse:
        return self._answer("triage", TriageResponse)

    def blur(self, image_key: str) -> BlurResponse:
        return self._answer("blur", BlurResponse)

    def dedup(self, request: DedupRequest) -> DedupResponse:
        return self._answer("dedup", DedupResponse)

    def voice_food(self, audio_key: str) -> FoodLotDraft:
        return self._answer("voice_food", FoodLotDraft)

    def tts(self, text_hi: str) -> str:
        return self._answer("tts", TtsResponse).audio_key

    def report(self, metrics: NightMetrics) -> ReportText:
        return self._answer("report", ReportText)


def from_env() -> AiClient:
    return FakeAiClient() if config.env("AI_MODE", "live") == "fake" else LambdaAiClient()
