from __future__ import annotations

import base64
import io
import json
import urllib.error
from typing import Any

import pytest
from garmahat_contracts.models import ItemFacts
from PIL import Image

from garmahat_vision import bedrock, blur, gemini, openrouter
from garmahat_vision.item_check import assess_item
from tests.conftest import ITEM_GOOD, Forbidden, photo, stubbed


def answer(obj: Any) -> dict[str, Any]:
    return {"choices": [{"message": {"content": json.dumps(obj)}}]}


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO())  # type: ignore[arg-type]


class FakeOpenRouter:
    """Replaces openrouter._post: pops queued replies (an exception is raised) and records each request."""

    def __init__(self) -> None:
        self.replies: list[Any] = []
        self.requests: list[dict[str, Any]] = []

    def queue(self, *replies: Any) -> None:
        self.replies.extend(replies)

    def __call__(self, body: bytes, key: str, timeout: float) -> Any:
        self.requests.append({"body": json.loads(body), "key": key, "timeout": timeout})
        r = self.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeOpenRouter:
    """OpenRouter on; Bedrock, Rekognition and Google forbidden."""
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    monkeypatch.setattr(blur, "_client", Forbidden("rekognition"))
    monkeypatch.setattr(gemini, "_post", lambda *a, **k: pytest.fail("Google was called"))
    f = FakeOpenRouter()
    monkeypatch.setattr(openrouter, "_post", f)
    return f


def test_item_facts_with_private_hosts_and_small_upload(fake: FakeOpenRouter) -> None:
    fake.queue(answer(ITEM_GOOD))
    assert assess_item(photo(3000, 2000)) == ItemFacts(**ITEM_GOOD)
    (req,) = fake.requests
    assert req["key"] == "or-key"
    assert req["body"]["provider"] == {"data_collection": "deny"}
    url = req["body"]["messages"][0]["content"][1]["image_url"]["url"]
    sent = Image.open(io.BytesIO(base64.b64decode(url.removeprefix("data:image/jpeg;base64,"))))
    assert max(sent.size) <= gemini.UPLOAD_EDGE


def test_schema_drops_number_limits_some_models_refuse(fake: FakeOpenRouter) -> None:
    fake.queue(answer(ITEM_GOOD))
    assess_item(photo())
    sent = fake.requests[0]["body"]["response_format"]["json_schema"]
    assert sent["strict"] is True
    assert sent["schema"]["additionalProperties"] is False
    assert sent["schema"]["$defs"]["Condition"]["enum"] == ["new", "good", "worn", "torn"]
    assert "minimum" not in json.dumps(sent)
    assert "maximum" not in json.dumps(sent)


def test_cheaper_fact_models_never_change_who_finds_faces(
    fake: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_MODELS", "cheap/one, cheap/two")
    fake.queue(answer(ITEM_GOOD), answer({"faces": []}))
    assess_item(photo())
    blur.blur_faces(photo())
    assert fake.requests[0]["body"]["models"] == ["cheap/one", "cheap/two"]
    assert fake.requests[1]["body"]["models"] == ["google/gemini-3.5-flash-lite"]
    monkeypatch.setenv("OPENROUTER_FACE_MODELS", "checked/model")
    fake.queue(answer({"faces": []}))
    blur.blur_faces(photo())
    assert fake.requests[2]["body"]["models"] == ["checked/model"]


@pytest.mark.parametrize("busy", [http_error(429), http_error(503), {"error": {"code": 502}}])
def test_busy_answer_gets_one_more_try(fake: FakeOpenRouter, busy: Any) -> None:
    fake.queue(busy, answer(ITEM_GOOD))
    assert assess_item(photo()) == ItemFacts(**ITEM_GOOD)


@pytest.mark.parametrize(
    "replies",
    [
        [http_error(429), http_error(429)],
        [http_error(401)],
        [http_error(402)],  # out of credits: trying again can't help
        [TimeoutError()],
        [urllib.error.URLError("dns")],
        [{"choices": []}],
        [{"choices": [{"message": {"content": None}}]}],
        [{"choices": [{"message": {"content": "not json"}}]}],
        [[]],
        [answer({**ITEM_GOOD, "condition": "shredded"})],
        [answer({**ITEM_GOOD, "confidence": 7})],  # the limit left out of the schema still applies
    ],
)
def test_any_failure_gives_none(fake: FakeOpenRouter, replies: list[Any]) -> None:
    fake.queue(*replies)
    assert assess_item(photo()) is None
    assert fake.replies == []


def test_no_key_gives_none(fake: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", " ")
    assert assess_item(photo()) is None
    assert fake.requests == []


def test_key_is_read_once_from_ssm(fake: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setenv("OPENROUTER_API_KEY_PARAM", "/garmahat/openrouter_api_key")
    monkeypatch.setattr(openrouter, "_ssm_key", None)
    ssm, stub = stubbed("ssm")
    stub.add_client_error("get_parameter", "AccessDeniedException")  # a failure is not remembered
    stub.add_response(
        "get_parameter",
        {"Parameter": {"Value": "ssm-key"}},
        {"Name": "/garmahat/openrouter_api_key", "WithDecryption": True},
    )
    monkeypatch.setattr(openrouter.boto3, "client", lambda *a, **k: ssm)
    fake.queue(answer(ITEM_GOOD), answer(ITEM_GOOD))
    with stub:
        assert assess_item(photo()) is None
        assess_item(photo())
        assess_item(photo())
    assert [r["key"] for r in fake.requests] == ["ssm-key", "ssm-key"]


def test_time_budget_covers_the_second_try(fake: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 0.0, 8.5])
    monkeypatch.setattr(openrouter.time, "monotonic", lambda: next(clock))
    fake.queue(http_error(429))
    with pytest.raises(openrouter.OpenRouterUnavailable, match="out of time"):
        openrouter.generate_json(photo(), "p", {}, ["m"])
    assert [r["timeout"] for r in fake.requests] == [gemini.BUDGET_S]


def test_found_face_is_blurred(fake: FakeOpenRouter) -> None:
    fake.queue(answer({"faces": [{"box_2d": [100, 200, 300, 500]}]}))
    src = photo()
    out, count = blur.blur_faces(src)
    assert count == 1
    face = (120, 60, 160, 80)
    before, after = (Image.open(io.BytesIO(b)).convert("L").crop(face).getextrema() for b in (src, out))
    assert after[1] - after[0] < (before[1] - before[0]) / 4  # type: ignore[operator]


@pytest.mark.parametrize(
    "bad",
    [
        {"faces": None},
        {},
        [{"box_2d": [100, 200, 300, 500]}],  # not the shape we asked for
        {"faces": [{"box_2d": [1, 2, 3]}]},
        {"faces": [{"box_2d": [140, 1310, 410, 1720]}]},  # pixels, not 0-1000
        {"faces": [{"box_2d": [300, 500, 100, 200]}]},  # corners in another order
    ],
)
def test_unusable_face_answer_means_cannot_blur(fake: FakeOpenRouter, bad: Any) -> None:
    fake.queue(answer(bad))
    with pytest.raises(blur.BlurUnavailable):
        blur.blur_faces(photo())
