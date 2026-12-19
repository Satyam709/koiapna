"""Runs statemachine/task_workflow.asl.json in process: no AWS, same definition, same Lambda steps.

Supports what our definition uses: Task (with and without waitForTaskToken),
Choice, Succeed, Parameters, ResultSelector, ResultPath, Catch. Timeouts fire
when :meth:`tick` sees that ``clock.now()`` has passed them, so tests and the
scenario decide how fast time moves.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from garmahat_core import clock, stepfn, workflow
from garmahat_core.db import Repo

DEFINITION = json.loads((Path(__file__).resolve().parent.parent / "statemachine/task_workflow.asl.json").read_text())


@dataclass
class Execution:
    name: str
    data: dict[str, Any]
    state: str = DEFINITION["StartAt"]
    token: str | None = None
    deadline: datetime | None = None
    history: list[str] = field(default_factory=list)

    @property
    def done(self) -> bool:
        return DEFINITION["States"][self.state]["Type"] == "Succeed"


def _read(path: str, data: Any, token: str | None) -> Any:
    if path == "$$.Task.Token":
        return token
    for part in path.removeprefix("$").strip(".").split("."):
        data = data[part] if part else data
    return data


def _fill(template: Any, data: Any, token: str | None) -> Any:
    if not isinstance(template, dict):
        return template
    out = {}
    for key, value in template.items():
        if key.endswith(".$"):
            out[key[:-2]] = _read(value, data, token)
        else:
            out[key] = _fill(value, data, token)
    return out


class LocalWorkflow:
    """Install with ``LocalWorkflow(repo).install(monkeypatch.setattr)`` or ``.install()``."""

    def __init__(self, repo: Repo) -> None:
        self.repo = repo
        self.executions: dict[str, Execution] = {}
        self._answers: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._tokens = 0

    def install(self, setattr_: Any = setattr) -> LocalWorkflow:
        setattr_(stepfn, "start", self.start)
        setattr_(stepfn, "answer", self.answer)
        return self

    # ------------------------------------------------------------------ what stepfn.py calls
    def start(self, task_id: str, version: int) -> None:
        name = f"{task_id}-v{version}"
        with self._lock:
            if name not in self.executions:
                self.executions[name] = Execution(name, {"task_id": task_id})
                self._run(self.executions[name])

    def answer(self, token: str | None, result: str) -> None:
        if not token:
            return
        with self._lock:
            self._answers[token] = {"result": result}
            waiting = next((e for e in self.executions.values() if e.token == token and e.deadline), None)
            if waiting:
                self._resume(waiting)

    def tick(self) -> None:
        """Fire every timeout that is due."""
        with self._lock:
            for execution in list(self.executions.values()):
                if execution.deadline and clock.now() >= execution.deadline:
                    execution.token = execution.deadline = None
                    self._catch(execution)
                    self._run(execution)

    # ------------------------------------------------------------------ interpreter
    def _store(self, execution: Execution, spec: dict[str, Any], result: Any) -> None:
        path = spec.get("ResultPath", "$")
        if path is not None:
            execution.data[path.removeprefix("$.")] = result

    def _catch(self, execution: Execution) -> None:
        catch = DEFINITION["States"][execution.state]["Catch"][0]
        self._store(execution, catch, {"Error": "States.Timeout"})
        execution.state = catch["Next"]

    def _resume(self, execution: Execution) -> None:
        spec = DEFINITION["States"][execution.state]
        self._store(execution, spec, self._answers.pop(execution.token or "", None))
        execution.token = execution.deadline = None
        execution.state = spec["Next"]
        self._run(execution)

    def _run(self, execution: Execution) -> None:
        while True:
            execution.history.append(execution.state)
            spec = DEFINITION["States"][execution.state]
            if spec["Type"] == "Succeed":
                return
            if spec["Type"] == "Choice":
                execution.state = next(
                    (
                        c["Next"]
                        for c in spec["Choices"]
                        if _read(c["Variable"], execution.data, None) == c["StringEquals"]
                    ),
                    spec["Default"],
                )
                continue
            waits = spec["Resource"].endswith(".waitForTaskToken")
            if waits:
                self._tokens += 1
                execution.token = f"local-token-{self._tokens}"
            event = _fill(spec["Parameters"], execution.data, execution.token)["Payload"]
            result = workflow.step(event, self.repo)
            if waits:
                if execution.token in self._answers:  # answered while the step was still running
                    self._store(execution, spec, self._answers.pop(execution.token))
                    execution.token = None
                    execution.state = spec["Next"]
                    continue
                seconds = _read(spec["TimeoutSecondsPath"], execution.data, None)
                execution.deadline = clock.now() + timedelta(seconds=seconds)
                return
            if "ResultSelector" in spec:
                result = _fill(spec["ResultSelector"], {"Payload": result}, None)
            self._store(execution, spec, result)
            execution.state = spec["Next"]
