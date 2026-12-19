from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from garmahat_contracts.ai import (
    BlurRequest,
    BlurResponse,
    ItemCheckRequest,
    ItemCheckResult,
    TriageResponse,
    ai_cache_key,
)

import handlers._common as common
from garmahat_vision import bedrock, blur, cache
from handlers.blur import handler as blur_handler
from handlers.item_check import handler as item_handler
from handlers.triage import handler as triage_handler
from tests.conftest import ITEM_GOOD, PERSON_AT_RISK, Forbidden, converse_response, get_object_response, photo, stubbed

TRIAGE_EVENT: dict[str, Any] = {
    "image_key": "raw/r.jpg",
    "lat": 28.6,
    "lng": 77.2,
    "at": "2026-12-19T20:00:00Z",
    "temp_c": 4,
    "wind_kmh": 5,
}
REQ = ItemCheckRequest(image_key="raw/i.jpg")


def test_keys_are_the_team_contracts(tmp_path: Path) -> None:
    cache.save("item_check", REQ, {"v": 1})
    assert (tmp_path / "ai_cache" / f"{ai_cache_key('item_check', REQ)}.json").exists()
    assert cache.load("item_check", REQ) == {"v": 1}


def test_miss_and_corrupt_entry_are_none(tmp_path: Path) -> None:
    assert cache.load("item_check", REQ) is None
    p = tmp_path / "ai_cache" / f"{ai_cache_key('item_check', REQ)}.json"
    p.parent.mkdir(parents=True)
    p.write_text("{not json", encoding="utf-8")
    assert cache.load("item_check", REQ) is None


def test_unknown_kind_rejected() -> None:
    with pytest.raises(ValueError, match="unknown cache kind"):
        cache.save("../etc", REQ, {})


def test_bad_mode_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_MODE", "sometimes")
    with pytest.raises(ValueError, match="AI_MODE"):
        cache.mode()


def test_s3_backend_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    client, stub = stubbed("s3")
    monkeypatch.setattr(cache, "_s3", client)
    monkeypatch.setenv("CACHE_BUCKET", "cache-bucket")
    key = f"{ai_cache_key('item_check', REQ)}.json"  # bucket root, like Venkatesh's Lambdas read it
    stub.add_response(
        "put_object",
        {},
        {"Bucket": "cache-bucket", "Key": key, "Body": b'{\n "v": 1\n}', "ContentType": "application/json"},
    )
    stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    stub.add_client_error("get_object", service_error_code="AccessDenied", http_status_code=403)
    with stub:
        cache.save("item_check", REQ, {"v": 1})
        assert cache.load("item_check", REQ) is None  # a miss
        with pytest.raises(Exception, match="AccessDenied"):  # a deployment problem is loud, not a miss
            cache.load("item_check", REQ)


def test_replay_in_cache_mode_makes_zero_ai_calls_and_reads_no_photo(monkeypatch: pytest.MonkeyPatch) -> None:
    """AI-6 acceptance: record once with live AI, then replay with every AI client forbidden.
    The raw uploads expire after a day, so the replay must not read them either."""
    item_img, person_img = photo(), photo()  # random noise: two different photos
    s3c, s3 = stubbed("s3")
    bc, bed = stubbed("bedrock-runtime")
    rc, rek = stubbed("rekognition")
    monkeypatch.setattr(common, "_s3", s3c)
    monkeypatch.setattr(bedrock, "_client", bc)
    monkeypatch.setattr(blur, "_client", rc)

    monkeypatch.setenv("AI_MODE", "record")
    s3.add_response("get_object", get_object_response(item_img))
    bed.add_response("converse", converse_response(ITEM_GOOD))
    s3.add_response("get_object", get_object_response(person_img))
    rek.add_response("detect_faces", {"FaceDetails": []})
    s3.add_response("put_object", {})
    bed.add_response("converse", converse_response(PERSON_AT_RISK))
    s3.add_response("get_object", get_object_response(person_img))
    rek.add_response("detect_faces", {"FaceDetails": []})
    s3.add_response("put_object", {})
    with s3, bed, rek:
        recorded_item = item_handler({"image_key": "raw/i.jpg"})
        recorded_triage = triage_handler(TRIAGE_EVENT)
        recorded_blur = blur_handler({"image_key": "raw/p.jpg"})

    monkeypatch.setenv("AI_MODE", "cache")
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    monkeypatch.setattr(blur, "_client", Forbidden("rekognition"))
    monkeypatch.setattr(common, "_s3", Forbidden("s3"))
    assert item_handler({"image_key": "raw/i.jpg"}) == recorded_item
    assert triage_handler(TRIAGE_EVENT) == recorded_triage
    assert blur_handler({"image_key": "raw/p.jpg"}) == recorded_blur
    ItemCheckResult.model_validate(recorded_item)
    TriageResponse.model_validate(recorded_triage)
    BlurResponse.model_validate(recorded_blur)


def test_cache_miss_in_replay_falls_back_without_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """A replay input nobody recorded: the item needs review, the report is scored on weather, nothing is stored."""
    monkeypatch.setenv("AI_MODE", "cache")
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    monkeypatch.setattr(blur, "_client", Forbidden("rekognition"))
    monkeypatch.setattr(common, "_s3", Forbidden("s3"))
    item = item_handler({"image_key": "raw/new.jpg"})
    report = triage_handler({**TRIAGE_EVENT, "image_key": "raw/new2.jpg"})
    assert item["facts"] is None
    assert item["decision"]["decision"] == "needs_review"
    assert report["blurred_key"] is None
    assert report["faces_blurred"] == 0
    assert report["triage"]["needs_review"] is True
    assert report["triage"]["score"] == 3 + 1  # 4 °C and 01:30 IST
    with pytest.raises(blur.BlurUnavailable):  # BlurResponse can't say "not stored": core falls back
        blur_handler({"image_key": "raw/new3.jpg"})


def test_corrupt_cache_entry_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_MODE", "cache")
    monkeypatch.setattr(common, "_s3", Forbidden("s3"))
    cache.save("item_check", REQ, {"facts": {"item_type": "sofa"}})
    cache.save("triage", {"image_key": TRIAGE_EVENT["image_key"]}, [1, 2])
    cache.save("blur", BlurRequest(image_key="raw/p.jpg"), {"blurred_key": None})
    item = item_handler({"image_key": "raw/i.jpg"})
    report = triage_handler(TRIAGE_EVENT)
    assert item["decision"]["decision"] == "needs_review"
    assert report["blurred_key"] is None
    assert "photo not stored" in report["triage"]["reasons"]
    with pytest.raises(blur.BlurUnavailable):
        blur_handler({"image_key": "raw/p.jpg"})


def test_fallback_answers_are_not_recorded(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AI_MODE", "record")
    bc, bed = stubbed("bedrock-runtime")
    rc, rek = stubbed("rekognition")
    s3c, s3 = stubbed("s3")
    monkeypatch.setattr(common, "_s3", s3c)
    monkeypatch.setattr(bedrock, "_client", bc)
    monkeypatch.setattr(blur, "_client", rc)
    s3.add_response("get_object", get_object_response(photo()))
    bed.add_client_error("converse", "ThrottlingException")
    s3.add_response("get_object", get_object_response(photo()))
    rek.add_client_error("detect_faces", "ThrottlingException")
    bed.add_response("converse", converse_response(PERSON_AT_RISK))
    with s3, bed, rek:
        assert item_handler({"image_key": "raw/i.jpg"})["decision"]["decision"] == "needs_review"
        assert triage_handler(TRIAGE_EVENT)["blurred_key"] is None
    assert not list((tmp_path / "ai_cache").rglob("*.json"))


def test_live_mode_writes_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bc, bed = stubbed("bedrock-runtime")
    s3c, s3 = stubbed("s3")
    monkeypatch.setattr(common, "_s3", s3c)
    monkeypatch.setattr(bedrock, "_client", bc)
    s3.add_response("get_object", get_object_response(photo()))
    bed.add_response("converse", converse_response(ITEM_GOOD))
    with s3, bed:
        item_handler({"image_key": "raw/i.jpg"})
    assert not (tmp_path / "ai_cache").exists()


def _record_all(monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """One live run in record mode: item check, triage and blur each call the (stubbed) AI once."""
    s3c, s3 = stubbed("s3")
    bc, bed = stubbed("bedrock-runtime")
    rc, rek = stubbed("rekognition")
    monkeypatch.setattr(common, "_s3", s3c)
    monkeypatch.setattr(bedrock, "_client", bc)
    monkeypatch.setattr(blur, "_client", rc)
    monkeypatch.setenv("AI_MODE", "record")
    person = photo()
    s3.add_response("get_object", get_object_response(photo()))
    bed.add_response("converse", converse_response(ITEM_GOOD))
    s3.add_response("get_object", get_object_response(person))
    rek.add_response("detect_faces", {"FaceDetails": []})
    s3.add_response("put_object", {})
    bed.add_response("converse", converse_response(PERSON_AT_RISK))
    s3.add_response("get_object", get_object_response(person))
    rek.add_response("detect_faces", {"FaceDetails": []})
    s3.add_response("put_object", {})
    with s3, bed, rek:
        item = item_handler({"image_key": "raw/i.jpg"})
        return item, triage_handler(TRIAGE_EVENT), blur_handler({"image_key": "raw/p.jpg"})


def _forbid_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    monkeypatch.setattr(blur, "_client", Forbidden("rekognition"))
    monkeypatch.setattr(common, "_s3", Forbidden("s3"))


def test_replay_on_another_night_reuses_what_the_ai_saw_and_rescores(monkeypatch: pytest.MonkeyPatch) -> None:
    """#13: the replay runs days later, with core's new time and weather. The photo facts and blurred photo
    come from the cache; the risk score is worked out for the new hour and weather."""
    _, recorded, _ = _record_all(monkeypatch)
    monkeypatch.setenv("AI_MODE", "cache")
    _forbid_everything(monkeypatch)
    later = {**TRIAGE_EVENT, "at": "2026-12-23T10:30:00Z", "temp_c": 15, "wind_kmh": 20, "lat": 28.7}  # 16:00 IST
    replay = TriageResponse.model_validate(triage_handler(later))
    first = TriageResponse.model_validate(recorded)
    assert replay.blurred_key == first.blurred_key
    assert replay.faces_blurred == first.faces_blurred
    assert replay.triage.facts == first.triage.facts
    assert replay.triage.score != first.triage.score  # fresh: another hour and warmer, windier weather


def test_record_mode_uses_a_saved_answer_without_calling_the_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """#13: record again after a partial run: photos already saved are not sent to the AI a second time."""
    item, report, proof = _record_all(monkeypatch)
    _forbid_everything(monkeypatch)  # still AI_MODE=record
    assert item_handler({"image_key": "raw/i.jpg"}) == item
    assert triage_handler({**TRIAGE_EVENT, "at": "2026-12-20T02:00:00Z"})["blurred_key"] == report["blurred_key"]
    assert blur_handler({"image_key": "raw/p.jpg"}) == proof


def test_only_what_the_ai_saw_is_saved_for_triage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _record_all(monkeypatch)
    saved = cache.load("triage", {"image_key": TRIAGE_EVENT["image_key"]})
    assert set(saved) == {"blurred_key", "faces_blurred", "facts"}  # no score, reasons, time or weather
