"""Core task-management business logic.

:class:`TaskManager` owns the in-memory task list and talks to a storage
object. It never reads from or prints to the terminal, which keeps it easy to
test and reusable from other interfaces.

Consistency guarantee: every modifying method builds the *new* task list
first, asks storage to save it, and only replaces the in-memory list after the
save succeeds. If saving fails, a StorageError propagates and the manager's
state is exactly what it was before the call.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Protocol

from task_manager import validators
from task_manager.models import Task
from task_manager.validators import (
    PRIORITY_HIGH,
    PRIORITY_LOW,
    PRIORITY_MEDIUM,
    STATUS_COMPLETED,
    STATUS_PENDING,
)

# Sort keys understood by TaskManager.sort_tasks().
SORT_BY_CREATED = "created"
SORT_BY_TITLE = "title"
SORT_BY_DUE_DATE = "due_date"
SORT_BY_PRIORITY = "priority"
SORT_KEYS: tuple[str, ...] = (
    SORT_BY_CREATED,
    SORT_BY_TITLE,
    SORT_BY_DUE_DATE,
    SORT_BY_PRIORITY,
)

_PRIORITY_RANK = {PRIORITY_LOW: 0, PRIORITY_MEDIUM: 1, PRIORITY_HIGH: 2}


class TaskStorage(Protocol):
    """The storage interface the manager depends on."""

    def load(self) -> list[Task]:
        """Return all stored tasks."""
        ...

    def save(self, tasks: Iterable[Task]) -> None:
        """Persist all tasks, raising StorageError on failure."""
        ...


class TaskManagerError(Exception):
    """Base class for business-rule errors."""


class TaskNotFoundError(TaskManagerError):
    """No task exists with the requested ID."""


class TaskStateError(TaskManagerError):
    """The requested change is not allowed in the task's current state."""


@dataclass(frozen=True)
class TaskStatistics:
    """A summary of the task collection."""

    total: int
    pending: int
    completed: int
    overdue: int
    high_priority_pending: int

    @property
    def completion_percentage(self) -> float:
        """Share of completed tasks, 0.0 when there are no tasks."""
        if self.total == 0:
            return 0.0
        return self.completed / self.total * 100


class _Unset:
    """Marker type meaning "leave this field unchanged"."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


class TaskManager:
    """Create, read, update, delete, and query tasks.

    Args:
        storage: Object with ``load()`` and ``save(tasks)`` methods.
        clock: Function returning the current local datetime. Tests pass a
            fixed clock to make timestamps and overdue checks deterministic.

    """

    def __init__(
        self,
        storage: TaskStorage,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._storage = storage
        self._clock = clock
        self._tasks: list[Task] = list(storage.load())

    # ------------------------------------------------------------------ helpers

    def _now(self) -> datetime:
        return self._clock()

    def _timestamp(self) -> str:
        return validators.format_timestamp(self._now())

    def today(self) -> date:
        """Return the current local date according to the manager's clock."""
        return self._now().date()

    def _index_of(self, task_id: str) -> int:
        task_id = validators.validate_task_id(task_id)
        for index, task in enumerate(self._tasks):
            if task.id == task_id:
                return index
        raise TaskNotFoundError(f"No task found with ID {task_id}.")

    def _commit(self, new_tasks: list[Task]) -> None:
        """Save ``new_tasks`` and, only if that succeeds, make them current."""
        self._storage.save(new_tasks)
        self._tasks = new_tasks

    def _replace_task(self, index: int, updated: Task) -> Task:
        new_tasks = list(self._tasks)
        new_tasks[index] = updated
        self._commit(new_tasks)
        return updated

    # ------------------------------------------------------------------- reads

    @property
    def tasks(self) -> list[Task]:
        """All tasks in creation (insertion) order. Returns a new list."""
        return list(self._tasks)

    def get_task(self, task_id: str) -> Task:
        """Return the task with ``task_id`` or raise TaskNotFoundError."""
        return self._tasks[self._index_of(task_id)]

    def categories(self) -> list[str]:
        """Distinct categories in use, sorted case-insensitively."""
        unique: dict[str, str] = {}
        for task in self._tasks:
            unique.setdefault(task.category.casefold(), task.category)
        return sorted(unique.values(), key=str.casefold)

    # ------------------------------------------------------------------ writes

    def add_task(
        self,
        title: str,
        description: str = "",
        category: str = "",
        priority: str = PRIORITY_MEDIUM,
        due_date: str | None = None,
    ) -> Task:
        """Validate input, create a pending task, save it, and return it."""
        task = Task.create(
            title=title,
            description=description,
            category=category,
            priority=priority,
            due_date=due_date,
            now=self._now(),
        )
        self._commit([*self._tasks, task])
        return task

    def update_task(
        self,
        task_id: str,
        *,
        title: str | _Unset = UNSET,
        description: str | _Unset = UNSET,
        category: str | _Unset = UNSET,
        priority: str | _Unset = UNSET,
        due_date: str | _Unset | None = UNSET,
    ) -> Task:
        """Change the given fields of a task.

        Fields left as ``UNSET`` keep their current value. Pass ``""`` for
        ``description`` or ``None`` for ``due_date`` to clear them. If nothing
        actually changes, the task is returned untouched and nothing is saved.
        """
        index = self._index_of(task_id)
        current = self._tasks[index]
        changes: dict[str, str | None] = {}
        if not isinstance(title, _Unset):
            changes["title"] = validators.validate_title(title)
        if not isinstance(description, _Unset):
            changes["description"] = validators.validate_description(description)
        if not isinstance(category, _Unset):
            changes["category"] = validators.validate_category(category)
        if not isinstance(priority, _Unset):
            changes["priority"] = validators.validate_priority(priority)
        if not isinstance(due_date, _Unset):
            changes["due_date"] = validators.validate_due_date(due_date)

        changes = {
            name: value
            for name, value in changes.items()
            if getattr(current, name) != value
        }
        if not changes:
            return current
        updated = replace(current, **changes, updated_at=self._timestamp())
        return self._replace_task(index, updated)

    def delete_task(self, task_id: str) -> Task:
        """Remove a task permanently and return the removed task."""
        index = self._index_of(task_id)
        removed = self._tasks[index]
        new_tasks = self._tasks[:index] + self._tasks[index + 1 :]
        self._commit(new_tasks)
        return removed

    def complete_task(self, task_id: str) -> Task:
        """Mark a pending task as completed.

        Raises TaskStateError if the task is already completed.
        """
        index = self._index_of(task_id)
        current = self._tasks[index]
        if current.is_completed:
            raise TaskStateError(f"'{current.title}' is already completed.")
        timestamp = self._timestamp()
        updated = replace(
            current,
            status=STATUS_COMPLETED,
            completed_at=timestamp,
            updated_at=timestamp,
        )
        return self._replace_task(index, updated)

    def reopen_task(self, task_id: str) -> Task:
        """Mark a completed task as pending again and clear completed_at.

        Raises TaskStateError if the task is already pending.
        """
        index = self._index_of(task_id)
        current = self._tasks[index]
        if not current.is_completed:
            raise TaskStateError(f"'{current.title}' is already pending.")
        updated = replace(
            current,
            status=STATUS_PENDING,
            completed_at=None,
            updated_at=self._timestamp(),
        )
        return self._replace_task(index, updated)

    # ---------------------------------------------------------------- queries

    def search(self, keyword: str) -> list[Task]:
        """Case-insensitive search across title, description, and category."""
        needle = validators.validate_search_keyword(keyword).casefold()
        return [
            task
            for task in self._tasks
            if needle in task.title.casefold()
            or needle in task.description.casefold()
            or needle in task.category.casefold()
        ]

    def filter_by_status(self, status: str) -> list[Task]:
        """Tasks whose status is ``pending`` or ``completed``."""
        wanted = validators.validate_status(status)
        return [task for task in self._tasks if task.status == wanted]

    def filter_by_priority(self, priority: str) -> list[Task]:
        """Tasks with the given priority (``low``, ``medium`` or ``high``)."""
        wanted = validators.validate_priority(priority)
        return [task for task in self._tasks if task.priority == wanted]

    def filter_by_category(self, category: str) -> list[Task]:
        """Tasks whose category matches exactly, ignoring case."""
        wanted = validators.validate_category(category).casefold()
        return [task for task in self._tasks if task.category.casefold() == wanted]

    def overdue_tasks(self) -> list[Task]:
        """Pending tasks whose due date is before today."""
        today = self.today()
        return [task for task in self._tasks if task.is_overdue(today)]

    def sort_tasks(
        self,
        sort_by: str,
        descending: bool = False,
        tasks: Iterable[Task] | None = None,
    ) -> list[Task]:
        """Return a new sorted list; the stored order is never changed.

        Ordering rules:

        * ``created``: by ``created_at``.
        * ``title``: alphabetical, ignoring case.
        * ``due_date``: by deadline. Tasks **without** a due date always come
          last, in both ascending and descending order.
        * ``priority``: low < medium < high, so ``descending=True`` puts
          high-priority tasks first.

        Ties are broken by the order in which tasks were added (their
        position in the stored list), so the result is always deterministic,
        even for tasks created within the same second. Tied tasks keep that
        order, except for ``created`` descending ("newest first"), where a
        task added later counts as newer and therefore comes first.
        """
        if sort_by not in SORT_KEYS:
            raise ValueError(f"Unknown sort key {sort_by!r}; use one of {SORT_KEYS}.")
        position = {task.id: index for index, task in enumerate(self._tasks)}

        def added_order(task: Task) -> int:
            return position.get(task.id, len(position))

        # Python's sort is stable: start from insertion order, then sort by
        # the main key, and equal items stay in insertion order.
        items = sorted(self._tasks if tasks is None else tasks, key=added_order)
        if sort_by == SORT_BY_DUE_DATE:
            with_due = [task for task in items if task.due_date is not None]
            without_due = [task for task in items if task.due_date is None]
            with_due.sort(key=lambda task: task.due_date or "", reverse=descending)
            return with_due + without_due
        if sort_by == SORT_BY_CREATED:
            items.sort(
                key=lambda task: (task.created_at, added_order(task)),
                reverse=descending,
            )
        elif sort_by == SORT_BY_TITLE:
            items.sort(key=lambda task: task.title.casefold(), reverse=descending)
        else:
            items.sort(
                key=lambda task: _PRIORITY_RANK[task.priority], reverse=descending
            )
        return items

    def statistics(self) -> TaskStatistics:
        """Return the counts shown on the dashboard and statistics screen."""
        today = self.today()
        pending = [task for task in self._tasks if not task.is_completed]
        return TaskStatistics(
            total=len(self._tasks),
            pending=len(pending),
            completed=len(self._tasks) - len(pending),
            overdue=sum(1 for task in pending if task.is_overdue(today)),
            high_priority_pending=sum(
                1 for task in pending if task.priority == PRIORITY_HIGH
            ),
        )
