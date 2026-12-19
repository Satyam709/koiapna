"""The two calls the engine makes to Step Functions: start a task's workflow, and answer it."""

from __future__ import annotations

import json

from . import config
from .notify import logger


def start(task_id: str, version: int) -> None:
    """One execution per (task, version), so a retried start never runs two workflows."""
    arn = config.env("TASK_WORKFLOW_ARN")
    if not arn:
        return
    client = config.client("stepfunctions", read_timeout=5)
    try:
        client.start_execution(
            stateMachineArn=arn, name=f"{task_id}-v{version}", input=json.dumps({"task_id": task_id})
        )
    except client.exceptions.ExecutionAlreadyExists:
        pass
    except Exception:  # the sweep restarts tasks nobody is asking about
        logger.exception("workflow not started", extra={"task_id": task_id})


def answer(token: str | None, result: str) -> None:
    """Wake the workflow waiting on this task. It re-reads the task, so a lost answer only costs time."""
    if not token:
        return
    client = config.client("stepfunctions", read_timeout=5)
    try:
        client.send_task_success(taskToken=token, output=json.dumps({"result": result}))
    except (client.exceptions.TaskTimedOut, client.exceptions.InvalidToken, client.exceptions.TaskDoesNotExist):
        pass  # it already moved on
    except Exception:
        logger.exception("workflow not answered")
