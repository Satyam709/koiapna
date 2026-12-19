"""AI-2 face blur: faces from Rekognition (or Gemini or OpenRouter, by AI_PROVIDER), then pixelate and blur each box."""

from __future__ import annotations

import json
import logging
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image, ImageFilter

from garmahat_vision import gemini, images, openrouter, vision

log = logging.getLogger(__name__)

MAX_FACES = 100  # Rekognition returns at most 100: at the cap, faces beyond it may be left unblurred
PAD = 0.50  # measured on 293 real faces: 20% left 4 re-detectable, 50% left 0 (see README.md)
MAX_PAD = 0.10  # of the image side: one oversized box (seen: a 25% 'face') mustn't blank the whole photo
_client: Any = None


class BlurUnavailable(Exception):
    """Rekognition failed: the caller must not store or show the photo."""


def client() -> Any:
    global _client
    if vision.provider() == "gemini":
        return gemini.FaceDetector()
    if vision.provider() == "openrouter":
        return openrouter.FaceDetector()
    if _client is None:
        _client = boto3.client(  # no retry: see the time budget in bedrock.py
            "rekognition",
            config=Config(retries={"max_attempts": 1, "mode": "standard"}, connect_timeout=2, read_timeout=4),
        )
    return _client


def blur_faces(image: bytes, rekognition: Any = None) -> tuple[bytes, int]:
    """Return (blurred JPEG without EXIF, face count). Raises BlurUnavailable or images.BadImage."""
    img = images.load(image)
    jpeg = images.to_jpeg(img)  # send exactly the pixels we will edit, so the boxes line up
    try:
        faces = (rekognition or client()).detect_faces(Image={"Bytes": jpeg}).get("FaceDetails", [])
    except (ClientError, BotoCoreError, gemini.GeminiUnavailable, openrouter.OpenRouterUnavailable) as e:
        raise BlurUnavailable(f"{type(e).__name__}: {e}") from e
    if len(faces) >= MAX_FACES:  # measured: a 226-face crowd came back with 100 boxes, 82 faces left visible
        raise BlurUnavailable("too many faces to be sure every one is found")

    w_img, h_img = img.size
    for face in faces:  # every detected face, whatever its confidence: blurring too much is safe
        b = face["BoundingBox"]
        left, top, w, h = b["Left"] * w_img, b["Top"] * h_img, b["Width"] * w_img, b["Height"] * h_img
        px, py = min(PAD * w, MAX_PAD * w_img), min(PAD * h, MAX_PAD * h_img)
        box = (
            max(0, int(left - px)),
            max(0, int(top - py)),
            min(w_img, int(left + w + px) + 1),
            min(h_img, int(top + h + py) + 1),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        region = img.crop(box)
        # Gaussian blur alone can leave a face Rekognition still finds; pixelate first.
        small = region.resize((max(1, region.width // 12), max(1, region.height // 12)), Image.Resampling.BILINEAR)
        region = small.resize(region.size, Image.Resampling.BILINEAR)
        region = region.filter(ImageFilter.GaussianBlur(max(4, max(region.size) // 10)))
        img.paste(region, box)
    largest = max((f["BoundingBox"]["Width"] * f["BoundingBox"]["Height"] for f in faces), default=0.0)
    log.info(json.dumps({"event": "faces_blurred", "count": len(faces), "largest_box_pct": round(100 * largest, 1)}))
    return images.to_jpeg(img), len(faces)
