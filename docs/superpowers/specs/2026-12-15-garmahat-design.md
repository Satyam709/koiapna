# Garmahat: moving a city's spare warmth to the people outside tonight

Final design doc, 2026-12-15. For the WeMakeDevs × AWS **Winter Hacks** hackathon (Dec 17, 8 AM to Dec 20, midnight IST, 2026).
Evidence and sources: `reports/Garmahat research and feasibility.md`.

> **Repo rule:** no product code before **8 AM IST, Dec 17**. Build in a **fresh repo created after kickoff**. This planning repo has earlier commits, so it can't be the submission repo.

---

## 1. The problem, and why we're building this

On a severe cold night in Delhi:

- **People sleep outside, but not because beds are missing.** On 14 Dec 2026 the first 30 DUSIB shelters were about **21% full** (1,064 people in 4,990 places). Meanwhile the AIIMS subway (listed capacity 0) held **210 people**, and in Jan 2026 the Delhi High Court ordered hospital subways turned into shelters. People stay where they need or feel safe to be.
  - Reasons they avoid shelters: theft, lice and bedbugs, fights, distance, and demands for ID or a phone number.
  - About 1,167 people refused repeated rescue attempts.
  - NGOs say rescue-and-drop fails because people return to the street the next day.
- **Shelters lack clean blankets and enough food.** Advocates and a ministerial inspection report worn-out blankets and poor conditions.
- **Spare warmth goes unused:**
  - wedding food is thrown away at midnight;
  - blankets sit in cupboards and at collection drives;
  - NGO volunteers run separate night patrols, coordinated over WhatsApp.
- **Nobody measures the night.** DUSIB publishes no rescue totals or response times. An NGO counted **474 homeless deaths** in the winter of 2024–25; DUSIB disputes that cold was the cause.

**Garmahat** ("warmth") gets the city's spare warmth (blankets, food, volunteers' time) to the people who are actually outside tonight, and to the shelters that ask for it, **and proves it arrived.**

We **don't compete** with the government's rescue system (DUSIB's Rain Basera app, the 14461 helpline, rescue vans). Rescue requests are handed off to DUSIB with one tap. We do what nobody coordinates: getting warmth where people are.

### Person and moment for the video
**Priya**, night-desk coordinator for a group of Delhi NGOs, at 1:30 AM on a 4°C night:
- 30 street reports coming in;
- a wedding caterer with 80 meals that are safe only until 2:30 AM;
- 200 citizen-donated blankets at a college collection point;
- two NGO-run shelters asking for blankets;
- 6 volunteer vans.

Also **Aditi**, a student, who gives one blanket and at 11:42 PM gets a message saying where it went.

### Unique value (three things we didn't find anyone doing)
1. **Giving actual items, driven by need, with proof of delivery:** a citizen's blanket is matched to a live need and tracked until it's handed over.
2. **One shared dispatch for many small NGOs:** no duplicate trips, no double claims, deadlines for food, instead of ten WhatsApp groups.
3. **Measuring the night:** where people are compared with where beds are empty, time to help, and people who refused shelter but still got warmth, all in a morning report.

### How it scores against the judging criteria
| Criterion | How |
|---|---|
| Idea and impact | A seasonal, life-or-death gap backed by evidence. Spare warmth reaches people, with measured numbers. |
| Built on AWS | About 16 AWS services, each solving a visible hard problem. The Step Functions graph and CloudWatch dashboard appear in the video. |
| Design and usability | One simple screen per role. Hindi-first. Voice input for caterers and caretakers. |
| Execution | One shared engine powers every flow. A replay of a full night proves it runs end to end. |
| Demo video | Aditi's blanket from her cupboard to a person, the organisers' own **Blanket Run** hard parts solved on camera, and a live night replay. |

---

## 2. Goals, non-goals, anti-goals

**Goals:**
- One city (Delhi), one night, four flows (Give warmth, Blanket Run, wedding food, street outreach) on **one** need → offer → task engine.
- A public, no-login **"Replay a cold night"** demo.
- Measured proof: blankets delivered, meals rescued, median time to help, zero double claims, zero expired food delivered.

**Non-goals (roadmap only):**
- Assigning shelter beds or booking admissions; that's government-run.
- WhatsApp Business API, native apps, more cities, money donations, government integrations.

**Anti-goals (a failure even if it "works"):**
- A person's face exposed, or reports that could be used to harass homeless people.
- Unsafe food delivered because the system said so.
- An unvetted stranger sent to a vulnerable person at night.
- Presenting itself as, or using the branding of, an official government service.
- Four flows that each "almost work". **One engine that runs beats four demos that don't.**

---

## 3. Approaches considered

| Approach | Trade-off |
|---|---|
| **A. One engine, many resource types (CHOSEN)** | Every flow is a **need** matched to an **offer** and moved by a **task**. Needs a careful data model on Day 1. After that, each extra flow costs about 30% of a new build, and the flows strengthen each other: one van trip carries blankets and food to a person. |
| B. Separate modules on one dashboard | Roughly 3× the work, and the integration is only visual. |
| C. Rescue and bed-allocation core | Duplicates DUSIB and depends on beds we don't control. Dropped after the evidence review. |

---

## 4. Roles

| Role | Real life | Does | Login |
|---|---|---|---|
| **Citizen donor** | Households, students, RWAs, offices | Give a blanket or jacket: see "most needed", photo check, drop off or request a pickup, track it | Phone OTP |
| **Food donor** | Caterer, banquet hall, host, langar | Offer surplus food (form or Hindi voice note) | Phone OTP |
| **Reporter** | Any passer-by | Report a person out in the cold | None (rate-limited) |
| **Collection point** | College club, RWA, NGO drive | Scan citizen items in; keep stock | Org account |
| **Shelter / outreach org** | NGOs that run DUSIB shelters under contract, or outreach NGOs | Post needs ("40 clean blankets, 100 dinners by 9 PM"), confirm receipt | Org account |
| **Volunteer** | Vetted NGO volunteer with a bike or van | Accept tasks, pick up, deliver, upload proof | Invited by their org |
| **Coordinator** | NGO night-desk lead | Live map, queue, overrides, morning report | Org account |
| **Admin** | Us | Verify orgs | Admin |

**Trust rule:** the public can only **report** and **give**. Only volunteers vetted by an org get tasks involving people.

---

## 5. Flows

### 5.1 Give warmth: from a citizen's cupboard to a person (core)
1. **"Most needed now":** live totals from open needs: *"Tonight in South Delhi: 40 adult blankets, 15 child jackets (6–8 yrs)."*
2. **Photo check:** the donor takes 1–2 photos and picks a type.
   - **Bedrock Nova vision** returns facts only: `item_type, size (adult/child), condition (new/good/worn/torn), stains, quantity`.
   - **Rules in code** decide: accept / accept after washing / reject, with a kind message.
3. **Hand-off:**
   - **(a) Drop it off:** a map of collection points with opening hours and what each needs.
   - **(b) Request a pickup:** a time slot. Pickups are batched into a volunteer route once 5 or more cluster nearby or an item is urgent.
   - The donor's address is visible only to the assigned volunteer and is deleted after pickup.
4. **Item code and QR** (e.g. `GM-7K3P`), scanned at every hand-off (received → bundled → picked up → delivered). This is the chain of custody.
5. **"Your blanket GM-7K3P reached Kasturba Nagar shelter at 11:42 PM"** by SMS or email, with an optional face-blurred proof photo.

### 5.2 Blanket Run: stock to needs (the organisers' example idea)
1. **Stock** at each collection point: `available / reserved / delivered` per item and size.
2. **Needs** come from shelters and outreach orgs, and **can change at any time**.
3. **Match:** nearest stock, matching item and size, priority by urgency (people outside, temperature).
4. **Two volunteers, same bundle:**
   - When the task is created, a **DynamoDB transaction** moves stock from available to reserved, with the condition `available ≥ n`.
   - Claiming uses a **conditional write** (`offered → claimed`, with a version check). The second volunteer sees *"Already claimed by Team B"*.
5. **Need changes mid-route:**
   - A DynamoDB Stream triggers the re-planner, which works out the surplus on the van and re-matches it from the van's current position.
   - The volunteer is told: *"Drop 10 at Shelter 7. Take 20 to the outreach point at Nizamuddin (+6 min)."*
6. **Receipt** moves stock from reserved to delivered. The books always balance: available + reserved + delivered = received.

### 5.3 Wedding food: surplus to dinners, before the food is unsafe
1. **Offer:** a QR sticker in banquet kitchens or a link from the host. The caterer enters dishes, portions, veg or non-veg, cooked-at time and pickup-by time.
   - A **Hindi voice note** goes through Transcribe (hi-IN) and Bedrock extracts the fields; the caterer confirms them.
2. **Safety gate (code):**
   - **safe-until** = cooked-at + a window by food category and storage (configurable, conservative).
   - A checklist must be ticked: untouched kitchen surplus, covered.
   - Reject if it can't arrive with a 30-minute margin.
3. **Match** to open meal needs. Split large lots, never oversend.
4. **Dispatch** with **safe-until as the hard deadline**. If nobody takes it in time → `expired_unclaimed`, with the reason recorded.
5. **Receipt plus FSSAI record:**
   - The caretaker confirms quantity and condition.
   - A donation record in the format of Schedule 2 of the **FSSAI Surplus Food Regulations 2019** is created automatically (donor, recipient, date, items, quantity), downloadable as CSV or PDF.
   - Food tasks go only to orgs with an **FSSAI registration number**.
6. The donor gets: *"Your food fed about 58 people tonight."*

### 5.4 Street outreach: a person out in the cold
1. **Report:** photo, GPS location, optional note (QR posters, link, no login).
2. **Privacy:**
   - Rekognition DetectFaces, then a Lambda blurs the faces.
   - Only the blurred copy is kept. The raw upload is deleted by an S3 lifecycle rule after 1 day.
3. **Triage:**
   - Bedrock returns facts only: `person_visible, posture, covering, apparent_age_group, count`.
   - **Rules in code** compute risk from those facts plus temperature, wind and time of night, with reasons shown.
   - A **child** escalates immediately to the coordinator (Childline 1098 / police guidance).
4. **Merge duplicates:**
   - Two reports merge if they're within about 150 m and 45 min **and** the photos look similar (Titan multimodal embeddings, compared in S3 Vectors).
   - If unsure, they're marked "possible duplicate" for the coordinator.
5. **Official hand-off:** **"Call DUSIB 14461 / WhatsApp DUSIB"** buttons, pre-filled with the location. The case is flagged "handed to DUSIB".
6. **Warmth now:** the nearest vetted NGO volunteer goes with a **blanket and a meal from the van kit**. The volunteer may suggest the nearest shelter with space, using the occupancy snapshot as information only.
7. **Outcome:** `accepted shelter` / `declined, gave blanket and meal` / `not found` / `medical, called 102/108`.
8. **Follow-up:** after 60 minutes, the reporter or volunteer is asked "Did help arrive?" This records the response time that nobody publishes today.

### 5.5 Shared task workflow (Step Functions)
Every movement is a **task** (`pickup → drop`, with a deadline):
```
create (offered) → pick best volunteer (route-matrix ETA, capacity, vetted for task type)
  → notify (AppSync push + SNS SMS + Polly Hindi audio)
  → wait for callback (waitForTaskToken, 180 s)
      ├─ accepted → claimed (conditional write) → picked → delivered
      ├─ declined / timeout → next candidate (max 3)
      └─ none left / deadline close → escalate to coordinator
  → delivered → consume or release reservations → emit metrics + Events
```
**Bundling (Should):** when a task is offered, open tasks within 8 minutes of detour are proposed together. For example: 60 meals from a wedding → shelter → a person 400 m away.

### 5.6 Cold Night Mode
At 6 PM, EventBridge Scheduler pulls the forecast. If the minimum is below the threshold (e.g. 7°C):
- switch to Cold Night Mode;
- alert partner orgs;
- ask shelters and outreach orgs to refresh their needs;
- show the **hotspot layer** (count of past reports per geohash) for patrol planning.

### 5.7 The night's numbers: mismatch map and morning report
- **Mismatch map (Should):** street reports (where people are) overlaid on shelter occupancy from the DUSIB public snapshot (where beds are empty). For example, 210 people in a subway while nearby shelters are 20% full.
  - Framed as information that helps NGOs and advocates, **not blame**.
- **Morning report:** a Lambda computes every number. Bedrock only writes the wording in English and Hindi, and every number in its text is checked against the computed facts. Sent by SES. Donors get a thank-you version.

---

## 6. Hard parts and how we solve each

| # | Hard part | Solution | AWS |
|---|---|---|---|
| 1 | **Two volunteers, same bundle** (organisers' hard part) | Reservation transaction plus conditional claim | DynamoDB transactions and conditional writes |
| 2 | **Need changes mid-route** (organisers' hard part) | Stream-triggered re-planner reroutes the surplus from the van's position | DynamoDB Streams, Lambda, AppSync |
| 3 | Junk donations | AI describes the item; rules accept, ask for a wash, or reject | Bedrock Nova vision, Lambda |
| 4 | "Where did my blanket go?" | Item code and QR chain of custody; notification on delivery | DynamoDB (Events), SNS, SES |
| 5 | Home pickups are expensive | Batch into one route only once enough cluster or an item is urgent | Location Service (routes with waypoints), EventBridge Scheduler |
| 6 | Food goes bad | Safe-until rules; deadline-driven dispatch; honest "expired" outcome | Lambda, Step Functions |
| 7 | Food compliance | Automatic Schedule 2-style records; FSSAI-registered orgs only | Lambda, S3 |
| 8 | Is the report real, and how urgent? | AI gives facts only; rules in code decide, with reasons shown; review queue when unsure | Bedrock, Lambda |
| 9 | Privacy and dignity | Blur faces before storing; raw photo deleted after 1 day; addresses masked and deleted | Rekognition, S3 lifecycle |
| 10 | Five reports of one person | Distance and time window plus image similarity | DynamoDB GSI, Titan embeddings, S3 Vectors |
| 11 | Nobody responds | Offer → timeout → next → escalate | Step Functions (wait for callback) |
| 12 | Needs go stale | Every need carries its age; automatic "still needed?" pings; matcher penalises stale needs | DynamoDB, EventBridge Scheduler, SNS |
| 13 | Hindi-first users | Voice notes in; Hindi audio alerts out | Transcribe hi-IN, Polly Kajal |
| 14 | Poor network at night | PWA offline queue, synced later | Amplify, AppSync |
| 15 | Don't duplicate government | One-tap DUSIB hand-off plus "did help arrive?" follow-up | Lambda, SNS |
| 16 | Proving it works | Audit log → replay, metrics, morning report | DynamoDB, CloudWatch, SES |

---

## 7. Architecture

**Region:** us-east-1. **IaC:** AWS SAM (listed on the event page). **Frontend:** React + Vite PWA on Amplify Hosting, with MapLibre on Amazon Location maps. **Backend:** Python Lambdas.

```
          Amplify Hosting (PWA) · Cognito roles · Amazon Location maps
 donor · food donor · reporter · collection pt · shelter/outreach · volunteer · coordinator
                 │ REST (API Gateway)                ▲ live (AppSync subscriptions)
                 ▼                                   │
  Lambda API ── S3 raw ─► Rekognition blur ─► S3 blurred (raw deleted after 1 day)
             ── Bedrock Nova vision (item facts / person facts) ─► rule engines
             ── Titan multimodal embeddings ─► S3 Vectors (merging street reports)
             ── Transcribe hi-IN ─► Bedrock extraction (food, caretaker voice notes)
                 │
  DynamoDB: Orgs · Sites · Needs · Offers · Items · Tasks · Volunteers · Events
                 │ Streams
  Matcher / Re-planner Lambda ─► Step Functions task workflow
                                  ├─ Location route matrix / routes with waypoints
                                  ├─ SNS SMS + Polly Hindi audio
                                  └─ escalate to coordinator
  EventBridge Scheduler ─► Cold Night Mode · stale-need pings · pickup batching · 7 AM report (Bedrock + SES)
  CloudWatch dashboard ─► blankets delivered · meals rescued/expired · median time-to-help · double claims = 0
```

**Services:** Amplify, Cognito, API Gateway, Lambda, S3, Rekognition, Bedrock (Nova + Titan embeddings), S3 Vectors, Transcribe, Polly, DynamoDB (+Streams), Step Functions, Location Service, AppSync, EventBridge Scheduler, SNS, SES, CloudWatch.

### Data model
- **Orgs:** `orgId, name, type (outreach/shelter_operator/collection/food_recovery), darpanId, fssaiRegNo?, verified`
- **Sites:** `siteId, orgId?, kind (shelter/collection_point/van_kit/outreach_point), name, lat, lng, geohash, shelterType?, dusibCode?, capacity?, lastNightOccupancy?, occupancySnapshotAt?, stock{item:{available,reserved,delivered}}`
- **Needs:** `needId, type (items/meals/outreach), siteId|location, items{type,size,qty} | meals, deadline, urgency, status, updatedAt, mergedCount, risk, reasons[]`
- **Offers:** `offerId, type (food_lot/item_donation), donorRef, location|siteId, details (portions, safeUntil | itemCodes), status`
- **Items:** `itemCode, type, size, condition, aiFacts, decision, donorRef, currentHolder, status`
- **Tasks:** `taskId, needId, offerId?, pickup, drop, deadline, status, volunteerId, version, bundleId?`
- **Volunteers:** `volunteerId, orgId, vetted, vehicle, capacity, lat, lng, onShift, kit{blankets,meals}`
- **Events:** `entityId, ts, type, payload`, append-only. It drives chain of custody, replay and metrics.

---

## 8. Where the people and data come from

| Party | Real life | Joining | Demo |
|---|---|---|---|
| **Shelters** | DUSIB's public daily occupancy report: code, name, type, capacity, occupancy. No coordinates or API. Run by NGOs under contract. | The running agency registers as an org and posts needs. | Snapshot of **15–20 real shelters during the event, credited to DUSIB**, geocoded and checked by hand. **Never contact the real numbers.** |
| **NGOs** | Outreach NGOs (night patrols), Robin Hood Army chapters, FSSAI Save Food Share Food partners, Goonj centres, college NSS | **NGO Darpan ID**, checked by hand (it's self-declared and has no official API), plus an FSSAI number for food orgs. Orgs invite and vet their own volunteers. | 3 **fictional** orgs, 6 vans. No real names, logos or partnership claims. |
| **Citizen donors** | Households, students, RWAs | Phone OTP; QR posters at colleges and metro stations | A live donation in the video plus simulated donations |
| **Food donors** | Caterers, banquet halls, langars | QR kitchen sticker, link from the host | Simulated caterers plus one live voice note |
| **Reporters** | Public | QR posters, link | A live report plus simulated reports |

---

## 9. Scope

### MUST (end of Day 2)
- [ ] SAM stack plus Amplify PWA plus Cognito roles, **deployed on Day 1**.
- [ ] Data model, seed script (DUSIB snapshot shelters, 4 collection points, 3 orgs, 6 vans).
- [ ] **Give warmth:** "most needed", photo → AI facts → rules decision, item code and QR, drop-off map, scan-in at the collection point.
- [ ] Needs posting by shelters and outreach orgs, and the stock ledger.
- [ ] Unified matcher (deterministic, with an explanation string).
- [ ] Step Functions task workflow with timeout escalation.
- [ ] Reservation transaction plus conditional claim (**double claim impossible**).
- [ ] Wedding food offer, safe-until gate, deadline dispatch.
- [ ] Street report, blur, triage, DUSIB hand-off, outreach task with the van kit.
- [ ] Volunteer screen; coordinator live map (AppSync).
- [ ] **Replay simulator** through the real APIs at 20×, behind a "Replay a cold night" button.

### SHOULD (Day 3)
- [ ] Re-planning when a need changes mid-route (on camera).
- [ ] "Your blanket reached…" notification with the full chain of custody.
- [ ] Merging duplicate street reports (distance and time first, then S3 Vectors similarity).
- [ ] Hindi: Polly alerts, Transcribe voice notes.
- [ ] FSSAI record export.
- [ ] Stale-need pings, Cold Night Mode, hotspot layer.
- [ ] Mismatch map.
- [ ] CloudWatch dashboard plus morning report.
- [ ] "Did help arrive?" follow-up.

### COULD
- [ ] Batching home pickups into one route.
- [ ] Bundling several tasks into one trip.
- [ ] Optimal food split with a solver (OR-Tools).
- [ ] Hindi phone line (Connect + Lex).
- [ ] Strands Agents coordinator assistant.

### WON'T
- Bed allocation, WhatsApp API, native apps, money donations, more cities, government integrations.

**Cut rule (Saturday 10 AM):** if the MUST list isn't running end to end, protect **Give warmth + Blanket Run + food**. Shrink street outreach to report → blur → DUSIB hand-off → outreach task. Never demo what doesn't run.

---

## 10. Success criteria

1. **The replay runs unattended:**
   - 40 citizen donations, 60 street reports, 8 food lots, 12 needs, 4 collection points, 6 vans;
   - 3 hours of night compressed to about 9 minutes, with a 40-second cut for the video.
2. **Invariants shown on the dashboard:**
   - double claims = 0;
   - expired food delivered = 0;
   - stock ledger balances;
   - every item and case ends in a terminal state.
3. **Headline numbers:**
   - blankets delivered;
   - meals rescued vs expired;
   - median time-to-help;
   - % of street reports that were duplicates;
   - reroutes after a need changed;
   - declined-shelter-but-helped count.
4. Each flow can be shown live in **under 30 seconds**, plus both Blanket Run hard parts on camera.
5. A **public no-login demo URL**. The replay uses **cached AI outputs**, so there's no credit burn or quota risk.
6. A README with:
   - the problem with sources, and the architecture;
   - how to run it, and the hard parts solved;
   - AI tools used, and data credits (DUSIB);
   - limitations.
7. Every teammate owns visible modules in the commit history (for the Amazon fast-track).

---

## 11. Risks and caveats

| Risk | Mitigation |
|---|---|
| Overlap with the government | No bed allocation. One-tap DUSIB hand-off. Never use DUSIB branding. The name changed from "Raat Basera" because the official app is called "Rain Basera". |
| Food rescue and blanket drives exist separately | The novelty claim is the **combination** plus proof of delivery. Say "we didn't find…", never "first ever". |
| Safety of vulnerable people | Only vetted volunteers get tasks involving people. Children escalate. Prefer women volunteers for women-in-need cases (Could). |
| Food safety and liability | Untouched surplus only; checklist; conservative, configurable windows (FSSAI Schedule 1 limits not yet verified); receipt check; disclaimer. |
| Fake reports and junk donations | Rate limits; reports without a photo marked unverified; review queue; AI-plus-rules donation check. |
| Privacy (DPDP Act 2023) | Minimal data, blurred faces, raw photos and addresses deleted, masked contacts, consent text. |
| DUSIB data licence unclear, and its figures are disputed | Credit it, label it as a snapshot, ask organisers on Discord, never message the listed contacts. |
| Disputed statistics | Quote with the source and "NGO count, disputed". |
| AWS cost and quota | Cached AI in the replay, Nova Lite for triage, a $10 billing alarm, early credit request. |
| Scope (4 flows, 16 services, 88 hours) | One engine; strict MUST / SHOULD / COULD; Saturday 10 AM cut; Saturday 4 PM freeze. |

---

## 12. Team split (4 people; adjust)

| Person | Owns | AWS |
|---|---|---|
| **P1: Core engine** | Data model, matcher, re-planner, task workflow, transactions and conditional writes | DynamoDB, Step Functions, Lambda, Location |
| **P2: AI and ingest** | Item check, street triage and blur, merging duplicates, voice in and out, food extraction, morning report | Bedrock, Rekognition, S3 Vectors, Transcribe, Polly, SES |
| **P3: Frontend** | PWA role screens, QR scan, coordinator map, mismatch map, offline queue | Amplify, Cognito, AppSync, Location maps |
| **P4: Infra, data and story** | SAM, deploys, DUSIB snapshot and seed data, replay simulator, CloudWatch, README, diagram, **video** | SAM, CloudWatch, EventBridge |

With 2–3 people, merge P4 into P1 and P3, and move the mismatch map, the follow-up and the FSSAI export to COULD.

---

## 13. 88-hour plan

| When | Goal |
|---|---|
| **Thu 8 AM–2 PM** | Fresh repo, SAM skeleton deployed, Amplify live, data model committed, seed data loaded |
| **Thu 2 PM–midnight** | Give warmth intake (photo → facts → decision → code); street report → blur → triage; map shows sites |
| **Fri** | Matcher + task workflow + reservation and claim; volunteer screen; live map; food offer + safe-until. **End of Friday: one blanket, one food lot and one outreach case run end to end** |
| **Sat until 10 AM** | Replay simulator v1. **Cut checkpoint.** |
| **Sat until 4 PM** | Re-planner, chain-of-custody notifications, merging duplicate reports, Hindi voice, CloudWatch, morning report. **4 PM feature freeze.** |
| **Sat evening** | Bug bash with the replay on loop; cache AI outputs; README; architecture diagram |
| **Sun until 6 PM** | Record from noon, edit the video, writeup, check the YouTube link while signed out |
| **Sun 9 PM** | **Submit** (3 hours of buffer) |

> Note: Dec 17, 2026 is a Thursday, and the event closes Sunday Dec 20 at midnight IST.

---

## 14. 3-minute video script

| Time | Scene |
|---|---|
| 0:00–0:15 | 4°C, 1:30 AM. "Delhi's shelters were 21% full last night. 210 people slept in one hospital subway. Beds aren't the problem. Warmth not reaching people is." (on screen: sources) |
| 0:15–0:40 | Aditi gives a blanket: "most needed: adult blankets", photo, AI check "good, adult, accepted", code GM-7K3P, drop-off point. |
| 0:40–1:05 | A caterer's Hindi voice note becomes 80 meals, safe until 2:30. The matcher's explanation appears. A street report comes in: face blurred, risk HIGH with reasons, "Call DUSIB 14461", an NGO van dispatched with a blanket and a meal. |
| 1:05–1:35 | **Blanket Run hard parts:** a simultaneous claim gets "Already claimed"; a shelter cuts its need mid-route and the van is rerouted. |
| 1:35–2:05 | One van, one trip: meals → shelter → a person nearby who declines the shelter but gets a blanket and a meal. |
| 2:05–2:30 | "Replay a cold night" at 20×. Dashboard: blankets delivered, meals rescued, median time-to-help, 0 double claims, 0 expired food delivered. Mismatch map. |
| 2:30–2:50 | Architecture diagram, Step Functions graph, CloudWatch dashboard, Hindi morning report. |
| 2:50–3:00 | Aditi's phone: "Your blanket GM-7K3P reached Kasturba Nagar shelter at 11:42 PM." **"Garmahat. The city has enough warmth. We move it."** |

---

## 15. Before Dec 17 (allowed: planning, learning and practice only)

- [ ] Every member: student verification on AWS Builder Center **before Dec 17, 8 AM IST**, tour registration, and **check-in** on the event page.
- [ ] AWS account (us-east-1), billing alarm, Bedrock model access, event credit request.
- [ ] Practise in **throwaway sandboxes** (delete afterwards):
  - Step Functions waitForTaskToken;
  - DynamoDB TransactWriteItems with conditions;
  - Rekognition plus blur;
  - Nova vision with JSON output;
  - AppSync subscriptions;
  - Location route matrix;
  - S3 Vectors;
  - Transcribe hi-IN;
  - Polly Kajal.
- [ ] Paper sketches of the role screens.
- [ ] Ask on Discord:
  - Are pre-event design docs and sketches fine?
  - Is a DUSIB public data snapshot OK with credit?
- [ ] Still to verify:
  - the Rain Basera app's current features;
  - FSSAI Schedule 1 time and temperature limits;
  - one dated wedding-food-waste source.
- [ ] Confirm the name **Garmahat** (alternatives: Sardi Saathi, Kambal Express).

## 16. Left to the builders
- Exact risk weights, safe-until windows and item-condition rules.
- Greedy matching vs a solver for food splits (start greedy).
- UI styling.
- Simulator script content (realistic, labelled as simulated).
