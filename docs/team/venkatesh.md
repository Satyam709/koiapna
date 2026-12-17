# Venkatesh: AI (language, voice, agents), metrics and the replay simulator

> **Timing note:** kickoff slipped, so the contracts call runs **Thu 11:30–14:00 IST**.
> - Shift every **Thursday** time below by **+3.5 h**.
> - **Friday onward is unchanged.**
> - Thursday work that isn't finished can spill into Fri 08:00–10:00, but don't let it eat a Friday MUST.

**Read first:**
- the spec (`docs/superpowers/specs/2026-12-15-garmahat-design.md`);
- in the team plan (`docs/superpowers/plans/2026-12-16-garmahat-team-plan.md`): **Global Constraints**, **Review Focus**, **§0 merge gate and quality bar**, and **§2 Contracts**.

Everything in this file assumes those.
## Your job
You own the AI that works with **words, voice and vectors**:
- merging duplicate street reports (Titan embeddings in S3 Vectors);
- Hindi voice in (Transcribe) and out (Polly Kajal);
- the morning report, where Bedrock writes the text but every number must match the facts;
- the **Strands coordinator agent**.

You also build the night's **metrics, schedulers and FSSAI record** (CORE-8), and the **replay simulator** that proves the whole system works and powers the public demo.

## Your tasks at a glance
| Order | Task | Priority | Window (IST) | Blocked by | Blocks |
|---|---|---|---|---|---|
| 0 | Contracts call (you co-write AI contracts §2.4, `events.md` metric names, your fixtures) | MUST | Thu 11:30–14:00 | — | everyone |
| 1 | OPS-3 replay simulator against **Prism** (scenario file plus `replay.py`) | MUST | Thu 14:00–Fri 01:30 | contracts | Aditya AI-6 (scenario inputs); Fri 20:00 checkpoint |
| 2 | AI-3 merging duplicate reports | SHOULD | Fri 08:00–13:00 | contracts | Satyam CORE-3 dedup swap |
| 3 | AI-4 Hindi voice in and out | SHOULD | Fri 13:00–18:00 | contracts | Jayant WEB-4 voice live; Satyam CORE-6 Hindi audio link |
| 4 | CORE-8 follow-ups, Cold Night, metrics, FSSAI record | SHOULD (metrics are MUST for the console) | Fri 18:00–Sat 10:00 | Satyam's Events writes (fixtures until then) | Jayant WEB-7 metrics; Aditya OPS-5; AI-5 |
| 5 | OPS-3 against the **real** dev API | MUST | from Fri 20:00 | Satyam CORE-6; Aditya OPS-2 | checkpoint; public replay |
| 6 | AI-7 Strands coordinator agent (read-only tools) | SHOULD | Sat 10:00–13:00 | Satyam `GET /map/state` (Prism until then) | video segment |
| 7 | AI-5 morning report writer | SHOULD | Sat 13:00–15:00 | CORE-8 `NightMetrics` | video segment |

## You are blocked by
| Who | What | When you need it | Until then |
|---|---|---|---|
| All | Contracts and OpenAPI file (for Prism) | Thu 14:00 | — |
| Satyam | Shared tables, EventBridge, SES identity (OPS-1) | Thu 15:30 | moto locally |
| Satyam | Events table written on every state change | Fri 12:00 | fixture event log `contracts/fixtures/events_night.json` |
| Satyam | Real API through CORE-6 | Fri 20:00 | Prism |
| Aditya | Seed data with the stable ids | Fri 12:00 | the same ids from fixtures |

## You block
| Who | What they need from you | By when |
|---|---|---|
| Aditya | `sim/scenario_cold_night.json` (to pre-compute the AI cache) | Fri 08:00 |
| Satyam | `garmahat-ai-dedup` Lambda | Fri 13:00 |
| Satyam, Jayant | `garmahat-ai-voice-food` and `garmahat-ai-tts` Lambdas | Fri 18:00 |
| Aditya | Final metric names in `contracts/events.md` | Fri 20:00 |
| Satyam (checkpoint) | Replay v1 running against the dev API | Fri 20:00 |
| Jayant | `GET /metrics/night` live; `POST /replay/start` working on the `demo` stage | Sat 08:00 / Sat 11:00 |

## How you work alone
- The simulator runs against **Prism** (`npx @stoplight/prism-cli mock contracts/openapi.yaml`) from hour one.
- CORE-8 metrics are pure functions over an **event-log fixture** with hand-computed answers.
- AI functions (`find_duplicate`, `transcribe_hi`, `extract_food`, `speak_hi`, `write_report`, `verify_numbers`) have golden sets:
  - ≥ 20 dedup pairs;
  - 5 team-recorded Hindi voice notes;
  - 10 metric fixtures.
- Your own deploy: `sam deploy --config-env venkatesh-dev` of `garmahat-ai`, with one Lambda per function, so you never touch Aditya's handlers.

## Quality metrics you're measured on
| Metric | Target |
|---|---|
| Dedup `merge` precision | ≥ 0.9 (a wrong merge hides a person); 0 merges outside 150 m or 45 min |
| Voice extraction | 5 of 5 voice notes give drafts whose dishes and portions match the labels; drafts are never auto-submitted |
| Morning report | 0 unverified numbers across 10 generated reports; template fallback contains every metric |
| Metrics | `GET /metrics/night` equals the hand-computed fixture **exactly** |
| Simulator | deterministic with `seed=42`; full night in about 9 minutes at 20×; counts exactly 40, 60, 8, 12, 4, 6; prints the invariants |
| Agent | answers "Which shelters have no food tonight?" correctly on the fixture state; **0** write calls possible (read-only tools by construction) |
| Schedulers | Cold Night fires below 7 °C and not at or above it; follow-up after 60 min; FSSAI CSV has donor, recipient, date, items, quantity, time |

## Definition of done (every PR you open)
- [ ] Your own tests pass locally and in CI. Lint and type checks are clean.
- [ ] Every acceptance box of the task is ticked in the PR description, **with evidence**: test output, a screenshot or GIF, a curl transcript, or an eval table.
- [ ] Deployed to your own dev stack; the task's smoke command passes.
- [ ] No secrets, no real phone numbers, no un-blurred faces anywhere (fixtures, screenshots, logs).
- [ ] One teammate reviewed it. A change to `contracts/` needs every affected owner's approval.

## Your tasks in detail

Times in the headings are the original schedule. Apply the timing note above for Thursday.

### OPS-3: Replay simulator (Venkatesh, Thu 10:30–Fri 08:00 against Prism; real API from Fri 20:00, MUST)
**Files:** `sim/scenario_cold_night.json` (40 donations, 60 reports, 8 food lots, 12 needs, 4 collection points, 6 vans, 3 h), `sim/replay.py`

**Interface:** `replay(api_base, speed=20, seed=42)`, runnable from the CLI and packaged as the Lambda behind `POST /replay/start` (a 15-minute timeout covers a 9-minute run). It plays every scenario action through the **public API**: volunteer bots accept, decline or time out on fixed odds, and one simultaneous double-claim plus one mid-route need change are scripted. It prints the invariants at the end.

**Tests:**
- `test_replay_against_prism_completes`.
- `test_scenario_counts`: exactly 40, 60, 8, 12, 4 and 6.

**Acceptance:**
- [ ] Against the real dev API (from Fri 20:00): the run completes in about 9 minutes.
- [ ] The invariants print `double_claims=0 expired_food_delivered=0 ledger_balanced=True unresolved=0`.
- [ ] It is deterministic with the same seed.

### AI-3: Merging duplicate reports (Venkatesh, Fri 08:00–13:00, SHOULD; MUST-light is distance and time only)
**Files:** `dedup.py`, tests, `eval/golden/dedup_pairs.csv` (≥ 20 pairs).

**Interface:** `find_duplicate(case_id, blurred_key, lat, lng, at) -> DedupResponse`. It embeds the blurred image with Titan, upserts the vector into S3 Vectors, then queries.
- **Candidates:** open cases within **150 m and 45 min** (geohash-7 neighbours from the Cases table).
- **Similarity:** Titan Multimodal Embeddings G1 vectors in S3 Vectors.
- **Verdict:** `sim ≥ 0.85` → merge; `0.70–0.85` → possible; otherwise none. Without embeddings, distance and time alone → possible.

**Tests:**
- `test_outside_150m_never_merged`.
- `test_after_45min_never_merged`.
- `test_vectors_unavailable_falls_back_to_possible`.

**Acceptance:**
- [ ] Eval **precision ≥ 0.9** for `merge` (a wrong merge hides a person, so precision matters more than recall).

### AI-4: Hindi voice in and out (Venkatesh, Fri 13:00–18:00, SHOULD)
**Files:** `voice.py`, handlers `voice_food`, `tts`, tests, 5 recorded team voice notes in `eval/golden/voice/`.

**Interfaces:**
- `transcribe_hi(audio_key) -> str`: Transcribe `hi-IN`, batch.
- `extract_food(transcript) -> FoodLotDraft`: Bedrock with JSON schema output.
- `speak_hi(text) -> audio_key`: Polly `Kajal`, neural engine.

**Tests:**
- `test_extract_food_from_fixture_transcript`: "do degh dal makhani, 200 roti, 9 baje bana" gives dishes ["dal makhani", "roti"], portions ≥ 200, and cooked_at at 21:00 IST.
- `test_tts_returns_mp3_key`.

**Acceptance:**
- [ ] All 5 voice notes produce drafts whose dishes and portions match the labels.
- [ ] Every draft is marked "to confirm"; nothing is auto-submitted.

### CORE-8: Follow-ups, Cold Night, metrics and FSSAI record (Venkatesh, Fri 18:00–Sat 13:00, SHOULD)
**Files:** `metrics.py`, `api/metrics.py`, `schedulers.py`, `fssai_record.py`

**Covers:**
- the 60-minute follow-up SMS;
- Cold Night at 18:00 IST when the forecast minimum is below **7 °C**;
- "still needed?" pings for stale needs;
- 7 AM metrics, then `AiClient.report(...)`, then SES;
- Schedule 2-style CSV per food delivery.

**Tests:**
- `test_metrics_from_event_log` uses fixture events with known answers.
- `test_cold_night_triggers_below_7`.
- `test_fssai_csv_columns` checks the columns: donor, recipient, date, items, quantity, time.

**Acceptance:**
- [ ] `GET /metrics/night` matches a hand-computed fixture exactly.

**COULD (only if Satyam is ahead after CORE-7, otherwise skip):** batching pickups when **≥5** cluster; bundling with a detour of **≤8 min**.

---

### AI-7: Coordinator agent with Strands (Venkatesh, Sat 08:00–13:00 in parallel with CORE-8 wrap-up, SHOULD: Venkatesh now has the capacity)
**Files:** `agent/coordinator.py`, which uses read-only tools `list_open_needs`, `list_uncovered_cases`, `get_metrics` over the core API.

**Acceptance:**
- [ ] It answers "Which shelters have no food tonight?" correctly on the fixture state.
- [ ] It **cannot** call any write endpoint (its tools are read-only by construction).

---

### AI-5: Morning report writer (Venkatesh, Sat 13:00–15:00, SHOULD)
**Files:** `report_writer.py`, tests.

**Interface:** `write_report(m: NightMetrics) -> ReportText`. Bedrock writes the text; then `verify_numbers(text, m)` extracts every number in it and requires each to equal a metric value (after rounding). On a mismatch, retry once, then fall back to a deterministic template.

**Tests:**
- `test_hallucinated_number_rejected`.
- `test_template_fallback_has_all_metrics`.

**Acceptance:**
- [ ] 10 generated reports from fixture metrics contain 0 unverified numbers.

## Sunday
Record the Hindi voice, morning report and agent segments. Run the final replay twice and post the invariants.

**No new features after Sat 16:00.** Only P0 fixes, through PRs with the merge gate.

## If you fall behind
Say so in the team chat **at the checkpoint, not after**. Fallbacks are in the team plan §6. MUST tasks are never dropped; SHOULD tasks move to whoever is ahead.
