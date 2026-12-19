"""Outbound messages: the live map (AppSync), SMS (SNS), email (SES), Telegram.

Best effort by design: a failed notification is logged and never fails the
state change that caused it. **SMS only ever goes to numbers on the team
allow-list**; any other destination is skipped. Telegram, a free stand-in while
SNS SMS is in the sandbox, only ever goes to the team chats in TELEGRAM_CHAT_IDS.
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any

from aws_lambda_powertools import Logger
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.session import Session
from garmahat_contracts.api import NotifyTarget
from garmahat_contracts.enums import NotifyChannel
from garmahat_contracts.events import Event

from . import config

logger = Logger(service="garmahat-core")

_MUTATION = """mutation Publish($eventId: ID!, $type: String!, $entityId: ID!, $entityType: String!,
 $ts: AWSDateTime!, $payload: AWSJSON!) {
  publishMapEvent(eventId: $eventId, type: $type, entityId: $entityId, entityType: $entityType,
   ts: $ts, payload: $payload) { eventId type entityId entityType ts payload }
}"""


def publish_map_event(evt: Event) -> None:
    """Push the event to every open console. No-op when MAP_EVENTS_URL is not set."""
    url = config.env("MAP_EVENTS_URL")
    if not url:
        return
    data = evt.model_dump(mode="json")
    body = json.dumps(
        {
            "query": _MUTATION,
            "variables": {
                "eventId": data["event_id"],
                "type": data["type"],
                "entityId": data["entity_id"],
                "entityType": data["entity_type"],
                "ts": data["ts"],
                "payload": json.dumps(data["payload"], ensure_ascii=False),
            },
        },
        ensure_ascii=False,
    ).encode()
    try:
        request = AWSRequest(method="POST", url=url, data=body, headers={"Content-Type": "application/json"})
        SigV4Auth(Session().get_credentials(), "appsync", config.env("AWS_REGION", config.REGION)).add_auth(request)
        http = urllib.request.Request(url, data=body, headers=dict(request.headers), method="POST")
        with urllib.request.urlopen(http, timeout=3) as response:
            errors = json.load(response).get("errors")
        if errors:
            logger.error("map event refused", extra={"event_id": evt.event_id, "type": evt.type.value})
    except Exception:
        logger.exception("map event not published", extra={"event_id": evt.event_id, "type": evt.type.value})


# --------------------------------------------------------------------------- SMS and email
_allow_list: tuple[float, list[str]] | None = None


def allow_list() -> list[str]:
    """Team phones (SSM, cached 5 minutes). Empty when the parameter can't be read."""
    global _allow_list
    if _allow_list and time.monotonic() - _allow_list[0] < 300:
        return _allow_list[1]
    name = config.env("SMS_ALLOW_LIST_PARAM")
    numbers: list[str] = []
    if name:
        try:
            value = config.client("ssm", read_timeout=3).get_parameter(Name=name)["Parameter"]["Value"]
            numbers = [n.strip() for n in value.split(",") if n.strip() and n.strip() != "+910000000000"]
        except Exception:
            logger.exception("SMS allow-list could not be read; sending nothing")
            return []
    _allow_list = (time.monotonic(), numbers)
    return numbers


def reset_allow_list() -> None:
    global _allow_list
    _allow_list = None


def resolve_alias(phone_alias: str) -> str | None:
    """``team-phone-2`` -> the second number on the allow-list."""
    head, _, index = phone_alias.rpartition("-")
    numbers = allow_list()
    if head != "team-phone" or not index.isdigit() or not 1 <= int(index) <= len(numbers):
        return None
    return numbers[int(index) - 1]


def sms(to: str | None, text: str) -> bool:
    """Send one SMS. Returns False (and sends nothing) unless ``to`` is on the allow-list."""
    if to is None or to not in allow_list():
        logger.info("sms skipped: number is not on the team allow-list")
        return False
    try:
        config.client("sns", read_timeout=5).publish(PhoneNumber=to, Message=text)
        return True
    except Exception:
        logger.exception("sms failed")
        return False


def email(to: str, subject: str, text: str) -> bool:
    sender = config.env("SENDER_EMAIL")
    if not sender:
        logger.info("email skipped: no sender configured")
        return False
    try:
        config.client("ses", read_timeout=5).send_email(
            Source=sender,
            Destination={"ToAddresses": [to]},
            Message={"Subject": {"Data": subject}, "Body": {"Text": {"Data": text}}},
        )
        return True
    except Exception:
        logger.exception("email failed")
        return False


def donor(target: dict[str, Any] | None, subject: str, text: str) -> bool:
    """Tell a donor where their gift went, if they asked to be told."""
    if not target:
        return False
    parsed = NotifyTarget.model_validate(target)
    return sms(parsed.to, text) if parsed.channel is NotifyChannel.sms else email(parsed.to, subject, text)


_telegram_token: str | None = None


def telegram(text: str) -> int:
    """Message the team's Telegram chats. Returns how many chats got it."""
    global _telegram_token
    chats = [c.strip() for c in config.env("TELEGRAM_CHAT_IDS").split(",") if c.strip()]
    param = config.env("TELEGRAM_TOKEN_PARAM")
    if not chats or not param:
        return 0
    try:
        if _telegram_token is None:
            ssm = config.client("ssm", read_timeout=3)
            _telegram_token = ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"]
    except Exception:
        logger.exception("telegram token unreadable")
        return 0
    sent = 0
    for chat in chats:
        body = json.dumps({"chat_id": chat, "text": text[:4000]}).encode()
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{_telegram_token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5):
                sent += 1
        except Exception:
            logger.warning("telegram send failed")  # never log the URL: it holds the token
    return sent


def alert(subject: str, text: str) -> None:
    """Page the coordinator through the alerts topic (child reports, escalations) and Telegram."""
    telegram(f"{subject}\n{text}")
    topic = config.env("ALERTS_TOPIC_ARN")
    if not topic:
        return
    try:
        config.client("sns", read_timeout=5).publish(TopicArn=topic, Subject=subject[:100], Message=text)
    except Exception:
        logger.exception("alert failed")
