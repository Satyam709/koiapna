"""Swappable image embeddings for merging duplicate street reports (AI-3).

    EMBED_PROVIDER = titan | gemini | openrouter | none
                     (default: openrouter, then gemini, if its key is configured; else none)

- titan : Amazon Titan Multimodal Embeddings G1 on Bedrock (the plan's choice; needs access).
- gemini: Google AI Studio, free tier. Gemini describes the BLURRED photo as fixed fields
          (people, posture, covering, clothing colours, surroundings), then gemini-embedding-001
          embeds that description. Vectors still live in Amazon S3 Vectors.
- openrouter: the same two steps through OpenRouter. OPENROUTER_MODELS picks who describes the
          photo; the embedding model is fixed, because vectors of two models can't be compared.
- none  : no vectors; dedup uses distance and time only ("possible duplicate").

Vectors from different providers are not comparable, so each provider has its own S3 Vectors
index (`index_name`) and its own merge thresholds (calibrate on eval/golden/dedup_pairs.csv).
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
from dataclasses import dataclass
from typing import Any

from .cache import cache_mode, read_cached, save_cached
from .llm import (
    HttpPost,
    LlmUnavailable,
    _urllib_post,
    gemini_json,
    gemini_key,
    keyed_provider,
    openrouter_json,
    openrouter_post,
)

GEMINI_EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
GEMINI_EMBED_MODEL = "gemini-embedding-001"
OPENROUTER_EMBED_MODEL = "google/gemini-embedding-001"
TITAN_MODEL = "amazon.titan-embed-image-v1"

# (merge at or above, possible at or above). Titan values are the plan's. Gemini compares descriptions,
# not pictures, so it never merges: two different people (grey blanket, brown blanket, both lying on a
# pavement) scored 0.968 while the same photo twice scored 0.956 (19 Dec). A coordinator decides.
THRESHOLDS: dict[str, tuple[float, float]] = {
    "titan": (0.85, 0.70),
    "gemini": (math.inf, 0.80),
    "openrouter": (math.inf, 0.80),  # same method and embedding model as gemini; not measured separately yet
}
DIMENSIONS: dict[str, int] = {"titan": 1024, "gemini": 768, "openrouter": 768}

SCENE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "person_count": {"type": "integer"},
        "posture": {"type": "string", "enum": ["lying", "sitting", "standing", "unclear"]},
        "covering": {"type": "string", "enum": ["none", "thin", "blanket", "unclear"]},
        "clothing": {
            "type": "array",
            "items": {"type": "string"},
            "description": "colour + garment, e.g. 'red jacket', 'grey blanket'",
        },
        "belongings": {"type": "array", "items": {"type": "string"}},
        "surroundings": {"type": "string", "description": "place type, e.g. 'metro steps'"},
    },
    "required": ["person_count", "posture", "covering", "clothing", "belongings", "surroundings"],
}
SCENE_SYSTEM = (
    "Describe a street photo of a person in the cold, for matching repeat reports of the same "
    "person. Faces are blurred; never try to identify anyone. Describe only what is visible: "
    "number of people, posture, covering, clothing colours, belongings, kind of place."
)


class EmbeddingUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Embedding:
    vector: list[float]
    provider: str

    @property
    def index_name(self) -> str:
        return f"cases-{self.provider}-{len(self.vector)}"

    @property
    def thresholds(self) -> tuple[float, float]:
        return THRESHOLDS[self.provider]


def embed_provider() -> str:
    chosen = os.environ.get("EMBED_PROVIDER", "").lower()
    if chosen in {"titan", "gemini", "openrouter", "none"}:
        return chosen
    return keyed_provider() or "none"


def index_name() -> str:
    """The S3 Vectors index of the configured provider (same as ``Embedding.index_name``)."""
    chosen = embed_provider()
    return f"cases-{chosen}-{DIMENSIONS.get(chosen, 0)}"


def normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        raise EmbeddingUnavailable("zero vector")
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(normalise(a), normalise(b), strict=True))


def scene_text(scene: dict[str, Any]) -> str:
    """A fixed-order description, so the same scene always gives the same text."""
    clothing = ", ".join(sorted(str(c).lower() for c in scene.get("clothing") or []))
    belongings = ", ".join(sorted(str(b).lower() for b in scene.get("belongings") or []))
    return (
        f"people: {scene.get('person_count', 'unclear')}; posture: {scene.get('posture')}; "
        f"covering: {scene.get('covering')}; clothing: {clothing or 'unclear'}; "
        f"belongings: {belongings or 'none'}; place: {str(scene.get('surroundings', '')).lower()}"
    )


def _gemini_embed(image: bytes, mime: str, post: HttpPost | None) -> list[float]:
    try:
        scene = gemini_json(
            system=SCENE_SYSTEM,
            user="Describe this scene.",
            schema=SCENE_SCHEMA,
            image=(image, mime),
            post=post,
        )
        key = gemini_key()
    except LlmUnavailable as exc:
        raise EmbeddingUnavailable(str(exc)) from exc
    if not key:
        raise EmbeddingUnavailable("no Gemini API key configured")
    body = {
        "model": f"models/{GEMINI_EMBED_MODEL}",
        "content": {"parts": [{"text": scene_text(scene)}]},
        "taskType": "SEMANTIC_SIMILARITY",
        "outputDimensionality": DIMENSIONS["gemini"],
    }
    status, raw = (post or _urllib_post)(
        GEMINI_EMBED_URL.format(model=GEMINI_EMBED_MODEL),
        {"Content-Type": "application/json", "x-goog-api-key": key},
        json.dumps(body).encode(),
        20,
    )
    if status != 200:
        raise EmbeddingUnavailable(f"gemini embed http {status}")
    try:
        values = json.loads(raw)["embedding"]["values"]
    except (ValueError, KeyError, TypeError) as exc:
        raise EmbeddingUnavailable("gemini embed returned no vector") from exc
    return [float(v) for v in values]


def _openrouter_embed(image: bytes, mime: str, post: HttpPost | None) -> list[float]:
    try:
        scene = openrouter_json(
            system=SCENE_SYSTEM,
            user="Describe this scene.",
            schema=SCENE_SCHEMA,
            image=(image, mime),
            post=post,
        )
        body = {
            "model": OPENROUTER_EMBED_MODEL,
            "input": scene_text(scene),
            "dimensions": DIMENSIONS["openrouter"],
        }
        reply = openrouter_post("/embeddings", body, post=post, timeout_s=20)
        return [float(v) for v in reply["data"][0]["embedding"]]
    except LlmUnavailable as exc:
        raise EmbeddingUnavailable(str(exc)) from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise EmbeddingUnavailable("openrouter embed returned no vector") from exc


def _titan_embed(image: bytes, client: Any) -> list[float]:
    if client is None:
        raise EmbeddingUnavailable("no Bedrock client")
    try:
        resp = client.invoke_model(
            modelId=TITAN_MODEL,
            body=json.dumps(
                {
                    "inputImage": base64.b64encode(image).decode(),
                    "embeddingConfig": {"outputEmbeddingLength": DIMENSIONS["titan"]},
                }
            ),
        )
        return [float(v) for v in json.loads(resp["body"].read())["embedding"]]
    except Exception as exc:
        raise EmbeddingUnavailable(str(exc)) from exc


def embed_image(
    image: bytes,
    mime: str = "image/jpeg",
    *,
    bedrock_client: Any = None,
    post: HttpPost | None = None,
) -> Embedding:
    """Embed a BLURRED report photo with the configured provider."""
    if cache_mode():
        raise EmbeddingUnavailable("AI_MODE=cache")
    chosen = embed_provider()
    if chosen == "gemini":
        return Embedding(normalise(_gemini_embed(image, mime, post)), "gemini")
    if chosen == "openrouter":
        return Embedding(normalise(_openrouter_embed(image, mime, post)), "openrouter")
    if chosen == "titan":
        return Embedding(normalise(_titan_embed(image, bedrock_client)), "titan")
    raise EmbeddingUnavailable("EMBED_PROVIDER=none")


def embed_saved(image: bytes, *, s3: Any, bedrock_client: Any = None) -> Embedding:
    """``embed_image`` through the replay cache. The vector depends only on the photo and the provider, so it
    is right on any night; which case it matches is worked out fresh by ``find_duplicate``."""
    photo = {"index": index_name(), "sha256": hashlib.sha256(image).hexdigest()}
    if saved := read_cached("embed", photo, s3):
        try:
            return Embedding([float(v) for v in saved["vector"]], str(saved["provider"]))
        except (KeyError, TypeError, ValueError):
            pass  # a damaged entry counts as a miss
    emb = embed_image(image, bedrock_client=bedrock_client)
    save_cached("embed", photo, {"vector": emb.vector, "provider": emb.provider}, s3)
    return emb
