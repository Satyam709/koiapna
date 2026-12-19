# Architecture

![Garmahat AWS architecture](./images/architecture.png)

Editable version: [architecture.svg](./images/architecture.svg). Dev runs in `ap-southeast-2`.

## How a night works

1. **Someone gives or asks.** The web app (Amplify) calls API Gateway. Public forms need no login; staff routes check a Cognito ID token and role.
2. **AI reads the input.** The core API calls the AI functions for photo checks, street triage, duplicate reports and Hindi voice notes. Faces are found with Rekognition and blurred, and raw photos are deleted after one day.
3. **The core matches and reserves.** DynamoDB transactions change the state and write its event together, so stock can't be promised twice.
4. **A volunteer gets the task.** Step Functions offers it, waits 180 seconds, tries the next van, then escalates to a coordinator. Amazon Location supplies travel times.
5. **Plans change.** A DynamoDB stream wakes the re-planner when a need changes. EventBridge Scheduler runs the sweep, cold-night check, night watch and morning report.
6. **Everyone sees it.** AppSync pushes events to the coordinator map. The same events feed the night metrics.

## Current state (dev, 20 Dec 2026)

| Part | State |
|---|---|
| AI models | Gemini is the active provider. Bedrock (Nova, Titan) can be selected with `AiProvider` and `EmbedProvider` once the account has access. |
| AI in core | Core still runs `AiMode=fake` and returns fixture answers until it is switched to `live`. |
| SMS and email | Wired up, but nothing is sent until phone numbers and an SES sender are verified. |
| Staff sign-in | Staff paste a Cognito ID token. There is no login page yet. |
| Replay | Not on `main` yet (PR #7). |

## Where it is defined

| Stack | Template |
|---|---|
| Shared: tables, buckets, Cognito, AppSync, Location | `infra/shared.yaml` |
| Core: API, workflow, scheduled jobs | `services/core/template.yaml` |
| AI language: voice, speech, report, dedup | `services/ai/template.yaml` |
| AI vision and CloudWatch dashboard | Deployed to dev; not on `main` yet |
| Web hosting | Amplify app `garmahat-web`, deployed by hand from `web/dist` |
