"""The committed openapi.yaml and ts/constants.ts are exactly what the generator produces."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_generated_files_are_up_to_date() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_openapi.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_post_accepts_idempotency_key_and_has_error_shape() -> None:
    spec = yaml.safe_load((ROOT / "openapi.yaml").read_text(encoding="utf-8"))
    for path, item in spec["paths"].items():
        for method, op in item.items():
            refs = [p.get("$ref") for p in op.get("parameters", [])]
            if method == "post":
                assert "#/components/parameters/IdempotencyKey" in refs, (method, path)
            assert "500" in op["responses"], (method, path)
            assert any(code.startswith("4") for code in op["responses"]), (method, path)


def test_operation_ids_are_unique() -> None:
    spec = yaml.safe_load((ROOT / "openapi.yaml").read_text(encoding="utf-8"))
    ids = [op["operationId"] for item in spec["paths"].values() for op in item.values()]
    assert len(ids) == len(set(ids))
