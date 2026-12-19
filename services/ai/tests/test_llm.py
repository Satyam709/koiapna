from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from garmahat_ai import llm
from garmahat_ai.llm import LlmUnavailable, gemini_json, provider, to_gemini_schema
from garmahat_ai.voice import FOOD_SCHEMA, extract_food

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 19, 23, 10, tzinfo=IST)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AI_PROVIDER", "GEMINI_API_KEY", "GEMINI_API_KEY_PARAM", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)


def gemini_reply(fields: dict[str, Any]) -> bytes:
    return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(fields)}]}}]}).encode()


class FakePost:
    def __init__(self, status: int, body: bytes) -> None:
        self.status, self.body = status, body
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float):  # type: ignore[no-untyped-def]
        self.calls.append((url, headers, json.loads(body)))
        return self.status, self.body


def test_provider_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    assert provider() == "rules"
    monkeypatch.setenv("GEMINI_API_KEY_PARAM", "/garmahat/gemini_api_key")
    assert provider() == "gemini"
    monkeypatch.setenv("AI_PROVIDER", "bedrock")
    assert provider() == "bedrock"


def test_schema_conversion_handles_nullable_and_enums() -> None:
    g = to_gemini_schema(FOOD_SCHEMA)
    assert g["type"] == "OBJECT"
    assert g["properties"]["portions"] == {"type": "INTEGER", "nullable": True}
    assert g["properties"]["storage"]["enum"] == ["hot_held", "room_temp", "chilled"]
    assert g["properties"]["storage"]["nullable"] is True
    assert g["properties"]["dishes"]["items"] == {"type": "STRING"}
    assert g["propertyOrdering"] == list(FOOD_SCHEMA["properties"])


def test_gemini_json_sends_schema_and_key_in_header() -> None:
    post = FakePost(200, gemini_reply({"a": 1}))
    out = gemini_json(system="s", user="u", schema={"type": "object"}, key="k-123", post=post)
    assert out == {"a": 1}
    url, headers, body = post.calls[0]
    assert "k-123" not in url  # key goes in a header, never the URL (URLs end up in logs)
    assert headers["x-goog-api-key"] == "k-123"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["temperature"] == 0


def test_gemini_image_is_inlined() -> None:
    post = FakePost(200, gemini_reply({}))
    gemini_json(system="s", user="u", schema={}, image=(b"\xff\xd8", "image/jpeg"), key="k", post=post)
    parts = post.calls[0][2]["contents"][0]["parts"]
    assert parts[1]["inline_data"]["mime_type"] == "image/jpeg"


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (429, b'{"error": {"status": "RESOURCE_EXHAUSTED", "message": "key k-123 over quota"}}'),
        (200, b'{"candidates": []}'),
        (200, gemini_reply(["not", "an", "object"])),  # type: ignore[arg-type]
        (500, b"<html>oops</html>"),
    ],
)
def test_gemini_failures_raise_without_leaking(status: int, body: bytes) -> None:
    with pytest.raises(LlmUnavailable) as err:
        gemini_json(system="s", user="u", schema={}, key="k-123", post=FakePost(status, body))
    assert "k-123" not in str(err.value)


def test_unreadable_key_parameter_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> str:
        raise RuntimeError("ParameterNotFound")

    monkeypatch.setattr(llm, "gemini_key", broken)
    with pytest.raises(LlmUnavailable):
        gemini_json(system="s", user="u", schema={}, post=FakePost(200, b""))


def test_no_key_is_unavailable() -> None:
    with pytest.raises(LlmUnavailable):
        gemini_json(system="s", user="u", schema={}, post=FakePost(200, b""))


def test_extract_food_with_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    post = FakePost(
        200,
        gemini_reply(
            {"dishes": ["Shahi Paneer", "Mystery Kofta"], "portions": 150, "veg": True,
             "cooked_time": "20:00", "storage": None}
        ),
    )  # fmt: skip
    monkeypatch.setattr(llm, "_urllib_post", post)
    d = extract_food("भैया 150 लोगों का खाना, शाही पनीर, जीरा राइस, 8:00 बना, गरम", draft_id="drf_01", now=NOW)
    assert d.dishes == ["shahi paneer", "mystery kofta"]  # a dish only the model could know
    assert d.portions == 150
    assert d.cooked_at == datetime(2026, 12, 19, 20, 0, tzinfo=IST)
    assert d.to_confirm and d.missing == []
    assert d.storage is not None  # rules filled what Gemini left empty ("गरम")


def test_extract_food_gemini_down_falls_back_to_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    post = FakePost(503, b'{"error": {"status": "UNAVAILABLE"}}')
    monkeypatch.setattr(llm, "_urllib_post", post)
    d = extract_food("do degh dal makhani, 200 roti, 9 baje bana", draft_id="drf_01", now=NOW)
    assert d.dishes == ["dal makhani", "roti"]  # from the rules parser
    assert d.missing == ["storage"]


def test_model_chain_moves_on_when_first_is_over_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
        calls.append(url.rsplit("/", 1)[-1].split(":")[0])
        if len(calls) == 1:
            return 429, b'{"error": {"status": "RESOURCE_EXHAUSTED"}}'
        return 200, gemini_reply({"ok": True})

    assert gemini_json(system="s", user="u", schema={}, key="k", post=post) == {"ok": True}
    assert calls == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def test_model_chain_from_env_and_all_failing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MODELS", "a, b ,c")
    assert llm.gemini_models() == ["a", "b", "c"]
    with pytest.raises(LlmUnavailable):
        gemini_json(system="s", user="u", schema={}, key="k", post=FakePost(503, b"{}"))


def test_rules_portions_beat_a_model_miscount(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live on 19 Dec: Gemini read "दो देग ... दो सौ रोटी" as 2 portions."""
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    reply = {
        "dishes": ["dal makhani", "roti"],
        "portions": 2,
        "veg": True,
        "cooked_time": "09:00",
        "storage": "hot_held",
    }
    monkeypatch.setattr(llm, "_urllib_post", FakePost(200, gemini_reply(reply)))
    d = extract_food("दो दी दाल मखनी और 200 रोटी, 9:00 बनी, अभी गरम है ।", draft_id="drf_01", now=NOW)
    assert d.portions == 200
    assert d.cooked_at == datetime(2026, 12, 19, 21, 0, tzinfo=IST)
    assert d.storage is not None and d.missing == []
