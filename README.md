# Garmahat

**Garmahat** ("warmth") moves a city's spare warmth to the people sleeping outside tonight, and to the NGO-run shelters that ask for it, **and proves it arrived**. The warmth comes from citizen-donated blankets, wedding surplus food and vetted volunteers' time.

It does not compete with the government's rescue system. A street report hands off to DUSIB's 14461 helpline with one tap, while an NGO volunteer brings a blanket and a meal.

Built for the WeMakeDevs × AWS **Winter Hacks** (Dec 17–20, 2026). All code in this repository is written during the event. The `docs/` and `reports/` folders hold the design and planning done before the start, which the rules allow ("learning, planning and practice before it starts are fine").

**Try it (dev):** https://dev.dasbsc331cnsj.amplifyapp.com

## Architecture

[![Garmahat AWS architecture](./docs/images/architecture.png)](./docs/architecture.md)

How it works, and what is live today: [docs/architecture.md](./docs/architecture.md).

## Screens

Screenshots use fictional sample data.

<img src="./docs/images/screens/home-desktop.png" width="820" alt="Home page on desktop">

| Home | Give warmth | Street report | Volunteer |
|---|---|---|---|
| <img src="./docs/images/screens/home-en.png" width="200" alt="Home, English"> | <img src="./docs/images/screens/give-warmth-en.png" width="200" alt="Give warmth, English"> | <img src="./docs/images/screens/street-report-en.png" width="200" alt="Street report, English"> | <img src="./docs/images/screens/volunteer-en.png" width="200" alt="Volunteer task, English"> |
| <img src="./docs/images/screens/home-hi.png" width="200" alt="Home, Hindi"> | <img src="./docs/images/screens/give-warmth-hi.png" width="200" alt="Give warmth, Hindi"> | <img src="./docs/images/screens/street-report-hi.png" width="200" alt="Street report, Hindi"> | <img src="./docs/images/screens/volunteer-hi.png" width="200" alt="Volunteer task, Hindi"> |

**Coordinator dashboard**

<img src="./docs/images/screens/coordinator.png" width="820" alt="Coordinator dashboard with night metrics and a live map of Delhi">

## Team

| Person | Owns | Plan |
|---|---|---|
| Satyam | Core backend (API, ledger, claims, matcher, Step Functions), shared infra, integration, video | [docs/team/satyam.md](./docs/team/satyam.md) |
| Jayant | Web app: field screens and coordinator console | [docs/team/jayant.md](./docs/team/jayant.md) |
| Aditya | AI vision (item check, triage and face blur, replay cache), shelter data, dashboard | [docs/team/aditya.md](./docs/team/aditya.md) |
| Venkatesh | AI language, voice and agents (dedup, Hindi voice, morning report, Strands agent), metrics, replay simulator | [docs/team/venkatesh.md](./docs/team/venkatesh.md) |

## Read in this order
1. [What changed and why](./reports/What%20changed%20and%20why.md): how the idea evolved and what the core idea is now.
2. [Design spec](./docs/superpowers/specs/2026-12-15-garmahat-design.md): flows, hard parts, architecture, data model, scope.
3. [Team implementation plan](./docs/superpowers/plans/2026-12-16-garmahat-team-plan.md): **global constraints, shared contracts (Task 0), merge gate, quality bar, dependency map**.
4. **Your own plan** in `docs/team/` (table above).
5. [Research and feasibility](./reports/Garmahat%20research%20and%20feasibility.md): the evidence and sources.

## Working rules
- **Contracts first.** All four agree `contracts/` together (Thu 11:30–14:00 IST). After that, only PRs approved by every affected owner can change them.
- **One branch per task** (`<name>/<TASK-ID>-<slug>`, e.g. `satyam/CORE-3-intake`). Merge to `main` only through a PR that passes the **merge gate** (team plan §0).
- **Test against fakes, not each other:** `FakeAiClient`, MSW, Prism, fixture event logs.
- **Integration checkpoints:** Thu 20:00 (shifted +3.5 h), Fri 13:00, Fri 20:00, Sat 10:00 (cut), Sat 16:00 (freeze). **Submit Sun 21:00 IST.**
- Use only fictional orgs and people. Never message a real number. Blur faces before storing. Credit the DUSIB data snapshot.

## Repo layout (being built)
```
contracts/   shared models, OpenAPI, events, fixtures      (all)   ← ready: start at contracts/README.md
services/core/   API + engine                            (Satyam; CORE-8 Venkatesh) ← deployed to dev: services/core/README.md
services/ai/     AI Lambdas: language, voice, dedup, assistant (Venkatesh) ← deployed to dev: services/ai/README.md
services/ai-vision/  AI Lambdas: item check, triage, blur (Aditya) ← deployed to dev: services/ai-vision/README.md
web/             PWA + coordinator console               (Jayant) ← deployed to dev: web/README.md
infra/           shared SAM stack, CI                     (Satyam) ← deployed to dev (ap-southeast-2)
data/            DUSIB snapshot + seed                    (Aditya)
sim/             replay simulator + AI cache              (Venkatesh)
docs/, reports/  design and plans
```
