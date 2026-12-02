"""The Task data model.

A :class:`Task` is an immutable (frozen) dataclass. Changing a task means
creating a modified copy with :func:`dataclasses.replace`, which keeps the
in-memory state safe from accidental edits and makes rollback trivial.

Timestamp convention
--------------------
All timestamps (``created_at``, ``updated_at``, ``completed_at``) are *local*
time without a timezone offset, formatted as ``YYYY-MM-DDTHH:MM:SS`` (ISO 8601,
second precision). Due dates are plain ``YYYY-MM-DD`` dates.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

from task_manager import validators
from task_manager.validators import (
    STATUS_COMPLETED,
    STATUS_PENDING,
    ValidationError,
)

TASK_FIELDS: tuple[str, ...] = (
    "id",
    "title",
    "description",
    "category",
    "priority",
    "status",
    "created_at",
    "updated_at",
    "due_date",
    "completed_at",
)


def _ensure_normalised(field_name: str, value: object, normalised: object) -> None:
    """Raise if ``value`` differs from its validated/normalised form."""
    if value != normalised:
        raise ValidationError(
            f"{field_name} {value!r} is not in normalised form ({normalised!r})."
        )


@dataclass(frozen=True)
class Task:
    """A single to-do item.

    Instances validate themselves on creation, so an invalid Task cannot
    exist. Use :meth:`Task.create` to build a brand-new task from user input
    and :meth:`Task.from_dict` to rebuild one from stored JSON.
    """

    id: str
    title: str
    description: str
    category: str
    priority: str
    status: str
    created_at: str
    updated_at: str
    due_date: str | None = None
    completed_at: str | None = None

    def __post_init__(self) -> None:
        """Validate every field and the relationships between fields."""
        _ensure_normalised("id", self.id, validators.validate_task_id(self.id))
        _ensure_normalised("title", self.title, validators.validate_title(self.title))
        _ensure_normalised(
            "description",
            self.description,
            validators.validate_description(self.description),
        )
        # A blank category would be normalised to "General"; stored data must
        # already contain the real value.
        _ensure_normalised(
            "category", self.category, validators.validate_category(self.category)
        )
        # Aliases such as "h" are normalised to "high", so stored aliases fail.
        _ensure_normalised(
            "priority", self.priority, validators.validate_priority(self.priority)
        )
        _ensure_normalised(
            "status", self.status, validators.validate_status(self.status)
        )

        # Timestamps are naive local times, which can move backwards (daylight
        # saving changes, clock corrections), so their order is not enforced.
        validators.parse_timestamp(self.created_at, "created_at")
        validators.parse_timestamp(self.updated_at, "updated_at")

        if self.due_date is not None:
            _ensure_normalised(
                "due_date", self.due_date, validators.validate_due_date(self.due_date)
            )

        if self.status == STATUS_COMPLETED:
            if self.completed_at is None:
                raise ValidationError("A completed task must have completed_at.")
            validators.parse_timestamp(self.completed_at, "completed_at")
        elif self.completed_at is not None:
            raise ValidationError("A pending task must not have completed_at.")

    @classmethod
    def create(
        cls,
        title: str,
        description: str = "",
        category: str = "",
        priority: str = validators.PRIORITY_MEDIUM,
        due_date: str | None = None,
        *,
        now: datetime | None = None,
    ) -> Task:
        """Build a new pending task with a fresh UUID and timestamps.

        Raw user input is normalised (e.g. stripped) before validation.
        ``now`` can be supplied for deterministic tests.
        """
        timestamp = validators.format_timestamp(now or datetime.now())
        return cls(
            id=str(uuid.uuid4()),
            title=validators.validate_title(title),
            description=validators.validate_description(description),
            category=validators.validate_category(category),
            priority=validators.validate_priority(priority),
            status=STATUS_PENDING,
            created_at=timestamp,
            updated_at=timestamp,
            due_date=validators.validate_due_date(due_date),
            completed_at=None,
        )

    @classmethod
    def from_dict(cls, data: object) -> Task:
        """Rebuild a task from a dictionary loaded from JSON.

        Raises ValidationError if keys are missing, unexpected keys are
        present (they would otherwise be lost on the next save), or any value
        is invalid.
        """
        if not isinstance(data, dict):
            raise ValidationError("Each task must be a JSON object.")
        missing = [name for name in TASK_FIELDS if name not in data]
        if missing:
            raise ValidationError(f"Task is missing field(s): {', '.join(missing)}.")
        unexpected = sorted(str(key) for key in data if key not in TASK_FIELDS)
        if unexpected:
            raise ValidationError(
                f"Task has unknown field(s): {', '.join(unexpected)}."
            )
        return cls(**{name: data[name] for name in TASK_FIELDS})

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dictionary with a stable key order."""
        return asdict(self)

    @property
    def is_completed(self) -> bool:
        """True when the task has been completed."""
        return self.status == STATUS_COMPLETED

    @property
    def due(self) -> date | None:
        """The due date as a :class:`date`, or None if there is no deadline."""
        if self.due_date is None:
            return None
        return validators.parse_date(self.due_date)

    def is_overdue(self, today: date) -> bool:
        """Return True if the task is pending and its deadline is before ``today``.

        Completed tasks are never overdue, so overdue tasks are always a
        subset of pending tasks.
        """
        due = self.due
        return not self.is_completed and due is not None and due < today
