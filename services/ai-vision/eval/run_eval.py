"""Golden-set evaluation for AI-1 and AI-2 against the live AI (AI_PROVIDER picks Nova or Gemini).
Paste the printed tables into the PR.

    python eval/run_eval.py items  eval/golden/items    # labels.csv: file,decision,condition
    python eval/run_eval.py triage eval/golden/triage   # labels.csv: file,faces,child

Exit code 1 when a target is missed, so it can gate the merge.
Targets: items >= 85% agreement, 0 torn accepted, p90 < 5 s;
         triage 100% faces blurred (re-detect finds 0 faces > 90), 0 children below HIGH, p90 < 8 s.
"""

from __future__ import annotations

import csv
import statistics
import sys
import time
from pathlib import Path

import boto3

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[3] / "contracts")]

from garmahat_vision import images  # noqa: E402
from garmahat_vision.blur import BlurUnavailable, blur_faces  # noqa: E402
from garmahat_vision.item_check import assess_item  # noqa: E402
from garmahat_vision.item_rules import decide_item, unseen  # noqa: E402
from garmahat_vision.risk_rules import score_risk  # noqa: E402
from garmahat_vision.triage import assess_person  # noqa: E402


def p90(xs: list[float]) -> float:
    return statistics.quantiles(xs, n=10)[-1] if len(xs) >= 2 else (xs[0] if xs else 0.0)


def rows(folder: Path) -> list[dict[str, str]]:
    with (folder / "labels.csv").open(newline="", encoding="utf-8") as f:
        labelled = list(csv.DictReader(f))
    if not labelled:
        sys.exit(f"{folder / 'labels.csv'} has no rows yet: collect the golden set first (see eval/golden/README.md)")
    return labelled


def eval_items(folder: Path) -> bool:
    agree, torn_accepted, latencies, misses = 0, 0, [], []
    labelled = rows(folder)
    for r in labelled:
        t0 = time.perf_counter()
        img = images.load((folder / r["file"]).read_bytes())
        blank = images.is_blank(img)
        facts = None if blank else assess_item(images.to_jpeg(img))
        decision = (unseen() if blank else decide_item(facts)).decision  # as handlers/item_check.py does
        latencies.append(time.perf_counter() - t0)
        if decision == r["decision"]:
            agree += 1
        else:
            misses.append(f"| {r['file']} | {r['decision']} | {decision} | {facts.model_dump() if facts else None} |")
        torn_accepted += r["condition"] == "torn" and decision == "accept"
    pct = 100 * agree / len(labelled)
    ok = pct >= 85 and torn_accepted == 0 and p90(latencies) < 5
    print("| Metric | Result | Target |\n|---|---|---|")
    print(f"| Decision agreement | {pct:.1f}% ({agree}/{len(labelled)}) | >= 85% |")
    print(f"| Torn items accepted | {torn_accepted} | 0 |")
    print(f"| Latency p90 | {p90(latencies):.2f} s | < 5 s |")
    if misses:
        print("\n| File | Label | Got | Facts |\n|---|---|---|---|\n" + "\n".join(misses))
    return ok


def eval_triage(folder: Path) -> bool:
    rek = boto3.client("rekognition")  # an independent check: never the detector that did the blurring
    faces_total, faces_left, children, children_low, latencies, failures = 0, 0, 0, 0, [], []
    for r in rows(folder):
        raw = (folder / r["file"]).read_bytes()
        t0 = time.perf_counter()
        try:
            blurred, count = blur_faces(raw)
        except BlurUnavailable as e:
            failures.append(f"{r['file']}: {e}")
            continue
        facts = assess_person(images.to_jpeg(images.load(raw)))
        result = score_risk(facts, temp_c=6, wind_kmh=10, hour_ist=23)  # a mild night: risk must come from facts
        latencies.append(time.perf_counter() - t0)
        again = [f for f in rek.detect_faces(Image={"Bytes": blurred})["FaceDetails"] if f.get("Confidence", 100) > 90]
        faces_total += int(r["faces"])
        faces_left += len(again)
        if len(again) or count < int(r["faces"]):
            failures.append(f"{r['file']}: labelled {r['faces']} faces, detected {count}, still visible {len(again)}")
        if r["child"].strip().lower() in ("1", "true", "yes"):
            children += 1
            if result.risk != "HIGH" or not result.escalate_child:
                children_low += 1
                failures.append(f"{r['file']}: child scored {result.risk}, escalate={result.escalate_child}")
    blurred_pct = 100.0 if faces_total == 0 else 100 * (faces_total - faces_left) / faces_total
    ok = faces_left == 0 and children_low == 0 and not failures and p90(latencies) < 8
    print("| Metric | Result | Target |\n|---|---|---|")
    print(f"| Faces blurred (re-detect > 90 finds none) | {blurred_pct:.1f}% of {faces_total} | 100% |")
    print(f"| Children scored below HIGH | {children_low} of {children} | 0 |")
    print(f"| Latency p90 (blur + facts) | {p90(latencies):.2f} s | < 8 s |")
    for f in failures:
        print(f"- {f}")
    return ok


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("items", "triage"):
        sys.exit(__doc__)
    sys.exit(0 if {"items": eval_items, "triage": eval_triage}[sys.argv[1]](Path(sys.argv[2])) else 1)
