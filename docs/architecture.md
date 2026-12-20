# Architecture

![Garmahat AWS architecture](./images/architecture.png)

Editable version: [architecture.svg](./images/architecture.svg). Dev runs in `ap-southeast-2`.

## How a night works

1. **Someone gives or asks.** The web app (Amplify) calls API Gateway. Public forms need no login; staff routes check a Cognito ID token and role.
2. **AI reads the input.** The core API calls the AI functions for photo checks, street triage, duplicate reports and Hindi voice notes. Faces are found and blurred before a photo is stored for display, and raw photos are deleted after one day.
3. **The core matches and reserves.** DynamoDB transactions change the state and write its event together, so stock can't be promised twice.
4. **A volunteer gets the task.** Step Functions offers it, waits 180 seconds, tries the next van, then escalates to a coordinator. Amazon Location supplies travel times.
5. **Plans change.** A DynamoDB stream wakes the re-planner when a need changes. EventBridge Scheduler runs the sweep, cold-night check, night watch and morning report.
6. **Everyone sees it.** AppSync pushes events to the coordinator map. The same events feed the night metrics.

## Current state (dev, 20 Dec 2026)

| Part | State |
|---|---|
| AI models | OpenRouter is the active provider, for finding faces too. Gemini, or Bedrock (Nova, Titan) with Rekognition once the account has access, can be selected with `AiProvider` and `EmbedProvider`. |
| AI in core | Core runs `AiMode=live` and calls the AI functions. |
| Coordinator assistant | Deployed as its own API (`POST /agent/ask`), read-only. It is not in the diagram, and the console has no box for it yet. |
| SMS and email | Wired up, but nothing is sent until phone numbers and an SES sender are verified. |
| Staff sign-in | Staff paste a Cognito ID token. There is no login page yet. |
| Replay | On `main`. The `demo` stage it runs on is not deployed yet. |

## Where it is defined

| Stack | Template |
|---|---|
| Shared: tables, buckets, Cognito, AppSync, Location | `infra/shared.yaml` |
| Core: API, workflow, scheduled jobs | `services/core/template.yaml` |
| AI language: voice, speech, report, dedup | `services/ai/template.yaml` |
| AI vision: item check, triage, blur | `services/ai-vision/template.yaml` |
| AI assistant for coordinators | `services/ai/agent.template.yaml` |
| CloudWatch dashboard and invariant alarms | `infra/dashboard.yaml` |
| Web hosting | Amplify app `garmahat-web`, deployed by hand from `web/dist` |
