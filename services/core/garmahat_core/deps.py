"""What handlers depend on. Built once per warm Lambda; tests swap them with ``override``."""

from __future__ import annotations

from dataclasses import dataclass

from . import ai_client, notify
from .ai_client import AiClient
from .db import Repo


@dataclass
class Deps:
    repo: Repo
    ai: AiClient


_current: Deps | None = None


def get() -> Deps:
    global _current
    if _current is None:
        _current = Deps(repo=Repo(publisher=notify.publish_map_event), ai=ai_client.from_env())
    return _current


def override(deps: Deps | None) -> None:
    global _current
    _current = deps
