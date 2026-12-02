"""Shared test helpers: fixed clocks, fake storage, and scripted input."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from task_manager.models import Task
from task_manager.storage import StorageWriteError

FIXED_NOW = datetime(2026, 12, 2, 10, 0, 0)


class FakeClock:
    """A controllable clock; call ``set`` to move to another moment."""

    def __init__(self, now: datetime = FIXED_NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def set(self, moment: datetime) -> None:
        """Jump to ``moment``."""
        self.now = moment


class InMemoryStorage:
    """Storage double that keeps tasks in memory and can simulate failures."""

    def __init__(self, tasks: Iterable[Task] = ()) -> None:
        self.saved: list[Task] = list(tasks)
        self.save_count = 0
        self.fail_on_save = False

    def load(self) -> list[Task]:
        """Return a copy of the stored tasks."""
        return list(self.saved)

    def save(self, tasks: Iterable[Task]) -> None:
        """Store tasks, or raise StorageWriteError when ``fail_on_save``."""
        if self.fail_on_save:
            raise StorageWriteError("simulated disk failure")
        self.saved = list(tasks)
        self.save_count += 1


class ScriptedInput:
    """Feeds pre-written answers to ``input()``; raises EOFError when empty."""

    def __init__(self, answers: Iterable[str | BaseException]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


class CapturedOutput:
    """Collects everything passed to ``print``-like output functions."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, message: str = "") -> None:
        self.lines.append(message)

    @property
    def text(self) -> str:
        """All output joined with newlines."""
        return "\n".join(self.lines)
