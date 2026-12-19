"""Environment. Names are the ones listed in contracts/README.md; nothing is hard-coded."""

from __future__ import annotations

import os
from typing import Any

import boto3
from botocore.config import Config

REGION = "ap-southeast-2"


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def stage() -> str:
    return env("STAGE", "dev")


_clients: dict[str, Any] = {}


def client(service: str, *, read_timeout: float = 10, retries: int = 2) -> Any:
    """A cached boto3 client (clients are thread-safe and reused across warm invocations)."""
    key = f"{service}:{read_timeout}:{retries}"
    if key not in _clients:
        _clients[key] = boto3.client(
            service,
            region_name=env("AWS_REGION", REGION),
            config=Config(
                connect_timeout=2,
                read_timeout=read_timeout,
                retries={"total_max_attempts": retries + 1, "mode": "standard"},
            ),
        )
    return _clients[key]


def reset_clients() -> None:
    """Tests only: forget clients created outside the current mock."""
    _clients.clear()
