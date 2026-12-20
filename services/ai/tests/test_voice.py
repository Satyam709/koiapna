from __future__ import annotations

import io
import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from garmahat_contracts import fixtures
from garmahat_contracts.ai import FoodLotDraft
from garmahat_contracts.enums import Storage

from garmahat_ai import handlers
from garmahat_ai.food_parser import parse_food, tokenize
from garmahat_ai.voice import VoiceError, empty_draft, extract_food, speak_hi, transcribe_hi

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 19, 23, 10, tzinfo=IST)


@pytest.fixture(autouse=True)
def rules_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "rules")
    for name in ("GEMINI_API_KEY", "GEMINI_API_KEY_PARAM", "AI_MODE"):
        monkeypatch.delenv(name, raising=False)


# --------------------------------------------------------------------------- the plan's test, on the contract fixture
def test_extract_food_matches_the_contract_fixture() -> None:
    expected = FoodLotDraft.model_validate(fixtures.load_raw("food_lot_draft.json"))
    # the fixture was cooked at 21:00 IST on 17 Dec; we speak an hour later
    now = datetime(2026, 12, 17, 22, 0, tzinfo=IST)
    got = extract_food(expected.transcript, draft_id=expected.draft_id, now=now)
    assert got == expected


def test_extract_food_from_fixture_transcript() -> None:
    d = extract_food("do degh dal makhani, 200 roti, 9 baje bana", draft_id="drf_01", now=NOW)
    assert d.dishes == ["dal makhani", "roti"]
    assert d.portions is not None and d.portions >= 200
    assert d.cooked_at == datetime(2026, 12, 19, 21, 0, tzinfo=IST)
    assert d.to_confirm is True
    assert d.missing == ["storage"]


# ---------------------------------------------------------------- parser cases, incl. live Transcribe output
def test_real_transcribe_output_from_our_account() -> None:
    # Transcribe hi-IN on 19 Dec misheard "देग" as "दी".
    p = parse_food("दो दी दाल मखनी और 200 रोटी, 9:00 बनी है ।", NOW)
    assert p.dishes == ["dal makhani", "roti"] and p.portions == 200 and p.veg is True


def test_misheard_degh_counts_only_between_number_and_dish() -> None:
    p = parse_food("तीन देख छोले और पूरी, दो घंटे पहले बनी शुद्ध शाकाहारी ।", NOW)
    assert p.portions == 150 and p.dishes == ["chole", "puri"]
    assert parse_food("देख लो भैया, रोटी है", NOW).portions is None


def test_small_bare_count_is_left_blank_not_guessed() -> None:
    p = parse_food("3 chole", NOW)
    assert p.portions is None and "portions" in p.unclear_fields()


def test_devanagari_numbers_and_people_count() -> None:
    p = parse_food("दो सौ लोगों का खाना है, पनीर बटर मसाला, जीरा राइस, नौ बजे बना, गरम है", NOW)
    assert p.portions == 200 and not p.portions_estimated
    assert p.dishes == ["paneer butter masala", "jeera rice"]
    assert p.storage is Storage.hot_held


def test_dedh_sau_and_relative_time() -> None:
    p = parse_food("डेढ़ सौ प्लेट चिकन बिरयानी, दो घंटे पहले बनी", NOW)
    assert p.portions == 150 and p.veg is False
    assert p.cooked_at == datetime(2026, 12, 19, 21, 10, tzinfo=IST)


def test_morning_and_after_midnight() -> None:
    after_midnight = datetime(2026, 12, 20, 0, 40, tzinfo=IST)
    assert parse_food("11 baje bana rajma", after_midnight).cooked_at == datetime(2026, 12, 19, 23, 0, tzinfo=IST)
    assert parse_food("subah 9 baje bana", NOW).cooked_at == datetime(2026, 12, 19, 9, 0, tzinfo=IST)


def test_nothing_is_guessed() -> None:
    d = extract_food("haan ji bhaiya khana bach gaya hai", draft_id="drf_02", now=NOW)
    assert d.dishes == [] and d.portions is None and d.cooked_at is None
    assert d.missing == ["dishes", "portions", "veg", "cooked_at", "storage"]


def test_tokenizer_drops_danda() -> None:
    assert tokenize("बनी है।") == ["बनी", "है"]


def test_empty_draft_is_valid() -> None:
    d = empty_draft("drf_09")
    assert d.to_confirm and d.missing == ["dishes", "portions", "veg", "cooked_at", "storage"]


# --------------------------------------------------------------------------- Transcribe and Polly with fakes
class FakeTranscribe:
    def __init__(self, states: list[str], s3: FakeS3 | None = None, text: str = "") -> None:
        self.states, self.s3, self.text, self.started = states, s3, text, None

    def start_transcription_job(self, **kw: Any) -> None:
        self.started = kw
        if self.s3 is not None:
            body = {"results": {"transcripts": [{"transcript": self.text}]}}
            self.s3.objects[kw["OutputKey"]] = json.dumps(body).encode()

    def get_transcription_job(self, **kw: Any) -> dict[str, Any]:
        return {"TranscriptionJob": {"TranscriptionJobStatus": self.states.pop(0), "FailureReason": "bad"}}


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise KeyError(Key)
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kw: Any) -> None:
        self.objects[Key] = Body

    def head_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise KeyError(Key)
        return {}


def test_transcribe_hi_reads_the_job_output() -> None:
    s3 = FakeS3()
    tr = FakeTranscribe(["IN_PROGRESS", "COMPLETED"], s3, "दो सौ रोटी")
    text = transcribe_hi("raw/voice/abc.webm", bucket="raw", transcribe=tr, s3=s3, sleep=lambda _: None)
    assert text == "दो सौ रोटी"
    assert tr.started is not None
    assert tr.started["LanguageCode"] == "hi-IN" and tr.started["MediaFormat"] == "webm"
    assert tr.started["OutputKey"].startswith("raw/transcripts/")  # deleted with the raw bucket's lifecycle


@pytest.mark.parametrize(
    ("key", "states", "code"), [("a.exe", [], "UNSUPPORTED_AUDIO"), ("a.mp3", ["FAILED"], "TRANSCRIBE_FAILED")]
)
def test_transcribe_errors(key: str, states: list[str], code: str) -> None:
    with pytest.raises(VoiceError) as err:
        transcribe_hi(key, bucket="b", transcribe=FakeTranscribe(states), s3=FakeS3())
    assert err.value.code == code


def test_transcribe_timeout() -> None:
    with pytest.raises(VoiceError) as err:
        transcribe_hi("v.mp3", bucket="b", transcribe=FakeTranscribe(["IN_PROGRESS"] * 5), s3=FakeS3(),
                      timeout_s=0, sleep=lambda _: None)  # fmt: skip
    assert err.value.code == "TRANSCRIBE_TIMEOUT"


class FakePolly:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def synthesize_speech(self, **kw: Any) -> dict[str, Any]:
        self.calls.append(kw)
        return {"AudioStream": io.BytesIO(b"ID3fake-mp3")}


def test_tts_returns_mp3_key_in_media_and_caches() -> None:
    polly, s3 = FakePolly(), FakeS3()
    k1 = speak_hi("नया काम: 30 कंबल", bucket="media", polly=polly, s3=s3)
    k2 = speak_hi("नया काम: 30 कंबल", bucket="media", polly=polly, s3=s3)
    assert k1 == k2 and k1.startswith("media/tts/") and k1.endswith(".mp3")
    assert len(polly.calls) == 1 and polly.calls[0]["VoiceId"] == "Kajal" and polly.calls[0]["Engine"] == "neural"


# --------------------------------------------------------------------------- handlers (contract in, contract out)
@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    s3 = FakeS3()
    clients: dict[str, Any] = {"s3": s3, "polly": FakePolly()}
    monkeypatch.setattr(handlers, "_client", lambda name: clients[name])
    monkeypatch.setenv("RAW_BUCKET", "raw")
    monkeypatch.setenv("MEDIA_BUCKET", "media")
    return clients


def test_voice_handler_contract(fakes: dict[str, Any]) -> None:
    fakes["transcribe"] = FakeTranscribe(["COMPLETED"], fakes["s3"], "do sau roti, 9 baje bana")
    out = handlers.voice_food(fixtures.load_raw("ai_voice_food_request.json"), None)
    draft = FoodLotDraft.model_validate(out)
    assert draft.draft_id == "drf_01"  # taken from the audio key
    assert draft.dishes == ["roti"] and draft.portions == 200 and draft.to_confirm


def test_voice_handler_unreadable_audio_gives_the_typed_form(fakes: dict[str, Any]) -> None:
    fakes["transcribe"] = FakeTranscribe(["FAILED"])
    draft = FoodLotDraft.model_validate(handlers.voice_food({"audio_key": "raw/voice/x.webm"}, None))
    assert draft.dishes == [] and len(draft.missing) == 5 and draft.draft_id.startswith("drf_")


def test_voice_handler_bad_request_raises(fakes: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        handlers.voice_food({}, None)


def test_tts_handler_contract(fakes: dict[str, Any]) -> None:
    out = handlers.tts(fixtures.load_raw("ai_tts_request.json"), None)
    assert out["audio_key"].startswith("media/tts/")


def test_cache_mode_uses_the_saved_transcript(fakes: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from garmahat_contracts.ai import VoiceFoodRequest, ai_cache_key

    monkeypatch.setenv("AI_MODE", "cache")
    monkeypatch.setenv("CACHE_BUCKET", "cache")
    req = fixtures.load_raw("ai_voice_food_request.json")
    cached = {"transcript": fixtures.load_raw("food_lot_draft.json")["transcript"]}
    fakes["s3"].objects[f"{ai_cache_key('voice_food', VoiceFoodRequest.model_validate(req))}.json"] = json.dumps(
        cached
    ).encode()
    draft = handlers.voice_food(req, None)  # no Transcribe call: there is no fake for it
    assert draft["transcript"] == cached["transcript"] and draft["dishes"] == ["dal makhani", "roti"]
