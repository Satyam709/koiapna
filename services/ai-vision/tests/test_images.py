from __future__ import annotations

import io

import pytest
from PIL import Image

from garmahat_vision import images
from tests.conftest import blank, photo


def test_too_large_rejected_before_decoding() -> None:
    with pytest.raises(images.BadImage) as e:
        images.load(b"\xff" * (images.MAX_BYTES + 1))
    assert e.value.code == "IMAGE_TOO_LARGE"


@pytest.mark.parametrize("data", [b"", b"hello", b"%PDF-1.4 not a photo", b"\xff\xd8\xff truncated jpeg"])
def test_not_an_image(data: bytes) -> None:
    with pytest.raises(images.BadImage) as e:
        images.load(data)
    assert e.value.code == "NOT_AN_IMAGE"


def test_blank_detected_and_photo_is_not_blank() -> None:
    assert images.is_blank(images.load(blank()))
    assert not images.is_blank(images.load(photo()))


def test_exif_rotation_applied_and_metadata_dropped() -> None:
    img = images.load(photo(400, 300, exif_orientation=6))  # 6 = rotate 90°
    assert img.size == (300, 400)
    out = Image.open(io.BytesIO(images.to_jpeg(img)))
    assert len(out.getexif()) == 0


def test_large_photo_downscaled() -> None:
    assert max(images.load(photo(3000, 1000)).size) == images.MAX_EDGE


def _encode(img: Image.Image, fmt: str, **kw: object) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


_NOISE = Image.effect_noise((120, 90), 80)
_BAD_EXIF = Image.Exif()
_BAD_EXIF[0x0112] = 99


@pytest.mark.parametrize(
    "data",
    [
        _encode(_NOISE.convert("RGBA"), "PNG"),
        _encode(_NOISE.convert("P"), "PNG"),
        _encode(_NOISE.convert("CMYK"), "JPEG"),
        _encode(_NOISE.convert("I;16"), "PNG"),
        _encode(_NOISE.convert("P"), "GIF", save_all=True, append_images=[_NOISE.convert("P")]),
        _encode(_NOISE.convert("RGB"), "WEBP"),
        _encode(_NOISE.convert("RGB"), "JPEG", exif=_BAD_EXIF),
    ],
    ids=["rgba-png", "palette-png", "cmyk-jpeg", "16bit-png", "animated-gif", "webp", "bad-exif"],
)
def test_phone_and_web_formats_decode_to_rgb(data: bytes) -> None:
    img = images.load(data)
    assert img.mode == "RGB"
    assert not images.is_blank(img)


@pytest.mark.parametrize(
    "data",
    [
        _encode(_NOISE.convert("RGB"), "BMP"),
        _encode(_NOISE.convert("RGB"), "TIFF"),
        _encode(_NOISE.convert("RGB"), "PNG")[:200],
        _encode(_NOISE.convert("RGB"), "JPEG")[:600],
    ],
    ids=["bmp", "tiff", "truncated-png", "truncated-jpeg"],
)
def test_unsupported_or_corrupt_files_are_4xx(data: bytes) -> None:
    with pytest.raises(images.BadImage) as e:
        images.load(data)
    assert e.value.code == "NOT_AN_IMAGE"


def test_decompression_bomb_refused_before_decoding() -> None:
    bomb = _encode(Image.new("L", (10_000, 10_000)), "PNG")  # tiny file, 100 MP canvas
    assert len(bomb) < images.MAX_BYTES
    with pytest.raises(images.BadImage) as e:
        images.load(bomb)
    assert e.value.code == "IMAGE_TOO_LARGE"


def test_tiny_image_counts_as_blank() -> None:
    assert images.is_blank(images.load(_encode(Image.effect_noise((60, 200), 80), "PNG")))
