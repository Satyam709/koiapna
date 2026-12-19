from __future__ import annotations

from typing import Any

import pytest
from botocore.stub import ANY
from garmahat_contracts.ai import BlurResponse

import handlers._common as common
from garmahat_vision import blur
from handlers.blur import handler
from tests.conftest import get_object_response, photo, stubbed

FACE = {"BoundingBox": {"Left": 0.3, "Top": 0.3, "Width": 0.2, "Height": 0.2}}


@pytest.fixture
def stubs(monkeypatch: pytest.MonkeyPatch) -> Any:
    s3c, s3 = stubbed("s3")
    rc, rek = stubbed("rekognition")
    monkeypatch.setattr(common, "_s3", s3c)
    monkeypatch.setattr(blur, "_client", rc)
    with s3, rek:
        yield s3, rek


def test_proof_photo_blurred_and_stored(stubs: Any) -> None:
    s3, rek = stubs
    s3.add_response("get_object", get_object_response(photo()))
    rek.add_response("detect_faces", {"FaceDetails": [FACE]})
    s3.add_response("put_object", {}, {"Bucket": "media-bucket", "Key": ANY, "Body": ANY, "ContentType": "image/jpeg"})
    out = BlurResponse.model_validate(handler({"image_key": "raw/proof.jpg"}))
    assert out.blurred_key.startswith("media/blurred/")
    assert out.faces_blurred == 1


def test_faces_not_found_raises_and_stores_nothing(stubs: Any) -> None:
    s3, rek = stubs
    s3.add_response("get_object", get_object_response(photo()))
    rek.add_client_error("detect_faces", "ThrottlingException")
    with pytest.raises(blur.BlurUnavailable):
        handler({"image_key": "raw/proof.jpg"})
    s3.assert_no_pending_responses()  # no put_object


@pytest.mark.parametrize("event", [{}, {"image_key": ""}, {"image_key": "raw/p.jpg", "extra": 1}])
def test_bad_request(event: dict[str, Any]) -> None:
    assert handler(event)["error"]["code"] == "BAD_REQUEST"


def test_missing_photo(stubs: Any) -> None:
    s3, _ = stubs
    s3.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    assert handler({"image_key": "raw/gone.jpg"})["error"]["code"] == "IMAGE_NOT_FOUND"
