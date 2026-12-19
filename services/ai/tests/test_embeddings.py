from __future__ import annotations

import io
import json
from typing import Any

import pytest

from garmahat_ai import embeddings
from garmahat_ai.bedrock import converse_json
from garmahat_ai.embeddings import (
    EmbeddingUnavailable,
    cosine,
    embed_image,
    embed_provider,
    normalise,
    scene_text,
)

SCENE = {
    "person_count": 1,
    "posture": "lying",
    "covering": "thin",
    "clothing": ["Red jacket", "grey shawl"],
    "belongings": ["plastic bag"],
    "surroundings": "Metro steps",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for n in ("EMBED_PROVIDER", "GEMINI_API_KEY", "GEMINI_API_KEY_PARAM", "AI_PROVIDER"):
        monkeypatch.delenv(n, raising=False)


class GeminiFake:
    """Answers generateContent with SCENE and embedContent with a vector."""

    def __init__(self, vector: list[float], embed_status: int = 200) -> None:
        self.vector, self.embed_status = vector, embed_status
        self.embedded_text: str | None = None

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float):  # type: ignore[no-untyped-def]
        req = json.loads(body)
        if url.endswith(":generateContent"):
            assert req["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/jpeg"
            reply = {"candidates": [{"content": {"parts": [{"text": json.dumps(SCENE)}]}}]}
            return 200, json.dumps(reply).encode()
        self.embedded_text = req["content"]["parts"][0]["text"]
        assert req["taskType"] == "SEMANTIC_SIMILARITY"
        return self.embed_status, json.dumps({"embedding": {"values": self.vector}}).encode()


def test_provider_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    assert embed_provider() == "none"
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert embed_provider() == "gemini"
    monkeypatch.setenv("EMBED_PROVIDER", "titan")
    assert embed_provider() == "titan"


def test_scene_text_is_stable_whatever_the_order() -> None:
    shuffled = {**SCENE, "clothing": ["grey shawl", "red JACKET"]}
    assert scene_text(SCENE) == scene_text(shuffled)
    assert "clothing: grey shawl, red jacket" in scene_text(SCENE)


def test_gemini_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    fake = GeminiFake([3.0, 4.0])
    emb = embed_image(b"\xff\xd8blurred", post=fake)
    assert emb.provider == "gemini"
    assert emb.vector == pytest.approx([0.6, 0.8])
    assert emb.index_name == "cases-gemini-2"
    assert emb.thresholds == embeddings.THRESHOLDS["gemini"]
    assert fake.embedded_text == scene_text(SCENE)


def test_gemini_embed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    with pytest.raises(EmbeddingUnavailable):
        embed_image(b"x", post=GeminiFake([1.0], embed_status=429))


def test_none_provider_raises() -> None:
    with pytest.raises(EmbeddingUnavailable):
        embed_image(b"x")


class TitanFake:
    def invoke_model(self, modelId: str, body: str) -> dict[str, Any]:
        assert modelId == "amazon.titan-embed-image-v1"
        assert json.loads(body)["embeddingConfig"]["outputEmbeddingLength"] == 1024
        return {"body": io.BytesIO(json.dumps({"embedding": [0.0, 2.0]}).encode())}


def test_titan_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBED_PROVIDER", "titan")
    emb = embed_image(b"x", bedrock_client=TitanFake())
    assert emb.provider == "titan" and emb.vector == [0.0, 1.0]
    assert emb.thresholds == (0.85, 0.70)


def test_titan_without_access_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBED_PROVIDER", "titan")
    with pytest.raises(EmbeddingUnavailable):
        embed_image(b"x", bedrock_client=None)


def test_cosine_and_zero_vector() -> None:
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    with pytest.raises(EmbeddingUnavailable):
        normalise([0.0, 0.0])


def test_bedrock_converse_sends_image_block() -> None:
    seen: dict[str, Any] = {}

    class Client:
        def converse(self, **kw: Any) -> dict[str, Any]:
            seen.update(kw)
            return {"output": {"message": {"content": [{"toolUse": {"name": "t", "input": {}}}]}}}

    converse_json(Client(), system="s", user="u", tool_name="t", schema={}, image=(b"img", "image/jpg"))
    block = seen["messages"][0]["content"][1]["image"]
    assert block["format"] == "jpeg" and block["source"]["bytes"] == b"img"
