# TODO

## Food safety
- [ ] Check the safe times against FSSAI Schedule 1, then update `WINDOWS` in `services/core/garmahat_core/food.py`. Placeholders now: hot 4 h, room temperature 2 h, chilled 12 h. Don't claim FSSAI compliance until this is done.

## Contract gap
- [ ] Allow `picked -> expired` in `contracts/garmahat_contracts/rules.py` (needs every affected owner's approval). The server already does this when food goes unsafe on the van; the contract only lists `picked -> delivered`.
- [ ] Web (Jayant): handle a picked-up task becoming `expired`, e.g. "Food is no longer safe, don't deliver".
- [ ] Replay (Venkatesh): expect the same transition.

## Once we have AWS creds
- [ ] `make deploy-shared STAGE=dev`
- [ ] `make -C services/core deploy STAGE=dev PARAMS="AiMode=fake"`
- [ ] Check permissions, API speed and the live map feed, and record a Step Functions run for the video.

## Known limits
- [ ] Home pickups are saved but no van is sent, so they count as unresolved in a replay.
