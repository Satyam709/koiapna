from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from garmahat_vision import blur
from garmahat_vision.blur import BlurUnavailable, blur_faces
from tests.conftest import photo, stubbed

FACE = {"BoundingBox": {"Left": 0.25, "Top": 0.25, "Width": 0.2, "Height": 0.2}, "Confidence": 99.5}


def _open(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("L")


def test_face_region_blurred_rest_kept() -> None:
    client, stub = stubbed("rekognition")
    original = photo(400, 300)
    stub.add_response("detect_faces", {"FaceDetails": [FACE]})
    with stub:
        out, count = blur_faces(original, client)
    assert count == 1
    before, after = _open(original), _open(out)
    face = (110, 85, 170, 135)  # inside the box (100,75)-(180,135)
    assert ImageStat.Stat(after.crop(face)).stddev[0] < ImageStat.Stat(before.crop(face)).stddev[0] / 4
    corner = (330, 230, 400, 300)  # outside the padded box: only JPEG noise
    diff = [abs(a - b) for a, b in zip(before.crop(corner).tobytes(), after.crop(corner).tobytes(), strict=True)]
    assert sum(diff) / len(diff) < 12


def test_no_face_image_unchanged_count_zero() -> None:
    client, stub = stubbed("rekognition")
    original = photo(400, 300)
    stub.add_response("detect_faces", {"FaceDetails": []})
    with stub:
        out, count = blur_faces(original, client)
    assert count == 0
    assert _open(out).size == _open(original).size


def test_output_has_no_exif() -> None:
    client, stub = stubbed("rekognition")
    stub.add_response("detect_faces", {"FaceDetails": [FACE]})
    with stub:
        out, _ = blur_faces(photo(exif_orientation=6), client)
    assert len(Image.open(io.BytesIO(out)).getexif()) == 0


def test_rekognition_failure_raises_blur_unavailable() -> None:
    client, stub = stubbed("rekognition")
    stub.add_client_error("detect_faces", service_error_code="ThrottlingException", http_status_code=400)
    with stub, pytest.raises(BlurUnavailable):
        blur_faces(photo(), client)


@pytest.mark.skipif(
    not (os.environ.get("GARMAHAT_LIVE") and os.environ.get("GARMAHAT_FACE_IMAGE")),
    reason="live: set GARMAHAT_LIVE=1 and GARMAHAT_FACE_IMAGE=<photo of a consenting teammate>",
)
def test_blur_removes_face_detectable_after() -> None:
    finder = blur.client()  # Rekognition, or Gemini when AI_PROVIDER=gemini
    out, count = blur_faces(Path(os.environ["GARMAHAT_FACE_IMAGE"]).read_bytes(), finder)
    assert count >= 1
    again = finder.detect_faces(Image={"Bytes": out})["FaceDetails"]
    assert [f for f in again if f.get("Confidence", 100) > 90] == []  # Gemini gives no score: any face fails


def test_at_rekognitions_100_face_cap_the_photo_is_refused() -> None:
    client, stub = stubbed("rekognition")
    box = {"BoundingBox": {"Left": 0.1, "Top": 0.1, "Width": 0.01, "Height": 0.01}}
    stub.add_response("detect_faces", {"FaceDetails": [box] * 100})
    with stub, pytest.raises(BlurUnavailable, match="too many faces"):
        blur_faces(photo(), client)


def test_one_oversized_box_does_not_blank_the_whole_photo() -> None:
    client, stub = stubbed("rekognition")
    stub.add_response(
        "detect_faces", {"FaceDetails": [{"BoundingBox": {"Left": 0.25, "Top": 0.25, "Width": 0.5, "Height": 0.5}}]}
    )
    src = photo(400, 400)
    with stub:
        out, _ = blur_faces(src, client)
    before, after = Image.open(io.BytesIO(src)).convert("L"), Image.open(io.BytesIO(out)).convert("L")
    corner = (0, 0, 40, 40)  # padding is capped at 10% of the side, so the corners stay sharp
    assert ImageStat.Stat(after.crop(corner)).stddev[0] > 0.8 * ImageStat.Stat(before.crop(corner)).stddev[0]
