from __future__ import annotations

import json
from typing import Any

import pytest

from garmahat_ai import llm
from garmahat_ai.embeddings import EmbeddingUnavailable, embed_image, embed_provider, index_name, scene_text
from garmahat_ai.llm import LlmUnavailable, extract_json, openrouter_json, openrouter_post, provider
from garmahat_ai.voice import FOOD_SCHEMA

SCENE = {
    "person_count": 1,
    "posture": "lying",
    "covering": "thin",
    "clothing": ["red jacket"],
    "belongings": [],
    "surroundings": "metro steps",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "AI_MODE",
        "AI_PROVIDER",
        "EMBED_PROVIDER",
        "GEMINI_API_KEY",
        "GEMINI_API_KEY_PARAM",
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEY_PARAM",
        "OPENROUTER_MODELS",
        "OPENROUTER_REASONING",
    ):
        monkeypatch.delenv(name, raising=False)


def chat_reply(content: Any) -> bytes:
    text = content if isinstance(content, str) else json.dumps(content)
    return json.dumps({"choices": [{"message": {"content": text}}]}).encode()


class FakePost:
    def __init__(self, *replies: tuple[int, bytes]) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
        self.calls.append((url, headers, json.loads(body)))
        return self.replies.pop(0)


def ask(post: FakePost, schema: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
    return openrouter_json(system="s", user="u", schema=schema or {"type": "object"}, key="k-123", post=post, **kw)


def test_provider_can_be_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY_PARAM", "/garmahat/openrouter_api_key")
    assert (provider(), embed_provider()) == ("openrouter", "openrouter")
    monkeypatch.setenv("GEMINI_API_KEY", "k")  # with both keys, OpenRouter is the default
    assert (provider(), embed_provider()) == ("openrouter", "openrouter")
    monkeypatch.setenv("AI_PROVIDER", "gemini")  # Gemini stays available as the backup
    monkeypatch.setenv("EMBED_PROVIDER", "gemini")
    assert (provider(), embed_provider()) == ("gemini", "gemini")


def test_sends_key_in_header_and_refuses_hosts_that_keep_data() -> None:
    post = FakePost((200, chat_reply({"a": 1})))
    assert ask(post) == {"a": 1}
    url, headers, body = post.calls[0]
    assert url == "https://openrouter.ai/api/v1/chat/completions"
    assert headers["Authorization"] == "Bearer k-123"
    assert body["provider"] == {"data_collection": "deny"}


def test_models_come_from_the_environment_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_MODELS", "cheap/one, cheap/two ,")
    post = FakePost((200, chat_reply({})))
    ask(post)
    assert post.calls[0][2]["models"] == ["cheap/one", "cheap/two"]


def test_reasoning_effort_is_low_by_default_and_can_be_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    post = FakePost((200, chat_reply({})), (200, chat_reply({})))
    ask(post)
    monkeypatch.setenv("OPENROUTER_REASONING", "")
    ask(post)
    assert post.calls[0][2]["reasoning"] == {"effort": "minimal"}
    assert "reasoning" not in post.calls[1][2]


def test_schema_is_strict_at_every_level() -> None:
    nested = {
        "type": "object",
        "properties": {
            "rows": {"type": "array", "items": {"type": "object", "properties": {"n": {"type": "integer"}}}}
        },
    }
    post = FakePost((200, chat_reply({})), (200, chat_reply({})))
    ask(post, nested)
    ask(post, FOOD_SCHEMA)
    sent = post.calls[0][2]["response_format"]["json_schema"]
    assert sent["strict"] is True
    assert sent["schema"]["additionalProperties"] is False
    assert sent["schema"]["required"] == ["rows"]
    assert sent["schema"]["properties"]["rows"]["items"] == {
        "type": "object",
        "properties": {"n": {"type": "integer"}},
        "required": ["n"],
        "additionalProperties": False,
    }
    food = post.calls[1][2]["response_format"]["json_schema"]["schema"]
    assert food["properties"] == FOOD_SCHEMA["properties"]
    assert "additionalProperties" not in FOOD_SCHEMA  # the shared constant is not edited in place


def test_image_is_sent_as_a_data_url() -> None:
    post = FakePost((200, chat_reply({})))
    ask(post, image=(b"\xff\xd8", "image/jpeg"))
    content = post.calls[0][2]["messages"][1]["content"]
    assert content == [
        {"type": "text", "text": "u"},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,/9g="}},
    ]


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (429, b'{"error": {"code": 429, "message": "key k-123 is rate limited"}}'),
        (402, b'{"error": {"code": 402, "message": "no credits"}}'),
        (200, b'{"error": {"code": 502, "message": "k-123 upstream"}}'),  # errors can arrive with a 200
        (200, b'{"choices": [{"error": {"code": 502, "message": "x"}, "message": {"content": "{}"}}]}'),
        (200, b'{"choices": []}'),
        (200, b'{"choices": [{"message": {"content": null}}]}'),  # every token spent on reasoning
        (200, chat_reply("sorry, no JSON")),
        (200, chat_reply(["not", "an", "object"])),
        (200, b"[]"),
        (500, b"<html>oops</html>"),
    ],
)
def test_failures_raise_without_leaking_the_key(status: int, body: bytes) -> None:
    with pytest.raises(LlmUnavailable) as err:
        ask(FakePost((status, body)))
    assert "k-123" not in str(err.value)


def test_no_key_or_unreadable_key_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(LlmUnavailable):
        openrouter_json(system="s", user="u", schema={}, post=FakePost())

    def broken() -> str:
        raise RuntimeError("ParameterNotFound")

    monkeypatch.setattr(llm, "openrouter_key", broken)
    with pytest.raises(LlmUnavailable):
        openrouter_json(system="s", user="u", schema={}, post=FakePost())


def test_extract_json_uses_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    post = FakePost((200, chat_reply({"ok": True})))
    out = extract_json(system="s", user="u", tool_name="t", schema={"type": "object"}, post=post)
    assert out == ({"ok": True}, "openrouter")


def test_embedding_describes_the_photo_then_embeds_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBED_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    vector = [3.0, 4.0] + [0.0] * 766
    post = FakePost((200, chat_reply(SCENE)), (200, json.dumps({"data": [{"embedding": vector}]}).encode()))
    emb = embed_image(b"\xff\xd8blurred", post=post)
    url, _, body = post.calls[1]
    assert url == "https://openrouter.ai/api/v1/embeddings"
    assert body["input"] == scene_text(SCENE)
    assert body["dimensions"] == 768
    assert body["provider"] == {"data_collection": "deny"}
    assert emb.vector[:2] == pytest.approx([0.6, 0.8])
    assert emb.index_name == index_name() == "cases-openrouter-768"
    assert emb.thresholds[0] > 1  # descriptions can't prove it is the same person: never merge


@pytest.mark.parametrize("second", [(429, b"{}"), (200, b'{"data": []}'), (200, b'{"error": {"code": 502}}')])
def test_embedding_failure_is_unavailable(monkeypatch: pytest.MonkeyPatch, second: tuple[int, bytes]) -> None:
    monkeypatch.setenv("EMBED_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    with pytest.raises(EmbeddingUnavailable):
        embed_image(b"x", post=FakePost((200, chat_reply(SCENE)), second))


def test_cache_mode_never_calls_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The public replay must make no AI call (#13), whichever function asks."""
    monkeypatch.setenv("AI_MODE", "cache")
    post = FakePost((200, chat_reply({})), (200, chat_reply(SCENE)))
    with pytest.raises(LlmUnavailable):
        ask(post)
    with pytest.raises(LlmUnavailable):
        openrouter_post("/embeddings", {}, key="k", post=post, timeout_s=1)
    assert post.calls == []
