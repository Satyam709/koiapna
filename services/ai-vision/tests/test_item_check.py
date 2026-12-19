from __future__ import annotations

import json
from typing import Any

import pytest
from botocore.stub import Stubber
from garmahat_contracts.models import ItemDecision, ItemFacts

import handlers._common as common
from garmahat_vision import bedrock
from garmahat_vision.item_check import assess_item
from garmahat_vision.item_rules import decide_item
from handlers.item_check import handler
from tests.conftest import ITEM_GOOD, Forbidden, blank, converse_response, get_object_response, photo, stubbed


@pytest.fixture
def bedrock_stub(monkeypatch: pytest.MonkeyPatch) -> Stubber:
    client, stub = stubbed("bedrock-runtime")
    monkeypatch.setattr(bedrock, "_client", client)
    stub.activate()
    return stub


@pytest.fixture
def s3_stub(monkeypatch: pytest.MonkeyPatch) -> Stubber:
    client, stub = stubbed("s3")
    monkeypatch.setattr(common, "_s3", client)
    stub.activate()
    return stub


def test_facts_parsed_from_tool_use(bedrock_stub: Stubber) -> None:
    bedrock_stub.add_response("converse", converse_response(ITEM_GOOD))
    assert assess_item(photo()) == ItemFacts(**ITEM_GOOD)


def test_bedrock_throttle_returns_none_then_needs_review(bedrock_stub: Stubber) -> None:
    bedrock_stub.add_client_error("converse", service_error_code="ThrottlingException", http_status_code=429)
    facts = assess_item(photo())
    assert facts is None
    assert decide_item(facts).decision == "needs_review"


@pytest.mark.parametrize(
    "response",
    [converse_response({**ITEM_GOOD, "item_type": "sofa"}), converse_response(text="It is a blanket.")],
)
def test_bad_model_output_returns_none(bedrock_stub: Stubber, response: dict[str, Any]) -> None:
    bedrock_stub.add_response("converse", response)
    assert assess_item(photo()) is None


def test_handler_happy_path_validates_against_contract(s3_stub: Stubber, bedrock_stub: Stubber) -> None:
    s3_stub.add_response("get_object", get_object_response(photo()), {"Bucket": "raw-bucket", "Key": "raw/a.jpg"})
    bedrock_stub.add_response("converse", converse_response(ITEM_GOOD))
    out = handler({"image_key": "raw/a.jpg"})
    assert ItemFacts.model_validate(out["facts"]) == ItemFacts(**ITEM_GOOD)
    assert ItemDecision.model_validate(out["decision"]).decision == "accept"
    json.dumps(out, ensure_ascii=False)  # the Lambda response must be JSON-serialisable


def test_blank_image_rejected_not_error(s3_stub: Stubber, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    s3_stub.add_response("get_object", get_object_response(blank()))
    out = handler({"image_key": "raw/blank.jpg"})
    assert out["facts"] is None
    assert out["decision"]["decision"] == "reject"


def test_handler_throttle_gives_needs_review_not_error(s3_stub: Stubber, bedrock_stub: Stubber) -> None:
    s3_stub.add_response("get_object", get_object_response(photo()))
    bedrock_stub.add_client_error("converse", service_error_code="ThrottlingException", http_status_code=429)
    out = handler({"image_key": "raw/a.jpg"})
    assert out == {"facts": None, "decision": decide_item(None).model_dump(mode="json")}


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        (lambda s: s.add_response("get_object", get_object_response(b"not an image")), "NOT_AN_IMAGE"),
        (
            lambda s: s.add_response("get_object", {**get_object_response(b"x"), "ContentLength": 7_000_000}),
            "IMAGE_TOO_LARGE",
        ),
        (
            lambda s: s.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404),
            "IMAGE_NOT_FOUND",
        ),
    ],
)
def test_bad_uploads_give_4xx_codes(s3_stub: Stubber, monkeypatch: pytest.MonkeyPatch, setup: Any, code: str) -> None:
    monkeypatch.setattr(bedrock, "_client", Forbidden("bedrock"))
    setup(s3_stub)
    assert handler({"image_key": "raw/a.jpg"})["error"]["code"] == code


def test_missing_image_key() -> None:
    assert handler({})["error"]["code"] == "BAD_REQUEST"
