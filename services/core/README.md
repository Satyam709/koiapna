# services/core: the engine (Satyam)

REST API, stock ledger, claims, matcher, task workflow and re-planner. The contract is `contracts/`; this folder implements it.

## Run it without AWS

```bash
make venv && make -C services/core install     # once
make -C services/core local                    # the real API on http://localhost:8787, in memory, fixture data
make -C services/core scenario                 # a mini night; prints the invariants
make -C services/core test                     # lint, types, tests (what CI runs)
```

Sign in to the local API with a made-up token: `Authorization: Bearer dev:volunteer:vol_02`, `dev:org:org_02`, `dev:coordinator:org_01`. AI answers come from the fixtures. `TIME_SCALE=20` shortens the 180 s claim wait to 9 s. Two things differ from AWS: `GET /media` can't serve fixture photos, and there is no AppSync feed (poll `/map/state`).

## Deploy

```bash
make deploy-shared STAGE=dev                                  # repo root, first
make -C services/core deploy STAGE=dev PARAMS="AiMode=fake"   # AiMode=live once the AI Lambdas are up
make -C services/core seed STAGE=dev                          # fixture data and test logins; safe to repeat
```

The region is `ap-southeast-2`: our AWS account blocks us-east-1. The API URL is the `ApiUrl` output of `garmahat-core-dev`; Cognito, AppSync and map settings are outputs of `garmahat-shared-dev`.

Test logins are `desk@`, `shelter@`, `collection@` and `vol_01@`..`vol_06@example.com`. They share one password:

```bash
aws ssm get-parameter --name /garmahat/dev/test-user-password --with-decryption --query Parameter.Value --output text --region ap-southeast-2
```

Demo stage: `PARAMS="AiMode=cache TimeScale=20 WeatherTempC=4"`.

## How it fits together

| File | Job |
|---|---|
| `db.py` | `Repo` and `Tx`. Every state change and its event commit in **one** transaction. |
| `ledger.py` | `available + reserved + delivered == received`, enforced by conditional updates. |
| `claims.py`, `tasks.py` | One conditional write picks the winner. Ending a task frees everything it held, in the same transaction. |
| `matcher.py`, `geo.py` | Pure, deterministic matching; route matrix with a straight-line fallback. |
| `needs.py`, `dispatch.py` | What is still uncovered, and turning it into tasks. |
| `workflow.py`, `statemachine/` | Offer, wait 180 s, next candidate, escalate. `pick` re-reads the task, so a lost callback only costs time. |
| `replanner.py` | A need changed: trim, reroute or bring back, triggered by the Needs stream. |
| `outreach.py` | Street reports: triage fallback, duplicates, DUSIB hand-off, sending help. |
| `sweep.py` | Every minute: expires, retries and closes whatever events missed. |
| `api/` | Thin handlers. After adding one, run `make routes`. |

Private data (pickup addresses, donor contacts) is stored beside the record, never in its model, so no response or event can carry it.

## Not here yet

- `/metrics/night`, `/replay/*` and `/food-offers/{id}/fssai-record` belong to CORE-8 and OPS-3 (Venkatesh). Add a module in `api/`, import it in `api/app.py`, run `make routes`. `invariants.py` already computes the replay invariants.
- Batched home pickups (COULD): a `pickup` hand-off is stored but no van is sent for it.
- `food.WINDOWS` are placeholders until the FSSAI Schedule 1 check.

## One rule beyond the contract

`rules.TASK_TRANSITIONS` has no way out of `picked` except `delivered`. Food that passes safe-until on the van must not be delivered, so the server (never a user) may move such a task `picked -> expired`.
