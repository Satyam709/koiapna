<div align="center">

<img src="./web/public/mark.svg" width="72" alt="">

# KoiApna · कोई अपना

**The city has enough warmth. We move it.**

KoiApna ("someone of your own") takes spare blankets, wedding food and volunteers' time<br>
to people sleeping outside tonight, **and proves it arrived.**

[**Open the live app**](https://dev.dasbsc331cnsj.amplifyapp.com) · [Try it in 5 minutes](#try-it) · [How it works](#how-it-works) · [Architecture](./docs/architecture.md) · [Research](./docs/research.md)

Built for the WeMakeDevs × AWS **Winter Hacks**, 17–20 December 2026

</div>

<img src="./docs/images/screens/home-desktop.png" alt="KoiApna home page: Share warmth tonight">

## The problem

On a cold December night in Delhi, 30 government shelters were about **21% full**. The same night, **210 people** slept in one hospital subway with an official capacity of zero. ([sources](./docs/research.md))

Beds are not the main gap. Many people avoid shelters because of theft, distance or demands for ID. Meanwhile blankets sit in cupboards, wedding food is thrown away at midnight, and NGOs coordinate night patrols by hand.

**KoiApna takes warmth to where people are.** It doesn't compete with the government's rescue service: every street report offers a one-tap hand-off to the official 14461 helpline, while a vetted volunteer brings a blanket and a meal.

## What it does

| | Flow | What happens |
|---|---|---|
| 🧣 | **Give warmth** | Photograph a blanket. AI describes it, rules decide whether to accept it, and you get a code that tracks it from your hands to the shelter. |
| 🚐 | **Blanket run** | Stock is matched to live shelter needs. If a need changes mid-route, the van is redirected. |
| 🍲 | **Food rescue** | A caterer fills in a form or speaks in Hindi. Every delivery races a safe-until deadline, and late food is never delivered. |
| 📍 | **Street report** | Anyone can report a person in the cold, with no login. Faces are blurred before a photo is stored, and risk is scored with visible reasons. |

All four run on **one engine**: a *need* is matched to an *offer* and moved by a *task*.

<table>
<tr>
<td align="center" valign="top"><img src="./docs/images/screens/give-warmth-en.png" width="200" alt="Blanket photo accepted, with the detected facts"><br><sub>AI item check</sub></td>
<td align="center" valign="top"><img src="./docs/images/screens/street-report-en.png" width="200" alt="Street report with risk and helpline hand-off"><br><sub>Street report</sub></td>
<td align="center" valign="top"><img src="./docs/images/screens/volunteer-en.png" width="200" alt="Volunteer task with pickup and destination"><br><sub>Volunteer task</sub></td>
<td align="center" valign="top"><img src="./docs/images/screens/home-hi.png" width="200" alt="Home page in Hindi"><br><sub>Every screen in Hindi</sub></td>
</tr>
</table>

<img src="./docs/images/screens/coordinator.png" alt="Coordinator dashboard with the night's numbers and a live map of Delhi">
<p align="center"><sub>The coordinator's night desk. Screenshots use fictional sample data.</sub></p>

## Does it work? We replayed a whole night

One command plays three hours of a cold night through the real API: **40 donations, 60 street reports, 8 food lots, 12 needs and 6 vans**. Volunteers decline, ignore offers and race for the same task, and one shelter halves its need while the van is on the road.

On 20 December we ran it twice in a row on AWS, at 20× speed. Both runs finished with:

| Double claims | Expired food delivered | Stock ledger | Items or cases left unresolved |
|:---:|:---:|:---:|:---:|
| **0** | **0** | **Balanced** | **0** |

## Try it

### In the browser, no login

Open the [live app](https://dev.dasbsc331cnsj.amplifyapp.com) and switch to हिन्दी at any time.

1. **Give warmth:** upload a photo of a blanket or jacket, then one of something else. Real AI checks it in a few seconds.
2. **Food rescue:** offer a dish, or record "दाल चावल, चालीस लोगों का खाना" and let it fill in the form.
3. **Street report:** enter a Delhi location such as `28.59, 77.22` and see the risk and its reasons.

> [!WARNING]
> On the live app, **Call DUSIB** and **WhatsApp DUSIB** open the real government helpline. Please don't contact it while testing.

### Every role on your computer, no AWS account

This runs the real engine in memory, with sample data and saved AI answers. You need Python 3.12 and Node 22.12 or newer.

```bash
# Terminal 1: the API
make venv && make -C services/core install
TIME_SCALE=20 make -C services/core local

# Terminal 2: the web app, on http://localhost:5173
cd web && npm ci
VITE_API=live VITE_API_URL=http://localhost:8787 npm run dev
```

Staff screens ask for a sign-in. Under **Use a Cognito ID token**, paste one of these:

| Role | Screen | Token |
|---|---|---|
| Coordinator | `/coordinator` | `dev:coordinator:org_01` |
| Volunteer | `/volunteer` | `dev:volunteer:vol_02` |
| Shelter or NGO | `/needs` | `dev:org:org_02` |

### Replay the night yourself

```bash
make venv && make -C sim install
make -C sim night
```

It plays all three hours in memory and prints the four checks above.

## How it works

[![KoiApna on AWS](./docs/images/architecture.png)](./docs/architecture.md)

| Hard problem | How we solved it | AWS |
|---|---|---|
| Two volunteers claim the same bundle | One conditional write picks the winner, and stock is reserved in the same transaction | DynamoDB transactions |
| A need changes while the van is moving | A stream wakes the re-planner, which trims, reroutes or returns the load | DynamoDB Streams, Lambda |
| Nobody answers | Offer, wait 180 seconds, try the next volunteer, then escalate to a person | Step Functions callbacks |
| Food becomes unsafe | Safe-until is a hard deadline, checked at matching and again at delivery | Lambda, EventBridge Scheduler |
| Five reports of one person | Distance, time and photo similarity flag likely duplicates, and a person confirms | S3 Vectors |
| Privacy | Faces are blurred before storing, and raw photos are deleted after a day | Lambda, S3 lifecycle |
| Poor signal at night | Pickups and deliveries queue on the phone and sync in order | Amplify-hosted PWA |

**AI describes, code decides.** Models only report facts such as "adult blanket, torn". Plain rules make every decision and show their reasons. If the AI fails, the item goes to a person, and nothing is blocked.

More detail, with links to the code: [docs/architecture.md](./docs/architecture.md).

## Repository

| Folder | What's inside |
|---|---|
| [`web/`](./web) | React app for donors, volunteers, NGOs and coordinators, in English and Hindi |
| [`services/core/`](./services/core) | The engine: API, stock ledger, matching, task workflow, re-planner |
| [`services/ai-vision/`](./services/ai-vision) | Photo checks, street triage, face blur |
| [`services/ai/`](./services/ai) | Hindi voice, duplicate detection, morning report, coordinator assistant |
| [`contracts/`](./contracts) | Shared models, OpenAPI spec, events and fixtures |
| [`sim/`](./sim) | The cold-night replay |
| [`data/`](./data) | Shelter snapshot and its [credits](./data/CREDITS.md) |
| [`infra/`](./infra), [`integration/`](./integration) | Shared AWS stack and dashboard, end-to-end tests |

Run every test with `make test`: about 840 Python tests and 108 web unit tests, plus 91 browser tests (see [`web/`](./web)).

**About the name:** we began as Garmahat ("warmth") and renamed the project because others already use that name. It remains our internal codename in packages and AWS resources.

## Limits we know about

- **Pilot data:** the NGOs, vans and needs are fictional. Shelter details are a credited DUSIB snapshot, and we are not affiliated with DUSIB.
- **Messages:** SMS and email are built but not switched on for public numbers.
- **Food safety:** safe-until times are cautious placeholders until they are checked against FSSAI Schedule 1.
- **Duplicate reports:** similar photos are flagged for a person and never merged on looks alone.
- **Hindi voice:** 3 of 5 test recordings gave the right dishes and portions, so donors always confirm the draft.
- **Home pickups:** requests are saved, but no van is sent yet.

## Team

| | Built |
|---|---|
| **Satyam** | Core engine, shared contracts, AWS infrastructure, integration |
| **Jayant** | Web app: field screens and coordinator console |
| **Aditya** | AI vision, face blur, shelter data, dashboard |
| **Venkatesh** | Hindi voice, duplicate detection, coordinator assistant, metrics, replay |

**AI tools:** we used Claude for coding and documentation, and AI-generated street photos for testing, so nobody sleeping outside was photographed. In the app, models run through OpenRouter, with Amazon Transcribe and Polly for Hindi speech.
