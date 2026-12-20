"""Lambda `garmahat-ai-item-check`: ItemCheckRequest -> ItemCheckResult (garmahat_contracts.ai)."""

from __future__ import annotations

import json
import logging
from typing import Any

from garmahat_contracts.ai import ItemCheckRequest, ItemCheckResult
from pydantic import ValidationError

from garmahat_vision import cache, images, item_rules
from garmahat_vision.item_check import assess_item
from handlers._common import error, read_raw

log = logging.getLogger()
log.setLevel(logging.INFO)


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    try:
        req = ItemCheckRequest.model_validate(event)
    except ValidationError:
        return error("BAD_REQUEST", "image_key is required.")

    if cache.mode() in ("cache", "record"):  # no S3 read, no AI call on a hit
        try:
            return _done(ItemCheckResult.model_validate(cache.load("item_check", req)), source="cache")
        except ValidationError:  # a miss, or a corrupt or outdated entry
            if cache.mode() == "cache":  # the replay never calls the AI
                return _done(ItemCheckResult(facts=None, decision=item_rules.decide_item(None)), source="cache")

    try:
        img = images.load(read_raw(req.image_key))
    except images.BadImage as e:
        log.info(json.dumps({"event": "item_check_bad_image", "code": e.code}))
        return error(e.code, e.message)

    blank = images.is_blank(img)
    facts = None if blank else assess_item(images.to_jpeg(img))
    decision = item_rules.unseen() if blank else item_rules.decide_item(facts)
    result = ItemCheckResult(facts=facts, decision=decision)
    if cache.mode() == "record" and (blank or facts is not None):  # never record an AI-outage fallback
        cache.save("item_check", req, result.model_dump(mode="json"))
    return _done(result, source="ai" if facts else "rules")


def _done(result: ItemCheckResult, source: str) -> dict[str, Any]:
    log.info(json.dumps({"event": "item_checked", "decision": result.decision.decision, "source": source}))
    return result.model_dump(mode="json")
