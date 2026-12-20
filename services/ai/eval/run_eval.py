"""Golden-set evaluations for AI-3 (dedup) and AI-4 (voice).

    python eval/run_eval.py voice   # needs AWS (Transcribe) and RAW_BUCKET; golden/voice_labels.csv
    python eval/run_eval.py dedup   # needs EMBED_PROVIDER + a Gemini key; golden/dedup_pairs.csv
    python eval/run_eval.py dedup --pairs same01,diff03 --max-calls 20   # a subset, within a call budget

voice: rows `file,dishes,portions,cooked_hhmm` (dishes separated by ';'), audio in golden/voice/.
       Target: 5 of 5 drafts match dishes and portions.
dedup: rows `pair_id,image_a,image_b,metres,minutes,same_person`, images in golden/dedup/ (staged by
       the team, already blurred: no real people). Target: merge precision >= 0.9, 0 merges outside
       150 m / 45 min.
"""

from __future__ import annotations

import csv
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent / "golden"


def eval_voice() -> int:
    import boto3

    from garmahat_ai.voice import extract_food, transcribe_hi

    rows = list(csv.DictReader((HERE / "voice_labels.csv").open(encoding="utf-8")))
    if not rows:
        print("add labelled recordings to golden/voice_labels.csv")
        return 2
    session = boto3.Session(profile_name=os.environ.get("AWS_PROFILE"))
    s3, tr, bucket = session.client("s3"), session.client("transcribe"), os.environ["RAW_BUCKET"]
    passed = 0
    for i, r in enumerate(rows):
        key = f"raw/voice/eval-{r['file']}"
        s3.upload_file(str(HERE / "voice" / r["file"]), bucket, key)
        draft = extract_food(transcribe_hi(key, bucket=bucket, transcribe=tr, s3=s3), draft_id=f"drf_eval{i:02d}")
        want = sorted(d.strip() for d in r["dishes"].split(";"))
        ok = sorted(draft.dishes) == want and draft.portions == int(r["portions"])
        passed += ok
        print(f"{r['file']}: {'PASS' if ok else 'FAIL'} got {draft.dishes} {draft.portions}")
    print(f"{passed}/{len(rows)} voice notes match")
    return 0 if passed == len(rows) else 1


def _budget(max_calls: int | None) -> list[int]:
    """Count real HTTP requests to the model APIs (OpenRouter and Gemini both go through llm._urllib_post) and
    refuse the one that would go over max_calls. Returns the live counter."""
    from garmahat_ai import llm

    count = [0]
    real = llm._urllib_post

    def counted(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
        if max_calls is not None and count[0] >= max_calls:
            raise RuntimeError(f"call budget of {max_calls} reached")
        count[0] += 1
        return real(url, headers, body, timeout)

    llm._urllib_post = counted
    return count


def eval_dedup(only: set[str] | None = None, max_calls: int | None = None) -> int:
    from garmahat_contracts.ai import DedupRequest

    from garmahat_ai.dedup import DEDUP_RADIUS_M, WINDOW, CaseRef, find_duplicate
    from garmahat_ai.embeddings import Embedding, embed_image

    rows = list(csv.DictReader((HERE / "dedup_pairs.csv").open(encoding="utf-8")))
    if len(rows) < 20:
        print(f"need >= 20 pairs in golden/dedup_pairs.csv, found {len(rows)}")
        return 2
    if only:
        rows = [r for r in rows if r["pair_id"] in only]
    calls = _budget(max_calls)

    class Mem:
        def __init__(self) -> None:
            self.v: dict[str, list[float]] = {}

        def put(self, emb: Embedding, key: str, metadata: dict[str, Any]) -> None:
            self.v[key] = emb.vector

        def get(self, index: str, keys: list[str]) -> dict[str, list[float]]:
            return {k: self.v[k] for k in keys if k in self.v}

    t0 = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)
    tp = fp = fn = outside = 0
    for r in rows:
        metres, minutes = float(r["metres"]), float(r["minutes"])
        same = r["same_person"].strip().lower() in {"1", "true", "yes"}
        # Outside 150 m / 45 min the photos can't change the verdict, so don't pay for embeddings: the same
        # find_duplicate call runs without an image and its distance-and-time rule decides.
        inside = metres <= DEDUP_RADIUS_M and minutes <= WINDOW.total_seconds() / 60
        mem = Mem()
        if inside:
            mem.put(embed_image((HERE / "dedup" / r["image_a"]).read_bytes()), "cas_a1", {})
        first = CaseRef("cas_a1", 28.6, 77.2, t0)

        class One:
            def open_cases_near(self, lat: float, lng: float, since: datetime) -> list[CaseRef]:
                return [first]  # noqa: B023

        req = DedupRequest(case_id="cas_b1", blurred_key="eval", lat=28.6 + metres / 111_320, lng=77.2,
                           at=t0 + timedelta(minutes=minutes))  # fmt: skip
        image_b = (HERE / "dedup" / r["image_b"]).read_bytes() if inside else None
        resp = find_duplicate(req, source=One(), image=image_b, vectors=mem if inside else None)
        merged = resp.verdict.value == "merge"
        outside += merged and (metres > 150 or minutes > 45)
        tp += merged and same
        fp += merged and not same
        fn += (not merged) and same
        how = "photos" if inside else "distance/time only, no AI call"
        print(f"{r['pair_id']}: {resp.verdict.value} sim={resp.similarity} truth={same} ({how}) - {r.get('case', '')}")
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    print(
        f"pairs={len(rows)} merge precision={precision:.2f} recall={recall:.2f} outside_merges={outside} "
        f"false_merges={fp} model_calls={calls[0]}"
    )
    return 0 if precision >= 0.9 and outside == 0 else 1


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("which", nargs="?", default="dedup", choices=["dedup", "voice"])
    ap.add_argument("--pairs", default="", help="dedup: comma-separated pair_ids (default: all)")
    ap.add_argument("--max-calls", type=int, default=None, help="dedup: stop before more model API calls than this")
    a = ap.parse_args()
    if a.which == "voice":
        sys.exit(eval_voice())
    sys.exit(eval_dedup({p.strip() for p in a.pairs.split(",") if p.strip()} or None, a.max_calls))
