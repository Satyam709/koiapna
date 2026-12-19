from __future__ import annotations

import base64
import io
import json
import urllib.error
from typing import Any

import pytest
from garmahat_contracts.models import ItemFacts, TriageResult
from PIL import Image

import handlers._common as common
from garmahat_vision import bedrock, blur, gemini
from garmahat_vision.item_check import assess_item
from handlers.triage import handler as triage_handler
from tests.conftest import ITEM_GOOD, PERSON_AT_RISK, Forbidden, get_object_response, photo, stubbed


def answer(obj: Any) -> dict[str, Any]:
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]}


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO())  # type: ignore[arg-type]


class FakeGemini:
    """Replaces gemini._post: pops queued replies (an exception is raised) and records each request.
    Face-box requests take from `face_replies`, so triage's two concurrent calls get the right answers."""

    def __init__(self) -> None:
        self.replies: list[Any] = []
        self.face_replies: list[Any] = []
        self.requests: list[dict[str, Any]] = []

    def queue(self, *replies: Any) -> None:
        self.replies.extend(replies)

    def __call__(self, url: str, body: bytes, key: str, timeout: float) -> Any:
        self.requests.append({"url": url, "body": json.loads(body), "key": key, "timeout": timeout})
        is_faces = json.loads(body)["contents"][0]["parts"][1]["text"] == gemini.FACES_PROMPT
        r = (self.face_replies if is_faces and self.face_replies else self.replies).pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeGemini:
    """Gemini provider on, Bedrock and Rekognition forbidden."""
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "key-a, key-b")
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    monkeypatch.setattr(blur, "_client", Forbidden("rekognition"))
    f = FakeGemini()
    monkeypatch.setattr(gemini, "_post", f)
    return f


def test_facts_from_gemini_with_schema_and_small_upload(fake: FakeGemini) -> None:
    fake.queue(answer(ITEM_GOOD))
    assert assess_item(photo(3000, 2000)) == ItemFacts(**ITEM_GOOD)
    (req,) = fake.requests
    assert req["url"].endswith("/models/gemini-3.5-flash-lite:generateContent")
    cfg = req["body"]["generationConfig"]
    assert cfg["responseJsonSchema"]["$defs"]["Condition"]["enum"] == [
        "new",
        "good",
        "worn",
        "torn",
    ]  # the contract's own schema
    sent = Image.open(io.BytesIO(base64.b64decode(req["body"]["contents"][0]["parts"][0]["inline_data"]["data"])))
    assert max(sent.size) <= gemini.UPLOAD_EDGE


def test_rate_limited_key_moves_to_next(fake: FakeGemini) -> None:
    fake.queue(http_error(429), answer(ITEM_GOOD))
    assert assess_item(photo()) == ItemFacts(**ITEM_GOOD)
    assert [r["key"] for r in fake.requests] == ["key-a", "key-b"]


@pytest.mark.parametrize(
    "replies",
    [
        [http_error(429), http_error(429)],  # every key rate limited
        [http_error(500), http_error(503)],  # busy on both keys
        [TimeoutError()],
        [urllib.error.URLError("dns")],
        [{"candidates": []}],  # blocked by a safety filter
        [{"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}],
        [answer({**ITEM_GOOD, "condition": "shredded"})],  # outside the contract
    ],
)
def test_any_failure_gives_none(fake: FakeGemini, replies: list[Any]) -> None:
    fake.queue(*replies)
    assert assess_item(photo()) is None


def test_no_key_gives_none(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", " ")
    assert assess_item(photo()) is None
    assert fake.requests == []


def test_face_boxes_converted_from_ymin_xmin_order(fake: FakeGemini) -> None:
    fake.queue(answer([{"box_2d": [100, 200, 300, 500]}, {"box_2d": [-5, 950, 400, 1012]}]))
    faces = gemini.FaceDetector().detect_faces(Image={"Bytes": photo()})["FaceDetails"]
    assert faces[0]["BoundingBox"] == pytest.approx({"Left": 0.2, "Top": 0.1, "Width": 0.3, "Height": 0.2})
    assert faces[1]["BoundingBox"] == pytest.approx({"Left": 0.95, "Top": 0.0, "Width": 0.05, "Height": 0.4})  # clamped
    assert len(faces) == 2


@pytest.mark.parametrize(
    "bad",
    [
        {"faces": []},
        [{"box_2d": [1, 2, 3]}],
        [{"box": [1, 2, 3, 4]}],
        ["face"],
        [{"box_2d": [120, 300, 380, 620]}, {"box_2d": [140, 1310, 410, 1720]}],  # pixels, not 0-1000
        [{"box_2d": [0, 0, 1, 1]}],  # a 0-1 answer rounded to integers
        [{"box_2d": [10, 10, 10, 50]}],  # zero height
    ],
)
def test_unusable_face_answer_means_cannot_blur(fake: FakeGemini, bad: Any) -> None:
    fake.queue(answer(bad))
    with pytest.raises(blur.BlurUnavailable):
        blur.blur_faces(photo())


def test_triage_end_to_end_on_gemini(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    s3c, s3 = stubbed("s3")
    monkeypatch.setattr(common, "_s3", s3c)
    s3.add_response("get_object", get_object_response(photo()))
    s3.add_response("put_object", {})
    fake.face_replies.append(answer([{"box_2d": [300, 300, 500, 500]}]))
    fake.queue(answer(PERSON_AT_RISK))
    with s3:
        out = triage_handler(
            {
                "image_key": "raw/r.jpg",
                "lat": 28.6,
                "lng": 77.2,
                "at": "2026-12-19T20:00:00Z",
                "temp_c": 4,
                "wind_kmh": 5,
            }
        )
    t = TriageResult.model_validate(out["triage"])
    assert out["blurred_key"].startswith("media/blurred/")
    assert (t.risk, t.needs_review) == ("HIGH", False)
    assert len(fake.requests) == 2  # one call for faces, one for facts
    assert out["faces_blurred"] == 1


def test_triage_gemini_faces_down_stores_nothing(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    s3c, s3 = stubbed("s3")
    monkeypatch.setattr(common, "_s3", s3c)
    s3.add_response("get_object", get_object_response(photo()))
    fake.face_replies.extend([http_error(503), http_error(503)])
    fake.queue(answer(PERSON_AT_RISK))
    with s3:
        out = triage_handler(
            {
                "image_key": "raw/r.jpg",
                "lat": 28.6,
                "lng": 77.2,
                "at": "2026-12-19T20:00:00Z",
                "temp_c": 4,
                "wind_kmh": 5,
            }
        )
        s3.assert_no_pending_responses()  # no put_object
    assert out["blurred_key"] is None
    assert out["triage"]["needs_review"] is True


def test_unknown_provider_is_a_loud_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openai")
    with pytest.raises(ValueError, match="AI_PROVIDER"):
        assess_item(photo())


def test_key_without_model_access_moves_to_next(fake: FakeGemini) -> None:
    fake.queue(http_error(404), answer(ITEM_GOOD))
    assert assess_item(photo()) == ItemFacts(**ITEM_GOOD)


def test_time_budget_shared_across_keys(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 0.0, 8.5])  # deadline set at 0; key-a sent at 0 s; by key-b only 0.5 s is left

    monkeypatch.setattr(gemini.time, "monotonic", lambda: next(clock))
    fake.queue(http_error(429))
    with pytest.raises(gemini.GeminiUnavailable, match="out of time"):
        gemini.generate_json(photo(), "p", {})
    assert [r["timeout"] for r in fake.requests] == [gemini.BUDGET_S]


def test_blurred_photo_put_failure_is_not_a_500(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    s3c, s3 = stubbed("s3")
    monkeypatch.setattr(common, "_s3", s3c)
    s3.add_response("get_object", get_object_response(photo()))
    s3.add_client_error("put_object", "SlowDown")
    fake.face_replies.append(answer([]))
    fake.queue(answer(PERSON_AT_RISK))
    with s3:
        out = triage_handler(
            {
                "image_key": "raw/r.jpg",
                "lat": 28.6,
                "lng": 77.2,
                "at": "2026-12-19T20:00:00Z",
                "temp_c": 4,
                "wind_kmh": 5,
            }
        )
    assert out["blurred_key"] is None
    assert out["triage"]["needs_review"] is True
    assert "photo not stored" in out["triage"]["reasons"]


def test_key_read_once_from_ssm_when_not_in_env(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY_PARAM", "/garmahat/gemini_api_key")
    monkeypatch.setattr(gemini, "_ssm_keys", None)
    ssm, stub = stubbed("ssm")
    stub.add_response(
        "get_parameter",
        {"Parameter": {"Value": "ssm-key"}},
        {"Name": "/garmahat/gemini_api_key", "WithDecryption": True},
    )
    monkeypatch.setattr(gemini.boto3, "client", lambda *a, **k: ssm)
    fake.queue(answer(ITEM_GOOD), answer(ITEM_GOOD))
    with stub:
        assess_item(photo())
        assess_item(photo())  # second call: no second SSM read (none stubbed)
    assert [r["key"] for r in fake.requests] == ["ssm-key", "ssm-key"]


def test_ssm_failure_gives_none_and_is_retried_later(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY_PARAM", "/garmahat/gemini_api_key")
    monkeypatch.setattr(gemini, "_ssm_keys", None)
    ssm, stub = stubbed("ssm")
    stub.add_client_error("get_parameter", "AccessDeniedException")
    monkeypatch.setattr(gemini.boto3, "client", lambda *a, **k: ssm)
    with stub:
        assert assess_item(photo()) is None
    assert gemini._ssm_keys is None
    assert fake.requests == []


def test_single_key_gets_one_retry_when_busy(fake: FakeGemini, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "only-key")
    fake.queue(http_error(503), answer(ITEM_GOOD))
    assert assess_item(photo()) == ItemFacts(**ITEM_GOOD)
    assert [r["key"] for r in fake.requests] == ["only-key", "only-key"]


def test_null_condition_from_the_model_goes_to_review(fake: FakeGemini) -> None:
    fake.queue(answer({**ITEM_GOOD, "condition": None}))
    facts = assess_item(photo())
    assert facts is not None
    assert facts.condition is None
    from garmahat_vision.item_rules import decide_item

    assert decide_item(facts).decision == "needs_review"
