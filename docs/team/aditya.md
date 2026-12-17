# Aditya: AI (vision), shelter data and dashboard

> **Timing note:** kickoff slipped, so the contracts call runs **Thu 11:30–14:00 IST**.
> - Shift every **Thursday** time below by **+3.5 h**.
> - **Friday onward is unchanged.**
> - Thursday work that isn't finished can spill into Fri 08:00–10:00, but don't let it eat a Friday MUST.

**Read first:**
- the spec (`docs/superpowers/specs/2026-12-15-garmahat-design.md`);
- in the team plan (`docs/superpowers/plans/2026-12-16-garmahat-team-plan.md`): **Global Constraints**, **Review Focus**, **§0 merge gate and quality bar**, and **§2 Contracts**.

Everything in this file assumes those.
## Your job
You own everything that **looks at a photo**:
- the blanket and jacket check (facts from Nova, decision from rules);
- street-report triage with **face blur**;
- the **AI cache** that makes the public replay free and safe.

You also build the **DUSIB shelter snapshot and seed data**, and the **CloudWatch invariants dashboard**.

## Your tasks at a glance
| Order | Task | Priority | Window (IST) | Blocked by | Blocks |
|---|---|---|---|---|---|
| 0 | Contracts call (you co-write AI contracts §2.4 and the fixtures for your outputs) | MUST | Thu 11:30–14:00 | — | everyone |
| 1 | AI-1 item check | MUST | Thu 14:00–18:30 | contracts. Bucket: Satyam OPS-1 (use your own dev bucket until then) | Satyam CORE-3 live; Jayant WEB-2 live |
| 2 | AI-2 street triage and face blur | MUST | Thu 18:30–Fri 01:30 | contracts | Satyam CORE-3 live reports; Jayant WEB-3 live |
| 3 | OPS-2 DUSIB snapshot and seed data | MUST | Fri 08:00–12:00 | Satyam OPS-1 (Location place index; you can create your own in dev) | Satyam real seeding; Venkatesh scenario; Jayant console shelter layer |
| 4 | Eval hardening: raise AI-1 and AI-2 numbers to target, fix contract mismatches with Satyam | MUST if below target | Fri 12:00–20:00 | — | Fri 20:00 checkpoint |
| 5 | AI-6 replay AI cache | MUST for demo | Sat 08:00–11:00 | Venkatesh OPS-3 scenario inputs; Venkatesh AI-3, AI-4, AI-5 for their cache entries | Jayant's public replay; Satyam's video |
| 6 | OPS-5 CloudWatch invariants dashboard | SHOULD | Sat 11:00–14:00 | Venkatesh CORE-8 metric names; Satyam's core metrics | video segment |

## You are blocked by
| Who | What | When you need it | Until then |
|---|---|---|---|
| All | Contracts (§2.4 and fixtures) | Thu 14:00 | — |
| Satyam | Shared buckets (`raw` with 1-day expiry, `media`, `cache`) | Thu 15:30 | your own dev bucket in the `garmahat-ai` stack |
| Venkatesh | `sim/scenario_cold_night.json` (the inputs to cache) | Fri 08:00 | a hand-made list of 5 inputs |
| Venkatesh | Metric names emitted by CORE-8 | Fri 20:00 | names agreed in `contracts/events.md` |

## You block
| Who | What they need from you | By when |
|---|---|---|
| Satyam | `garmahat-ai-item-check` Lambda live and contract-valid | Thu 18:30 |
| Satyam | `garmahat-ai-triage` Lambda live (only blurred keys leave it) | Fri 01:30 |
| Satyam, Venkatesh, Jayant | Seed data with the stable ids (`sit_shelter_01…`) | Fri 12:00 |
| Jayant, Satyam | `AI_MODE=cache` working for the full replay | Sat 11:00 |

## How you work alone
- Pure functions (`assess_item`, `decide_item`, `blur_faces`, `score_risk`) with thin Lambda handlers.
- **Golden evaluation sets** collected **after kickoff**, in `eval/golden/`:
  - ≥ 25 item photos labelled in `labels.csv`;
  - ≥ 20 triage photos from consenting teammates or openly licensed sources. **Never photos of real homeless people.**
- `python eval/run_eval.py` prints the accuracy tables you paste into the PR.
- Your own deploy: `sam deploy --config-env aditya-dev` of `garmahat-ai`, with one Lambda per function, so you never touch Venkatesh's handlers.

## Quality metrics you're measured on
| Metric | Target |
|---|---|
| Item decision agreement with human labels | ≥ 85%, and **0 torn items accepted** |
| Face blur | **100%** of eval faces blurred; re-running `DetectFaces` on the output finds 0 faces with confidence > 90 |
| Child safety | 0 child images scored below HIGH; `escalate_child` always true for a child |
| Fallbacks | Bedrock, Rekognition or Transcribe failure or throttling gives `needs_review`, never a 500 |
| Latency | item check p90 < 5 s; triage p90 < 8 s end to end |
| Privacy | raw image keys never leave the Lambda; nothing image-related in logs |
| Cache mode | full replay with `AI_MODE=cache` makes **0** Bedrock, Rekognition or Transcribe calls |
| Seed data | every shelter pin within 300 m of its real location (checked by hand); 0 phone numbers or emails in `data/` (regex test); DUSIB credited |

## Definition of done (every PR you open)
- [ ] Your own tests pass locally and in CI. Lint and type checks are clean.
- [ ] Every acceptance box of the task is ticked in the PR description, **with evidence**: test output, a screenshot or GIF, a curl transcript, or an eval table.
- [ ] Deployed to your own dev stack; the task's smoke command passes.
- [ ] No secrets, no real phone numbers, no un-blurred faces anywhere (fixtures, screenshots, logs).
- [ ] One teammate reviewed it. A change to `contracts/` needs every affected owner's approval.

## Your tasks in detail

Times in the headings are the original schedule. Apply the timing note above for Thursday.

### AI-1: Item check (Aditya, Thu 10:30–15:00, MUST)
**Files:** `item_check.py` (Bedrock Nova Lite, JSON-schema output → `ItemFacts`), `item_rules.py`, `handlers/item_check.py`, tests, `eval/golden/items/*.jpg` plus `labels.csv` (≥ 25 images).

**Interfaces:**
- `assess_item(image: bytes) -> ItemFacts | None`
- `decide_item(facts: ItemFacts | None) -> ItemDecision`

**Rules (exact):**
- `None` or `confidence < 0.5` → `needs_review`;
- `not_warm_item` or `unclear` → `reject` ("couldn't see a blanket or warm clothing");
- `torn` → `reject`;
- `stains` → `wash_first`;
- `new`, `good` or `worn` without stains → `accept`.

Every decision gets Hindi and English messages.

**Tests:**
- `test_rules_table` is parametrised over every row above.
- `test_bedrock_throttle_returns_none_then_needs_review`.
- `test_blank_image_rejected_not_error`.

**Acceptance:**
- [ ] The eval shows **decision agreement ≥ 85%** with the human labels and **0 torn items accepted**.
- [ ] p90 latency < 5 s on the dev stack.
- [ ] Every response validates against `contracts`.

### AI-2: Street triage plus face blur (Aditya, Thu 15:00–22:00, MUST)
**Files:** `blur.py` (Rekognition `DetectFaces` + Pillow Gaussian blur, padding 20%), `triage.py` (Nova → `TriageFacts`), `risk_rules.py`, `handlers/triage.py`, tests, eval set (≥ 20 images, consenting team members or openly licensed, no real homeless people).

**Interfaces:**
- `blur_faces(image: bytes) -> tuple[bytes, int]` returns the blurred image and the face count.
- `score_risk(facts: TriageFacts|None, temp_c: float, wind_kmh: float, hour_ist: int) -> TriageResult`

**Rules (initial weights):**

| Condition | Points |
|---|---|
| `temp_c < 5` | +3 |
| `5 ≤ temp_c < 10` | +1 |
| wind chill (`wind_kmh > 15` and `temp_c < 10`) | +1 |
| `covering == none` | +3 |
| `covering == thin` | +1 |
| `posture == lying` | +2 |
| `elderly` | +3 |
| hour 0–5 IST | +1 |

- Score ≥ 7 → HIGH; 4–6 → MEDIUM; otherwise LOW.
- `child` → `escalate_child = True` and HIGH, whatever the score.
- If the facts are `None`: rules use temperature and hour only, with `needs_review = True`.
- Every point added becomes a human-readable `reasons[]` entry.

**Tests:**
- `test_child_always_escalates`.
- `test_reasons_match_points`.
- `test_ai_failure_temperature_only_needs_review`.
- `test_blur_removes_face_detectable_after`: running `DetectFaces` again on the output finds 0 faces with confidence > 90.
- `test_no_face_image_unchanged_count_zero`.

**Acceptance:**
- [ ] On the eval set, **100% of faces are blurred** (verified by re-detection) and **no child image is scored below HIGH**.
- [ ] Only `blurred_key` is ever returned; raw keys never leave the Lambda.

### OPS-2: DUSIB snapshot plus seed data (Aditya, Fri 08:00–12:00, MUST; until then core and web use `contracts/fixtures`)
**Files:** `data/dusib_snapshot_2026-12-17.csv`, `data/geocode.py`, `data/seed/*.json`, `data/CREDITS.md`

**Steps:**
1. Snapshot 15–20 shelters (code, name, type, capacity, last-night occupancy, snapshot time).
2. **Drop every contact field.**
3. Geocode with an Amazon Location place index and **check each one by hand** on the map.
4. Create the fictional orgs (3), volunteers (6 vans), collection points (4) and needs (12).

**Tests:**
- `test_seed_validates_against_contracts`.
- `test_no_phone_or_email_in_data`: a regex scan of `data/` finds no phone numbers or emails.

**Acceptance:**
- [ ] `make seed ENV=dev` loads everything.
- [ ] Every shelter pin is within 300 m of its real location, checked by hand and recorded in `CREDITS.md`.

### AI-6: Replay AI cache (Aditya, Sat 08:00–11:00, MUST for the demo)
**Files:** `garmahat_ai/cache.py`; output in `sim/ai_cache/*.json` (used by Venkatesh's simulator, OPS-3).

**Interface:** `cached_or_live(kind, input_hash) -> response`, switched on by the env var `AI_MODE=cache|live`.

**Acceptance:**
- [ ] With `AI_MODE=cache`, the full replay makes **0 Bedrock, Rekognition or Transcribe calls** (CloudWatch or the boto stubber confirms).

### OPS-5: Observability and the invariants dashboard (Aditya, Sat 11:00–14:00, SHOULD)
**Contents:** CloudWatch dashboard `garmahat-night`:
- tiles for blankets delivered, meals rescued and expired, median time-to-help, double claims, expired food delivered, reroutes, declined-but-helped;
- Lambda errors and p90 latency;
- alarms on any non-zero double claims or expired food delivered.

**Acceptance:**
- [ ] A screenshot after a full replay shows the invariants at 0 (used in the video).

## Sunday
Record the AI vision segments (item check, blur, triage reasons) and the CloudWatch invariants dashboard.

**No new features after Sat 16:00.** Only P0 fixes, through PRs with the merge gate.

## If you fall behind
Say so in the team chat **at the checkpoint, not after**. Fallbacks are in the team plan §6. MUST tasks are never dropped; SHOULD tasks move to whoever is ahead.
