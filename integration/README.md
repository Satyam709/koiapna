# Integration tests (OPS-6)

They use the public API the way the app does, with the seeded test logins, and check that the deployed parts work together.

```bash
make -C integration run                          # the real API in memory, no AWS (CI runs this too)
make -C integration run STAGE=dev                # the deployed dev stack; needs AWS credentials
make -C integration run STAGE=dev LIVE_AI=1 ITEM_PHOTO=/path/to/blanket.jpg   # once core runs AiMode=live
```

`STAGE=dev` needs `make -C services/core seed STAGE=dev` first. Any other stage is refused, because the tests write records.

| File | Checks |
|---|---|
| `test_1_rules.py` | sign-in, roles, one error shape, upload limits, `Idempotency-Key` |
| `test_2_night.py` | a blanket, a food lot and a street report end to end; simultaneous claim; a need cut mid-route |
| `test_3_live_ai.py` | a burst of photo checks with no rate limit; a blurred, viewable report photo (only with `LIVE_AI=1`) |
| `test_4_morning.py` | an unanswered offer moves to the next van; 0 double claims, 0 expired food, ledger balanced |

- **The whole suite belongs together.** The offer nobody answers is made at the start and checked at the end, so the 180 s wait overlaps the other tests.
- **What it leaves behind:** finished records, and 2 child blankets at collection point 02, which the next run uses. A failed test cancels what it opened.
- **`BURST`** (default 4) is how many photo checks run at once. Raise it once AWS raises the account's limit of 10 Lambdas.
- **Use a real photo with `LIVE_AI=1`.** Every donation in the tests uses `ITEM_PHOTO`, and a real model may reject the default, which is a drawing. Never use a photo of a person who hasn't agreed.
