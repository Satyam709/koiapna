"""Upload validation and normalisation shared by item check and triage."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageOps, ImageStat

MAX_BYTES = 6 * 1024 * 1024
MAX_PIXELS = 60_000_000  # 50 MP phone photos fit; a bigger canvas could exhaust the Lambda's memory
MAX_EDGE = 2048  # keeps Rekognition (5 MB limit) and Bedrock payloads small
MIN_EDGE = 80
BLANK_STDDEV = 6.0  # a flat photo (lens covered, black or white frame) has almost no contrast
_READABLE = {"JPEG", "PNG", "WEBP", "GIF", "MPO"}


class BadImage(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


def load(data: bytes) -> Image.Image:
    """Decode an upload, upright and RGB, at most MAX_EDGE pixels on the long side."""
    if len(data) > MAX_BYTES:
        raise BadImage("IMAGE_TOO_LARGE", "The photo is larger than 6 MB.")
    try:
        src = Image.open(BytesIO(data))  # lazy: reads the header only
        if src.format not in _READABLE:
            raise BadImage("NOT_AN_IMAGE", "This file is not a photo we can read.")
        if src.width * src.height > MAX_PIXELS:
            raise BadImage("IMAGE_TOO_LARGE", "The photo has too many pixels.")
        src.load()
        # Rekognition reports boxes for the EXIF-rotated image, so rotate before anything else.
        img: Image.Image = ImageOps.exif_transpose(src).convert("RGB")
    except BadImage:
        raise
    except Exception:  # noqa: BLE001 - trust boundary: Pillow raises many types on corrupt files; never a 500
        raise BadImage("NOT_AN_IMAGE", "This file is not a photo we can read.") from None
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    return img


def to_jpeg(img: Image.Image) -> bytes:
    """Re-encode without metadata: drops EXIF, including any GPS tags from the phone."""
    buf = BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def is_blank(img: Image.Image) -> bool:
    """Nothing usable to see: a flat frame, or too small to check (Rekognition needs 80 px)."""
    if min(img.size) < MIN_EDGE:
        return True
    return ImageStat.Stat(img.convert("L")).stddev[0] < BLANK_STDDEV
