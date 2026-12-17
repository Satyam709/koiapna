# Garmahat: what changed from the first plan, and why

Decision log, 2026-12-15. This is the record of how the plan evolved and what we decided at each step.

- Final design: [`docs/superpowers/specs/2026-12-15-garmahat-design.md`](../docs/superpowers/specs/2026-12-15-garmahat-design.md)
- Evidence and sources: [`reports/Garmahat research and feasibility.md`](./Garmahat%20research%20and%20feasibility.md)

Two rounds of fact-checking changed the plan. The shared technical engine stayed; the name, the rescue flow, and the blanket flow changed.

---

## The core idea now

**Garmahat** ("warmth") gets a city's spare warmth — citizen-donated blankets, wedding surplus food, and vetted volunteers' time — to the people sleeping outside tonight and to the NGO-run shelters that ask for it, **and proves it arrived**.

It does **not** compete with the government's rescue system. A street report hands off to DUSIB's 14461 helpline with one tap, while the nearest vetted NGO volunteer brings a blanket and a meal. We lead with **warmth logistics**, not rescue.

> Delhi has empty beds and a rescue van. What it doesn't have is a way to move the city's spare warmth (blankets in cupboards, food from weddings, volunteers' time) to the people actually outside tonight, and to prove it arrived.

Three things we didn't find anyone doing:

1. **Giving actual items, driven by need, with proof of delivery** — a citizen's blanket is matched to a live need and tracked until it is handed over.
2. **One shared dispatch for many small NGOs** — no duplicate trips, no double claims, hard deadlines for food, instead of ten WhatsApp groups.
3. **Measuring the night** — where people are compared with where beds are empty, time to help, and how many refused shelter but still got warmth, in a morning report.

---

## Before vs after at a glance

| Area | First plan ("Raat Basera") | Now ("Garmahat") | Why it changed |
|---|---|---|---|
| **Name and positioning** | Raat Basera; rescue-led platform, "no one should spend a winter night outside while a bed, a meal and a blanket are 3 km away" | Garmahat; warmth-logistics platform that complements the government | DUSIB's official rescue app is called **Rain Basera**; our old name was almost identical |
| **Core job** | Rescue a person into a shelter bed; food and blankets as the other two flows | Move blankets, food and volunteer time to where people are; hand rescue off to DUSIB | Evidence showed beds are mostly empty while people sleep elsewhere; bed matching also duplicated DUSIB |
| **Rescue flow → street outreach** | Reporter → blur → triage → match nearest shelter with a free bed → volunteer takes person to shelter → decrement bed | Reporter → blur → triage → **one-tap DUSIB hand-off** → NGO volunteer brings a blanket and a meal → **"Did help arrive?" follow-up** after 60 minutes | Shelter admission is run by government-contracted agencies; we can't make a shelter admit anyone |
| **Shelter beds** | Tracked live: `bedsTotal`, `bedsFree`, `bedsUpdatedAt`; caretakers update counts; stale-bed pings | **Removed from core.** Bed allocation is an explicit non-goal | Beds are not the bottleneck; maintaining a booking inventory we don't control would be fiction |
| **Shelter data** | "Public list if available — verify before Dec 17" | Verified **DUSIB public daily occupancy report**; snapshot of 15–20 real shelters, credited, geocoded by hand; read-only map layer | The report exists and is updated daily, but has no coordinates, no API, and disputed figures |
| **Blankets** | Collection-point stock → shelter requests only (organiser's Blanket Run) | **Two flows:** (1) **Give warmth** — a citizen gives their own blanket from home, with photo check, QR tracking and delivery notification; (2) **Blanket Run** — stock to changing needs | Citizen donation was missing from the first plan and is a gap in what exists (Donatekart/give.do are money; Goonj is drop-off) |
| **Food** | Offer → safe-until gate → match → dispatch → receipt | Same, plus **FSSAI-registered orgs only** and **automatic Schedule 2-style donation record** per delivery | FSSAI's 2019 surplus food regulations require registration and donation records |
| **NGO verification** | Darpan ID → admin approves (treated as verification) | Darpan ID checked **by hand** (self-declared, no API) plus FSSAI number for food orgs | Research showed the Darpan ID is not proof of vetting |
| **Hard parts highlighted** | 12 hard parts, centred on rescue risk, dedup and bed matching | 16 hard parts, including junk donations, "where did my blanket go?", home-pickup cost, food compliance, and not duplicating government | Followed the new flows and the evidence |
| **Cut rule (Sat 10 AM)** | If behind, cut blankets to manual assignment; protect rescue + food | If behind, protect **Give warmth + Blanket Run + food**; shrink street outreach to report → blur → DUSIB hand-off → outreach task | Blankets and food are now the differentiated core, not the side flow |
| **Data model** | `Sites` had bed fields; `Needs` type included `rescue`; no `Items` table | Bed fields removed; DUSIB snapshot fields added; **new `Items` table**; `Offers` adds `item_donation`; `Needs` types are `items / meals / outreach` | Matches the new flows and chain of custody |
| **Demo opening** | "30 people outside, 80 meals spoil, 200 blankets sit, who goes where?" | "Delhi's shelters were 21% full last night. 210 people slept in one hospital subway. Beds aren't the problem. Warmth not reaching people is." Then a student donates a blanket | Grounded in the evidence we verified; opens with the citizen donation flow |
| **Timeline** | Planned Wed–Sun | Corrected to **Thu Dec 17 – Sun Dec 20** | Dec 17, 2026 is a Thursday |

---

## The decisions, one by one

### 1. Rename to Garmahat and stop competing with the government

**First assumption:** DUSIB's rescue helpline and app were unverified; the plan positioned us as an NGO night-desk layer but still built a rescue core.

**What we found:**
- DUSIB runs the **Rain Basera** app (launched 2015), a 24×7 control room on **14461** and WhatsApp **9871013284**, and GPS rescue vans 10 PM–4 AM.
- **No public results:** no season totals, control-room call counts or response times. The only published rescue figure is about **75 people near AIIMS** (Jan 2026). App usage isn't published; the Play Store page couldn't be fetched, and you saw very few reviews.
- We cannot prove the app is "just for show", so we don't claim it. We design so we don't depend on it, and we don't attack it.

**Decision:**
- Rename **Raat Basera → Garmahat** to avoid confusion with the official app.
- Every street report gets a one-tap **"Call DUSIB 14461 / WhatsApp DUSIB"** hand-off, pre-filled with the location, and a "handed to DUSIB" flag.
- Never use DUSIB branding or present Garmahat as an official service.

### 2. Drop bed matching and bed allocation

**What the first plan did:** the rescue flow matched a person to the nearest suitable shelter with a fresh free bed (men's / women's / family), tracked `bedsTotal`, `bedsFree`, `bedsUpdatedAt`, pinged caretakers for stale counts, and decremented a bed on drop-off.

**What we found:**
- **Empty beds, people elsewhere:** on the night of 14 Dec 2026, the first 30 permanent shelters on DUSIB's own report held **1,064 people in 4,990 places — about 21% full**. One shelter had 10 people in 540 places. (Caveats: column meanings inferred, early winter.)
- **Overflow where people actually are:** the **AIIMS–Safdarjung subway**, listed capacity 0, held **210 people**; tents near hospitals were over capacity. In Jan 2026 the **Delhi High Court** ordered hospital subways turned into shelters.
- **Why people avoid shelters:** demands for ID or a phone number (despite DUSIB saying they aren't required), theft, lice and bedbugs, fights, distance.
- About **1,167 people refused repeated rescue attempts** (older figure); NGOs say rescue-and-drop fails because people return the next day.
- Shelter admission is handled by government-contracted agencies with police and ID rules. We can't make a shelter admit anyone.

**Decision:**
- Remove bed matching and bed booking from the plan. Make it an explicit non-goal.
- Shelters become **destinations for supplies** (blankets, meals) run by the NGO organisations that post needs and confirm receipt.
- The DUSIB occupancy report becomes a **credited read-only snapshot layer** and powers a "mismatch map" (where people are vs where beds are empty) as a Should-have.

**Effect on scope:** bed matching was roughly **15–20% of the engineering**. About **80–85% remains**, and it is the differentiated part: Give warmth, Blanket Run, wedding food, street outreach, and the shared task engine.

### 3. Make "warmth where people are" the core, with four flows on one engine

The first plan had three flows: rescue (person → bed), food, blankets (stock → shelter). The final plan has **four flows** on the same **need → offer → task** engine:

1. **Give warmth** — citizen's own blanket or jacket → collection point → live need → delivery notification.
2. **Blanket Run** — stock at collection points → shelter/outreach needs that can change mid-route.
3. **Wedding food** — surplus food offer → safe-until deadline → meal needs → FSSAI record.
4. **Street outreach** — report of a person outside → blur → triage → DUSIB hand-off + volunteer brings blanket and meal → follow-up.

**Why:** this is the gap the evidence points to, it doesn't duplicate the government, and the flows still reinforce each other (one van trip can carry blankets and food to a shelter, then reach a person nearby who declines shelter but accepts warmth). "Declined shelter, gave blanket and meal" is a first-class, measured outcome instead of a side note.

### 4. Add citizen blanket donation ("Give warmth") from the ground up

**Requested:** a normal person donating a blanket should be part of the base product, not an extension.

**What the research showed:** existing blanket efforts are mostly **money donation** sites (Donatekart, give.do, Milaap) or **drop-off centres** (Goonj). We found **no** service that matches a citizen's actual item to a live need tonight and shows the donor where it went.

**What was added to the spec:**
- **"Most needed now"** — live totals from open needs, e.g. "Tonight in South Delhi: 40 adult blankets, 15 child jackets."
- **Photo check** — Bedrock Nova vision returns facts only (`item_type, size, condition, stains, quantity`); rules in code decide accept / ask to wash / reject.
- **Drop off or request pickup** — map of collection points, or a pickup slot batched into a volunteer route; donor address masked and deleted after pickup.
- **Item code and QR** (e.g. `GM-7K3P`) scanned at every hand-off: received → bundled → picked up → delivered. This is the chain of custody.
- **"Your blanket GM-7K3P reached Kasturba Nagar shelter at 11:42 PM"** — SMS or email notification, optional face-blurred proof photo.
- New **Citizen donor** role, an **`Items` table**, and new hard parts: junk donations, "where did my blanket go?", and the cost of home pickups.

### 5. Turn compliance and verification into features

The first plan listed these as caveats to look up. After research they became concrete rules in the design:

| Topic | What we found | What we changed |
|---|---|---|
| **Food donation (FSSAI 2019 regulations)** | Good-faith donors are protected; distribution agencies **must register with FSSAI**; **Schedule 2 donation records** are required. Exact Schedule 1 time/temperature limits still unverified. | Food tasks go only to orgs with an FSSAI registration number; every delivery auto-generates a Schedule 2-style record (CSV/PDF). Safe-until windows stay conservative and configurable until limits are confirmed. |
| **NGO Darpan** | Public search, IDs are **self-declared**, no official API. | Orgs enter a Darpan ID; an admin checks it by hand. We don't present it as proof of vetting; volunteers are vetted by their own org. |
| **DUSIB occupancy data** | Public, refreshed daily, per-shelter code/name/capacity/occupancy, **no coordinates, no API**, figures disputed by NGOs. | Snapshot 15–20 real shelters during the event, credit DUSIB, geocode and check by hand. Never message the listed contact numbers. Ask organisers on Discord about reuse terms. |
| **Death figures** | NGO (CHD/NFHHR) counted **474 homeless deaths** between 15 Nov 2024 and 10 Jan 2025; **DUSIB disputes** that cold caused them. | Always quote as "NGO count, disputed", with the source. |
| **Novelty claim** | Food rescue and blanket drives exist separately; nothing matched the combination we're building. | Say "we didn't find…", never "first ever"; don't claim partnerships. |

### 6. Make the system measure the night

**First plan:** dashboard with median report-to-pickup time, meals, blankets, duplicates, reroutes, invariants.

**Final plan adds:**
- **"Did help arrive?" follow-up** 60 minutes after a street report, to record the response time nobody publishes.
- **Mismatch map** — street reports overlaid on shelter occupancy, framed as information for NGOs and advocates, not blame.
- **Updated headline metrics** — blankets delivered, meals rescued vs expired, median time-to-help, % duplicate reports, reroutes after a need changed, and **declined-shelter-but-helped count**.
- Morning report still computes all numbers in Lambda and uses Bedrock only for wording in English and Hindi.

---

## What deliberately stayed the same

- **One engine:** every flow is still a **need** matched to an **offer** and moved by a **task** — approach A from the first plan.
- **AWS stack (~16 services):** Amplify, Cognito, API Gateway, Lambda, S3, Rekognition, Bedrock (Nova + Titan embeddings), S3 Vectors, Transcribe, Polly, DynamoDB (+Streams), Step Functions, Location Service, AppSync, EventBridge Scheduler, SNS, SES, CloudWatch; region us-east-1; SAM; React + Vite PWA; Python Lambdas.
- **The two organiser-written Blanket Run hard parts:** stock reservation transaction + conditional claim (double claim impossible); DynamoDB Stream-triggered re-planner when a need changes mid-route.
- **Step Functions task workflow:** offer → 180 s wait-for-callback → next candidate → escalate to coordinator.
- **Privacy and safety:** face blur with raw photo deleted after 1 day; only vetted org volunteers get tasks involving people; children escalate (Childline 1098 / police); contacts masked.
- **Hindi-first:** Transcribe hi-IN voice notes in, Polly Kajal audio alerts out.
- **Other retained pieces:** duplicate-report merging (geohash/time + Titan embeddings in S3 Vectors), Cold Night Mode, replay simulator at 20× through the real APIs, cached AI outputs in the public replay, no-login public demo, morning report, 4-person team split, 88-hour plan shape, 3-minute video format.
- **Process rules:** no product code before 8 AM IST Dec 17; submission in a fresh repo created after kickoff; pre-event work is planning, learning and throwaway sandbox practice only.

---

## What we rejected

| Rejected | Why |
|---|---|
| Rescue-and-bed allocation as the core | Duplicates DUSIB's official rescue system and depends on beds/admissions we don't control. Evidence shows the shortage is not beds. |
| Maintaining our own live shelter occupancy ledger | Caretakers updating beds is work we can't rely on, and admission is government-run. DUSIB's public snapshot is enough context. |
| Three separate modules on one dashboard | Roughly 3× the work with only cosmetic integration. |
| Treating NGO Darpan ID as verified trust | The ID is self-declared and there is no API to check it. |
| Claiming the Rain Basera app "doesn't work" | We can't prove it; its usage data isn't public. Hand off to it and stay complementary. |

---

## Still open (not resolved by research)

- **Rain Basera app's current features and real usage** — Play Store page couldn't be loaded; your own look at its few reviews is the best evidence so far. Doesn't block the build.
- **FSSAI Schedule 1 exact time and temperature limits** — keep safe-until windows configurable and conservative until checked.
- **DUSIB data reuse licence** — ask on the WeMakeDevs Discord; in the meantime use a credited snapshot.
- **Feeding India wedding pickup status in 2026** — unconfirmed; not critical.
- **One dated wedding-food-waste source** for the video opening.
- **Confirm the name Garmahat** (alternatives: Sardi Saathi, Kambal Express).
- **Team size and each person's strongest skill** — the plan currently assumes 4 people; with 2–3, several Should items move to Could.
