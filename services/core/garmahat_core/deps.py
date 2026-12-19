"""What handlers depend on. Built once per warm Lambda; tests swap them with ``override``."""

from __future__ import annotations

from dataclasses import dataclass

from garmahat_contracts.events import Event

from . import ai_client, notify, telemetry
from .ai_client import AiClient
from .db import Repo


@dataclass
class Deps:
    repo: Repo
    ai: AiClient


_current: Deps | None = None


def publish(evt: Event) -> None:
    """After every commit: the live map, and the night's CloudWatch metrics."""
    notify.publish_map_event(evt)
    telemetry.record(evt)


def get() -> Deps:
    global _current
    if _current is None:
        _current = Deps(repo=Repo(publisher=publish), ai=ai_client.from_env())
    return _current


def override(deps: Deps | None) -> None:
    global _current
    _current = deps
