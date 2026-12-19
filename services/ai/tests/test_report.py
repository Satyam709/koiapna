from __future__ import annotations

import json
from typing import Any

import pytest
from garmahat_contracts import fixtures
from garmahat_contracts.ai import ReportRequest, ReportText

from garmahat_ai import handlers, llm
from garmahat_ai.report_writer import numbers_in, template_report, verify_numbers, write_report

M = ReportRequest.model_validate(fixtures.load_raw("ai_report_request.json")).metrics


@pytest.fixture(autouse=True)
def gemini_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("AI_MODE", raising=False)


def replies(*texts: tuple[str, str]) -> Any:
    queue = list(texts)

    def post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
        en, hi = queue.pop(0)
        content = json.dumps({"text_en": en, "text_hi": hi})
        return 200, json.dumps({"candidates": [{"content": {"parts": [{"text": content}]}}]}).encode()

    post.remaining = queue  # type: ignore[attr-defined]
    return post


GOOD_EN = "Last night 142 blankets reached people and 410 meals were rescued; 40 expired. Double claims: 0."
GOOD_HI = "कल रात 142 कंबल पहुँचे और ४१० भोजन बचाए गए।"


def test_contract_fixture_text_passes_verification() -> None:
    sample = ReportText.model_validate(fixtures.load_raw("ai_report_text.json"))
    assert verify_numbers(sample.text_en, M) == []
    assert verify_numbers(sample.text_hi, M) == []


def test_template_has_every_metric_and_verifies() -> None:
    r = template_report(M)
    for value in (142, 410, 40, 23.5, 18.3, 2, 9, 0):
        assert value in numbers_in(r.text_en)
    assert verify_numbers(r.text_en, M) == [] and verify_numbers(r.text_hi, M) == []
    assert r.used_template is True


def test_model_report_accepted_when_numbers_match(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_urllib_post", replies((GOOD_EN, GOOD_HI)))
    r = write_report(M)
    assert not r.used_template and r.text_en == GOOD_EN


def test_hallucinated_number_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    post = replies(("We delivered 150 blankets.", GOOD_HI), (GOOD_EN, GOOD_HI))  # 150 is invented
    monkeypatch.setattr(llm, "_urllib_post", post)
    r = write_report(M)
    assert not r.used_template and r.text_en == GOOD_EN and post.remaining == []


def test_template_fallback_has_all_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_urllib_post", replies(("about 100 people", GOOD_HI), ("about 100 people", GOOD_HI)))
    r = write_report(M)
    assert r.used_template and "142" in r.text_en and "142" in r.text_hi


def test_ten_reports_zero_unverified_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = [(GOOD_EN, GOOD_HI)] * 5 + [("about 100 people", GOOD_HI)] * 10
    monkeypatch.setattr(llm, "_urllib_post", replies(*answers))
    for _ in range(10):
        r = write_report(M)
        assert verify_numbers(r.text_en, M) == [] and verify_numbers(r.text_hi, M) == []


def test_failed_checks_are_called_out() -> None:
    assert "FAILED" in template_report(M.model_copy(update={"double_claims": 1})).text_en


def test_report_handler_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "rules")
    out = ReportText.model_validate(handlers.report(fixtures.load_raw("ai_report_request.json"), None))
    assert out.used_template and "17 December 2026" in out.text_en
    with pytest.raises(ValueError):
        handlers.report({"metrics": {"blankets_delivered": -1}}, None)
