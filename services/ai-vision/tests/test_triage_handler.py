from __future__ import annotations

import json
from typing import Any

import pytest
from botocore.stub import ANY, Stubber
from garmahat_contracts.models import TriageResult

import handlers._common as common
from garmahat_vision import bedrock, blur
from handlers.triage import handler
from tests.conftest import PERSON_AT_RISK, Forbidden, blank, converse_response, get_object_response, photo, stubbed

RAW_KEY = "raw/report-123.jpg"
EVENT = {"image_key": RAW_KEY, "lat": 28.5672, "lng": 77.21, "at": "2026-12-19T19:30:00Z", "temp_c": 4.0, "wind_kmh": 8}
FACE = {"BoundingBox": {"Left": 0.3, "Top": 0.3, "Width": 0.2, "Height": 0.2}, "Confidence": 99.0}


@pytest.fixture
def stubs(monkeypatch: pytest.MonkeyPatch) -> dict[str, Stubber]:
    out = {}
    for name, module, service in [
        ("s3", common, "s3"),
        ("bedrock", bedrock, "bedrock-runtime"),
        ("rek", blur, "rekognition"),
    ]:
        client, stub = stubbed(service)
        monkeypatch.setattr(module, "_s3" if name == "s3" else "_client", client)
        stub.activate()
        out[name] = stub
    return out


def test_only_blurred_key_leaves_and_risk_scored(stubs: dict[str, Stubber]) -> None:
    stubs["s3"].add_response("get_object", get_object_response(photo()), {"Bucket": "raw-bucket", "Key": RAW_KEY})
    stubs["rek"].add_response("detect_faces", {"FaceDetails": [FACE]})
    stubs["s3"].add_response(
        "put_object", {}, {"Bucket": "media-bucket", "Key": ANY, "Body": ANY, "ContentType": "image/jpeg"}
    )
    stubs["bedrock"].add_response("converse", converse_response(PERSON_AT_RISK))
    out = handler(EVENT)
    for s in stubs.values():
        s.assert_no_pending_responses()
    assert out["blurred_key"].startswith("media/blurred/")
    assert RAW_KEY not in json.dumps(out)
    t = TriageResult.model_validate(out["triage"])
    # 4 °C (+3), 01:00 IST (+1), no covering (+3), lying (+2)
    assert (t.score, t.risk, t.needs_review) == (9, "HIGH", False)
    assert any("01:00 IST" in r for r in t.reasons)


def test_rekognition_down_stores_nothing_and_needs_review(stubs: dict[str, Stubber]) -> None:
    stubs["s3"].add_response("get_object", get_object_response(photo()))
    stubs["rek"].add_client_error("detect_faces", service_error_code="InternalServerError", http_status_code=500)
    stubs["bedrock"].add_response("converse", converse_response(PERSON_AT_RISK))
    out = handler(EVENT)
    stubs["s3"].assert_no_pending_responses()  # no put_object happened (none was stubbed)
    assert out["blurred_key"] is None
    assert out["triage"]["needs_review"] is True
    assert out["triage"]["risk"] == "HIGH"


def test_bedrock_down_still_triages_on_weather(stubs: dict[str, Stubber]) -> None:
    stubs["s3"].add_response("get_object", get_object_response(photo()))
    stubs["rek"].add_response("detect_faces", {"FaceDetails": []})
    stubs["s3"].add_response("put_object", {})
    stubs["bedrock"].add_client_error("converse", service_error_code="ThrottlingException", http_status_code=429)
    out = handler(EVENT)
    assert out["triage"]["facts"] is None
    assert out["triage"]["needs_review"] is True
    assert out["triage"]["score"] == 3 + 1


def test_child_escalates_through_handler(stubs: dict[str, Stubber]) -> None:
    stubs["s3"].add_response("get_object", get_object_response(photo()))
    stubs["rek"].add_response("detect_faces", {"FaceDetails": [FACE]})
    stubs["s3"].add_response("put_object", {})
    stubs["bedrock"].add_response(
        "converse", converse_response({**PERSON_AT_RISK, "apparent_age_group": "child", "covering": "blanket"})
    )
    out = handler({**EVENT, "temp_c": 15, "at": "2026-12-19T09:00:00Z"})
    assert out["triage"]["risk"] == "HIGH"
    assert out["triage"]["escalate_child"] is True


def test_blank_photo_no_ai_calls(stubs: dict[str, Stubber], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    monkeypatch.setattr(blur, "_client", Forbidden("rekognition"))
    stubs["s3"].add_response("get_object", get_object_response(blank()))
    out = handler(EVENT)
    assert out["blurred_key"] is None
    assert out["triage"]["needs_review"] is True


@pytest.mark.parametrize(
    "event",
    [
        {},
        {**EVENT, "temp_c": "cold"},
        {**EVENT, "at": "yesterday"},
        {**EVENT, "lat": 123.0},
        {k: v for k, v in EVENT.items() if k != "wind_kmh"},
    ],
)
def test_bad_request(event: dict[str, Any]) -> None:
    assert handler(event)["error"]["code"] == "BAD_REQUEST"


def test_not_an_image(stubs: dict[str, Stubber]) -> None:
    stubs["s3"].add_response("get_object", get_object_response(b"<html>"))
    assert handler(EVENT)["error"]["code"] == "NOT_AN_IMAGE"


def test_time_without_offset_refused_as_the_contract_says() -> None:
    assert handler({**EVENT, "at": "2026-12-19T19:30:00"})["error"]["code"] == "BAD_REQUEST"  # UtcDateTime is aware


@pytest.mark.parametrize(
    "event",
    [
        {**EVENT, "temp_c": float("nan")},
        {**EVENT, "temp_c": "inf"},
        {**EVENT, "wind_kmh": -3},
        {**EVENT, "image_key": ""},
    ],
)
def test_non_finite_or_impossible_numbers_refused(event: dict[str, Any]) -> None:
    assert handler(event)["error"]["code"] == "BAD_REQUEST"


def test_offset_time_converted_to_ist(stubs: dict[str, Stubber]) -> None:
    stubs["s3"].add_response("get_object", get_object_response(blank()))
    out = handler({**EVENT, "at": "2026-12-20T03:15:00+05:30"})  # already IST: 03:00 hour
    assert any("03:00 IST" in r for r in out["triage"]["reasons"])
