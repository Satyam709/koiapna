"""#13: AI_MODE=cache makes no live AI call, and replays on other nights still get what the AI saw.

Every test goes through the Lambda handlers. ``live`` collects each Gemini, Transcribe or Polly call, so
"no AI call" is ``live == []``.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterable
from datetime import datetime, timedelta
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from garmahat_contracts import fixtures
from garmahat_contracts.ai import DedupResponse, FoodLotDraft, ReportText, TtsRequest
from garmahat_contracts.enums import DedupVerdict

from garmahat_ai import embeddings, handlers, llm
from garmahat_ai.dedup import CaseRef
from garmahat_ai.voice import VoiceError, extract_food

IST = ZoneInfo("Asia/Kolkata")
FIRST_NIGHT = datetime(2026, 12, 19, 23, 10, tzinfo=IST)
VOICE_REQ = fixtures.load_raw("ai_voice_food_request.json")
REPORT_REQ = fixtures.load_raw("ai_report_request.json")
PERSON, OTHER = "media/blurred/person.jpg", "media/blurred/other.jpg"


class S3:
    """Buckets in memory. A missing object raises, like the real one."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        return {"Body": io.BytesIO(self.objects[Bucket, Key])}

    def head_object(self, Bucket: str, Key: str) -> None:
        self.objects[Bucket, Key]

    def put_object(self, Bucket: str, Key: str, Body: bytes, **_: Any) -> None:
        self.objects[Bucket, Key] = Body

    def cached(self) -> dict[str, Any]:
        return {key: json.loads(body) for (bucket, key), body in self.objects.items() if bucket == "cache"}


class Transcribe:
    def __init__(self, s3: S3, live: list[str]) -> None:
        self.s3, self.live = s3, live

    def start_transcription_job(self, **kw: Any) -> None:
        self.live.append("transcribe")
        body = {"results": {"transcripts": [{"transcript": "do degh dal makhani, 200 roti, 9 baje bana"}]}}
        self.s3.put_object(kw["OutputBucketName"], kw["OutputKey"], json.dumps(body).encode())

    def get_transcription_job(self, **_: Any) -> dict[str, Any]:
        return {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED"}}


class Polly:
    def __init__(self, live: list[str]) -> None:
        self.live = live

    def synthesize_speech(self, **_: Any) -> dict[str, Any]:
        self.live.append("polly")
        return {"AudioStream": io.BytesIO(b"mp3")}


class S3Vectors:
    def __init__(self) -> None:
        self.data: dict[str, list[float]] = {}

    def create_index(self, **_: Any) -> None: ...

    def put_vectors(self, **kw: Any) -> None:
        self.data |= {v["key"]: v["data"]["float32"] for v in kw["vectors"]}

    def get_vectors(self, **kw: Any) -> dict[str, Any]:
        return {"vectors": [{"key": k, "data": {"float32": self.data[k]}} for k in kw["keys"] if k in self.data]}


@pytest.fixture
def live() -> list[str]:
    return []


@pytest.fixture
def s3() -> S3:
    store = S3()
    store.objects["media", PERSON] = b"person"
    store.objects["media", OTHER] = b"other"
    return store


@pytest.fixture
def cases() -> list[CaseRef]:
    return []


@pytest.fixture(autouse=True)
def stage(monkeypatch: pytest.MonkeyPatch, s3: S3, live: list[str], cases: list[CaseRef]) -> None:
    env = {"AI_PROVIDER": "gemini", "EMBED_PROVIDER": "gemini", "GEMINI_API_KEY": "k", "RAW_BUCKET": "raw",
           "MEDIA_BUCKET": "media", "CACHE_BUCKET": "cache", "VECTOR_BUCKET": "vec", "TABLE_CASES": "cases",
           "AWS_DEFAULT_REGION": "ap-southeast-2"}  # fmt: skip
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    clients = {"s3": s3, "transcribe": Transcribe(s3, live), "polly": Polly(live), "s3vectors": S3Vectors()}
    monkeypatch.setattr(handlers, "_client", lambda name: clients[name])

    class Cases:
        def __init__(self, _table: Any) -> None: ...

        def open_cases_near(self, lat: float, lng: float, since: datetime) -> Iterable[CaseRef]:
            return list(cases)

    monkeypatch.setattr(handlers, "DynamoCases", Cases)

    def gemini(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
        live.append("gemini")
        if "embedContent" in url:  # a different vector per call: reusing the saved one is visible in the score
            n = live.count("gemini")
            return 200, json.dumps({"embedding": {"values": [1.0, n / 10] + [0.0] * 766}}).encode()
        answer = {"person_count": 1, "posture": "lying", "covering": "none", "clothing": [], "belongings": [],
                  "surroundings": "pavement", "text_en": "A calm night.", "text_hi": "शांत रात।"}  # fmt: skip
        return 200, json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}).encode()

    monkeypatch.setattr(llm, "_urllib_post", gemini)
    monkeypatch.setattr(embeddings, "_urllib_post", gemini)


def mode(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("AI_MODE", value)


def report_person(cases: list[CaseRef], case_id: str, at: datetime, photo: str) -> DedupResponse:
    """One street report, the way core sends it: a new case id and the current time."""
    event = {"case_id": case_id, "blurred_key": photo, "lat": 28.6, "lng": 77.2, "at": at.isoformat()}
    answer = DedupResponse.model_validate(handlers.dedup(event, None))
    cases.append(CaseRef(case_id, 28.6, 77.2, at, photo))
    return answer


def night(cases: list[CaseRef], start: datetime, run: str) -> DedupResponse:
    """Two people next to each other, then a repeat report of the first. Returns the repeat's answer."""
    cases.clear()
    report_person(cases, f"cas_{run}1", start, PERSON)
    report_person(cases, f"cas_{run}2", start + timedelta(minutes=1), OTHER)
    return report_person(cases, f"cas_{run}3", start + timedelta(minutes=2), PERSON)


# --------------------------------------------------------------------------- dedup
def test_dedup_replayed_on_another_night_matches_this_runs_case_without_ai(
    monkeypatch: pytest.MonkeyPatch, live: list[str], cases: list[CaseRef]
) -> None:
    mode(monkeypatch, "record")
    recorded = night(cases, FIRST_NIGHT, "a")
    assert live  # the AI was really asked
    live.clear()

    mode(monkeypatch, "cache")
    replayed = night(cases, FIRST_NIGHT + timedelta(days=4), "b")
    assert live == []
    assert (recorded.match_case_id, replayed.match_case_id) == ("cas_a1", "cas_b1")
    assert replayed.similarity == recorded.similarity == 1.0  # from the photos, not from distance alone


def test_dedup_saves_the_photos_vector_and_nothing_about_the_case(
    monkeypatch: pytest.MonkeyPatch, s3: S3, cases: list[CaseRef]
) -> None:
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "a")
    saved = s3.cached()
    assert len(saved) == 2  # one per distinct photo, not per report
    assert all(key.startswith("embed/") and set(entry) == {"vector", "provider"} for key, entry in saved.items())


def test_dedup_recording_again_asks_the_ai_nothing_new(
    monkeypatch: pytest.MonkeyPatch, live: list[str], cases: list[CaseRef]
) -> None:
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "a")
    live.clear()
    night(cases, FIRST_NIGHT + timedelta(hours=1), "b")
    assert live == []


def test_dedup_vectors_of_another_embedding_provider_are_not_reused(
    monkeypatch: pytest.MonkeyPatch, live: list[str], cases: list[CaseRef]
) -> None:
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "a")
    live.clear()
    mode(monkeypatch, "cache")
    monkeypatch.setenv("EMBED_PROVIDER", "titan")
    real_client = handlers._client
    monkeypatch.setattr(handlers, "_client", lambda n: object() if n == "bedrock-runtime" else real_client(n))
    assert night(cases, FIRST_NIGHT, "b").similarity == 0.0
    assert live == []


@pytest.mark.parametrize("entry", [b"{not json", b"[]", b'{"vector": "x"}', b'{"provider": "gemini"}'])
def test_dedup_damaged_entry_counts_as_a_miss(
    monkeypatch: pytest.MonkeyPatch, s3: S3, live: list[str], cases: list[CaseRef], entry: bytes
) -> None:
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "a")
    for bucket, key in list(s3.objects):
        if bucket == "cache":
            s3.objects[bucket, key] = entry
    live.clear()
    mode(monkeypatch, "cache")
    assert night(cases, FIRST_NIGHT, "b").verdict is DedupVerdict.possible
    assert live == []
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "c")
    assert live  # recording repairs it


def test_dedup_without_a_saved_vector_uses_distance_only(
    monkeypatch: pytest.MonkeyPatch, live: list[str], cases: list[CaseRef]
) -> None:
    mode(monkeypatch, "cache")
    answer = night(cases, FIRST_NIGHT, "a")
    assert answer.verdict is DedupVerdict.possible and answer.similarity == 0.0
    assert live == []


# --------------------------------------------------------------------------- voice
def hear(monkeypatch: pytest.MonkeyPatch, now: datetime) -> FoodLotDraft:
    monkeypatch.setattr(handlers, "extract_food", partial(extract_food, now=now))
    return FoodLotDraft.model_validate(handlers.voice_food(VOICE_REQ, None))


def test_voice_replayed_days_later_has_a_fresh_cooking_time(
    monkeypatch: pytest.MonkeyPatch, s3: S3, live: list[str]
) -> None:
    mode(monkeypatch, "record")
    recorded = hear(monkeypatch, FIRST_NIGHT)
    assert "transcribe" in live
    assert list(s3.cached().values()) == [{"transcript": recorded.transcript}]
    live.clear()

    mode(monkeypatch, "cache")
    replayed = hear(monkeypatch, FIRST_NIGHT + timedelta(days=4))
    assert live == []
    assert replayed.transcript == recorded.transcript and replayed.dishes == ["dal makhani", "roti"]
    assert recorded.cooked_at == datetime(2026, 12, 19, 21, 0, tzinfo=IST)
    assert replayed.cooked_at == datetime(2026, 12, 23, 21, 0, tzinfo=IST)  # not four days old


def test_voice_recording_again_does_not_transcribe_again(monkeypatch: pytest.MonkeyPatch, live: list[str]) -> None:
    mode(monkeypatch, "record")
    hear(monkeypatch, FIRST_NIGHT)
    hear(monkeypatch, FIRST_NIGHT)
    assert live.count("transcribe") == 1


def test_voice_without_a_saved_transcript_gives_the_typed_form(
    monkeypatch: pytest.MonkeyPatch, live: list[str]
) -> None:
    mode(monkeypatch, "cache")
    draft = hear(monkeypatch, FIRST_NIGHT)
    assert draft.draft_id == "drf_01" and draft.dishes == [] and len(draft.missing) == 5
    assert live == []


# --------------------------------------------------------------------------- tts
def test_tts_plays_saved_speech_but_never_makes_new_speech(monkeypatch: pytest.MonkeyPatch, live: list[str]) -> None:
    mode(monkeypatch, "record")
    recorded = handlers.tts(TtsRequest(text_hi="नमस्ते").model_dump(), None)
    assert live == ["polly"]
    live.clear()
    mode(monkeypatch, "cache")
    assert handlers.tts({"text_hi": "नमस्ते"}, None) == recorded
    with pytest.raises(VoiceError) as err:  # core then sends the text message without audio
        handlers.tts({"text_hi": "कुछ और"}, None)
    assert err.value.code == "NOT_CACHED"
    assert live == []


# --------------------------------------------------------------------------- morning report
def test_report_uses_the_saved_text_for_the_same_numbers(monkeypatch: pytest.MonkeyPatch, live: list[str]) -> None:
    mode(monkeypatch, "record")
    recorded = ReportText.model_validate(handlers.report(REPORT_REQ, None))
    assert recorded.used_template is False and live
    live.clear()
    mode(monkeypatch, "cache")
    assert ReportText.model_validate(handlers.report(REPORT_REQ, None)) == recorded
    assert live == []


def test_report_without_a_saved_text_uses_the_template(monkeypatch: pytest.MonkeyPatch, live: list[str]) -> None:
    mode(monkeypatch, "cache")
    assert ReportText.model_validate(handlers.report(REPORT_REQ, None)).used_template is True
    assert live == []


# --------------------------------------------------------------------------- modes
def test_answers_made_while_the_ai_was_down_are_never_saved(
    monkeypatch: pytest.MonkeyPatch, s3: S3, cases: list[CaseRef]
) -> None:
    def busy(*_: Any) -> tuple[int, bytes]:
        return 429, b"{}"

    monkeypatch.setattr(llm, "_urllib_post", busy)
    monkeypatch.setattr(embeddings, "_urllib_post", busy)
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "a")
    assert handlers.report(REPORT_REQ, None)["used_template"] is True
    assert s3.cached() == {}


def test_a_failed_save_does_not_fail_the_call(
    monkeypatch: pytest.MonkeyPatch, s3: S3, live: list[str], cases: list[CaseRef]
) -> None:
    real = s3.put_object

    def denied(Bucket: str, Key: str, Body: bytes, **kw: Any) -> None:
        if Bucket == "cache":
            raise PermissionError("AccessDenied")
        real(Bucket, Key, Body, **kw)

    monkeypatch.setattr(s3, "put_object", denied)
    mode(monkeypatch, "record")
    assert night(cases, FIRST_NIGHT, "a").similarity > 0
    assert hear(monkeypatch, FIRST_NIGHT).dishes == ["dal makhani", "roti"]


def test_live_mode_saves_nothing_and_ignores_the_cache(
    monkeypatch: pytest.MonkeyPatch, s3: S3, live: list[str], cases: list[CaseRef]
) -> None:
    mode(monkeypatch, "record")
    night(cases, FIRST_NIGHT, "a")
    before = s3.cached()
    live.clear()
    mode(monkeypatch, "live")
    night(cases, FIRST_NIGHT, "b")
    assert "gemini" in live  # asked again, although both photos are saved
    hear(monkeypatch, FIRST_NIGHT)
    assert s3.cached() == before


def test_no_model_is_reachable_in_cache_mode(monkeypatch: pytest.MonkeyPatch, live: list[str]) -> None:
    mode(monkeypatch, "cache")
    assert llm.provider() == "rules"  # also what the coordinator assistant asks
    with pytest.raises(llm.LlmUnavailable):
        llm.gemini_json(system="s", user="u", schema={"type": "object"})
    with pytest.raises(embeddings.EmbeddingUnavailable):
        embeddings.embed_image(b"photo")
    monkeypatch.setenv("EMBED_PROVIDER", "titan")
    with pytest.raises(embeddings.EmbeddingUnavailable, match="AI_MODE=cache"):
        embeddings.embed_image(b"photo", bedrock_client=object())
    assert live == []
