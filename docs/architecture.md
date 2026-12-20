# Architecture

![KoiApna AWS architecture](./images/architecture.png)

[Editable SVG](./images/architecture.svg). Everything runs in `ap-southeast-2` and is defined in AWS SAM. Garmahat is the internal codename, so stacks, packages and resources use it.

## How a night works

1. **Someone gives or asks.** The web app calls API Gateway. Public forms need no login; staff routes check a Cognito token and role.
2. **AI reads the input.** It checks item photos, scores street reports, finds likely duplicates and turns Hindi voice notes into a draft. Faces are blurred before a photo is stored.
3. **The engine matches and reserves.** One DynamoDB transaction changes the state and writes its event, so stock can't be promised twice.
4. **A volunteer gets the task.** Step Functions offers it, waits 180 seconds, tries up to three volunteers, then escalates to a coordinator.
5. **Plans change.** A DynamoDB stream wakes the re-planner when a need changes. Scheduled jobs handle expiry, cold nights, follow-ups and the morning report.
6. **Everyone sees it.** AppSync pushes each event to the coordinator's map, and the same events produce the night's numbers.

## The hard parts, and where they live

| Problem | Approach | Code |
|---|---|---|
| Two volunteers, one bundle | A conditional write with a version check picks one winner | [`claims.py`](../services/core/garmahat_core/claims.py), [`tasks.py`](../services/core/garmahat_core/tasks.py) |
| Stock that always adds up | `available + reserved + delivered = received`, enforced on every update | [`ledger.py`](../services/core/garmahat_core/ledger.py) |
| A need changes mid-route | Trim, reroute or bring back the surplus | [`replanner.py`](../services/core/garmahat_core/replanner.py) |
| Nobody responds | Wait for a callback, time out, try the next, escalate | [`task_workflow.asl.json`](../services/core/statemachine/task_workflow.asl.json) |
| Who should go? | Deterministic matching that explains its choice | [`matcher.py`](../services/core/garmahat_core/matcher.py) |
| Food that goes bad | Safe-until deadline, with a sweep every minute as a backstop | [`food.py`](../services/core/garmahat_core/food.py), [`sweep.py`](../services/core/garmahat_core/sweep.py) |
| AI that can be wrong | Models return facts; rules decide and give reasons | [`item_rules.py`](../services/ai-vision/garmahat_vision/item_rules.py), [`risk_rules.py`](../services/ai-vision/garmahat_vision/risk_rules.py) |
| Faces in photos | If faces can't be blurred, the photo isn't stored | [`blur.py`](../services/ai-vision/garmahat_vision/blur.py) |
| Reports with wrong numbers | Every number in the AI's morning report is checked, with a template as fallback | [`report_writer.py`](../services/ai/garmahat_ai/report_writer.py) |
| Patchy signal | Pickups and deliveries queue on the phone and replay in order | [`offlineQueue.ts`](../web/src/lib/offlineQueue.ts) |
| Double taps and retries | Every POST carries an idempotency key | [`idempotency.py`](../services/core/garmahat_core/api/idempotency.py) |

## What each AWS service does

| Service | Job |
|---|---|
| Amplify Hosting | Serves the web app |
| API Gateway, Lambda | REST API, AI functions and scheduled jobs |
| Cognito | Staff sign-in and roles |
| DynamoDB and Streams | 13 tables, atomic writes, change triggers |
| Step Functions | The task workflow |
| EventBridge Scheduler | Sweep, night watch, cold-night check, morning report |
| AppSync | Live map events |
| Amazon Location | Map, travel times, geocoding |
| S3, S3 Vectors | Photos and saved AI answers; photo similarity |
| Transcribe, Polly | Hindi voice notes in, Hindi audio out |
| SNS, SES | SMS, team alerts, donor email |
| CloudWatch | Night dashboard and an alarm for each broken guarantee |
| Systems Manager Parameter Store | Settings and encrypted keys |

Vision and text models run through **OpenRouter**, on hosts that don't keep our data. Bedrock and Rekognition are implemented behind the same settings, but our AWS account doesn't have Bedrock access yet.

## Current state, 20 December 2026

| Stage | Use | Setup |
|---|---|---|
| `dev` | The [live app](https://dev.dasbsc331cnsj.amplifyapp.com) | Live AI, real-time waits |
| `demo` | The cold-night replay | Saved AI answers, 20× speed |

- The replay empties its stage's tables first, so it refuses to run anywhere except `demo`. The live app uses `dev`, so its **Replay a cold night** page can't start a run.
- SMS and email send nothing until phone numbers and a sender address are verified.
- The coordinator assistant runs as its own read-only API and isn't in the diagram.

## Deploy your own

You need AWS credentials, the SAM CLI and Python 3.12.

```bash
make venv && make -C services/core install
make deploy-shared STAGE=dev                                  # tables, buckets, sign-in, map, live feed
make -C services/core deploy STAGE=dev PARAMS="AiMode=fake"   # API and workflow, with sample AI answers
make -C services/core seed STAGE=dev                          # sample data and test logins
make deploy-dashboard STAGE=dev                               # CloudWatch dashboard and alarms
```

For live AI, deploy [`services/ai`](../services/ai/README.md) and [`services/ai-vision`](../services/ai-vision/README.md), then redeploy core with `AiMode=live`. Web settings are in [`web/README.md`](../web/README.md).

| Stack | Template |
|---|---|
| Shared resources | [`infra/shared.yaml`](../infra/shared.yaml) |
| Dashboard and alarms | [`infra/dashboard.yaml`](../infra/dashboard.yaml) |
| Core | [`services/core/template.yaml`](../services/core/template.yaml) |
| AI language | [`services/ai/template.yaml`](../services/ai/template.yaml) |
| AI vision | [`services/ai-vision/template.yaml`](../services/ai-vision/template.yaml) |
| Coordinator assistant | [`services/ai/agent.template.yaml`](../services/ai/agent.template.yaml) |
