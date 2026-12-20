from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from garmahat_contracts.models import ItemFacts, TriageFacts

from tests.conftest import ITEM_GOOD, PERSON_AT_RISK, photo, stubbed


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_eval", Path(__file__).parents[1] / "eval" / "run_eval.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _golden(tmp_path: Path, header: str, rows: list[str]) -> Path:
    for r in rows:
        (tmp_path / r.split(",")[0]).write_bytes(photo())
    (tmp_path / "labels.csv").write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return tmp_path


def _answers(*facts: Any) -> Any:
    it: Iterator[Any] = iter(facts)
    return lambda _jpeg: next(it)


def test_items_eval_counts_agreement_and_torn_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run_eval = _load()
    folder = _golden(
        tmp_path, "file,decision,condition", ["a.jpg,accept,good", "b.jpg,reject,torn", "c.jpg,accept,good"]
    )
    monkeypatch.setattr(
        run_eval,
        "assess_item",
        _answers(ItemFacts(**ITEM_GOOD), ItemFacts(**ITEM_GOOD), ItemFacts(**{**ITEM_GOOD, "stains": True})),
    )
    assert run_eval.eval_items(folder) is False
    out = capsys.readouterr().out
    assert "33.3% (1/3)" in out
    assert "| Torn items accepted | 1 | 0 |" in out
    assert "| c.jpg | accept | wash_first |" in out


def test_items_eval_passes_when_all_agree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_eval = _load()
    folder = _golden(tmp_path, "file,decision,condition", ["a.jpg,accept,good", "b.jpg,reject,torn"])
    monkeypatch.setattr(
        run_eval, "assess_item", _answers(ItemFacts(**ITEM_GOOD), ItemFacts(**{**ITEM_GOOD, "condition": "torn"}))
    )
    assert run_eval.eval_items(folder) is True


def test_triage_eval_flags_visible_face_and_low_scored_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run_eval = _load()
    folder = _golden(tmp_path, "file,faces,child", ["a.jpg,1,0", "b.jpg,1,1"])
    client, stub = stubbed("rekognition")
    monkeypatch.setattr(run_eval.boto3, "client", lambda *a, **k: client)  # the independent re-check
    monkeypatch.setattr(run_eval, "blur_faces", lambda raw: (photo(), 1))
    # Re-detection still finds a face in a.jpg: the eval must fail it.
    stub.add_response("detect_faces", {"FaceDetails": [{"Confidence": 97.0}]})
    stub.add_response("detect_faces", {"FaceDetails": []})
    monkeypatch.setattr(
        run_eval,
        "assess_person",
        _answers(TriageFacts(**PERSON_AT_RISK), TriageFacts(**{**PERSON_AT_RISK, "apparent_age_group": "child"})),
    )
    with stub:
        assert run_eval.eval_triage(folder) is False
    out = capsys.readouterr().out
    assert "50.0% of 2" in out
    assert "0 of 1" in out  # the child was scored HIGH
    assert "a.jpg: labelled 1 faces, detected 1, still visible 1" in out
