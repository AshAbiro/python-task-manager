"""Tests for the Task model."""

import dataclasses
import json
import unittest
import uuid
from datetime import date

from task_manager.models import TASK_FIELDS, Task
from task_manager.validators import ValidationError
from tests.support import FIXED_NOW


def make_task(**overrides: object) -> Task:
    """Create a valid task at FIXED_NOW, applying field overrides."""
    task = Task.create(
        "Complete Python project",
        description="Develop and test the task manager",
        category="Study",
        priority="high",
        due_date="2026-12-05",
        now=FIXED_NOW,
    )
    return dataclasses.replace(task, **overrides) if overrides else task


class TaskCreationTests(unittest.TestCase):
    def test_create_sets_defaults_and_timestamps(self) -> None:
        task = make_task()
        self.assertEqual(task.title, "Complete Python project")
        self.assertEqual(task.status, "pending")
        self.assertEqual(task.created_at, "2026-12-02T10:00:00")
        self.assertEqual(task.updated_at, task.created_at)
        self.assertIsNone(task.completed_at)
        self.assertEqual(str(uuid.UUID(task.id)), task.id)

    def test_create_normalises_input(self) -> None:
        task = Task.create(
            "  Title  ", " desc ", "  ", "H", " 2026-01-01 ", now=FIXED_NOW
        )
        self.assertEqual(task.title, "Title")
        self.assertEqual(task.description, "desc")
        self.assertEqual(task.category, "General")
        self.assertEqual(task.priority, "high")
        self.assertEqual(task.due_date, "2026-01-01")

    def test_create_with_minimal_input(self) -> None:
        task = Task.create("Only a title", now=FIXED_NOW)
        self.assertEqual(task.description, "")
        self.assertEqual(task.priority, "medium")
        self.assertIsNone(task.due_date)

    def test_uuids_are_unique(self) -> None:
        ids = {Task.create(f"Task {n}", now=FIXED_NOW).id for n in range(500)}
        self.assertEqual(len(ids), 500)

    def test_invalid_input_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            Task.create("   ", now=FIXED_NOW)
        with self.assertRaises(ValidationError):
            Task.create("ok", priority="urgent", now=FIXED_NOW)
        with self.assertRaises(ValidationError):
            Task.create("ok", due_date="2026-02-30", now=FIXED_NOW)

    def test_task_is_immutable(self) -> None:
        task = make_task()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            task.title = "changed"  # type: ignore[misc]


class TaskInvariantTests(unittest.TestCase):
    def test_completed_task_requires_completed_at(self) -> None:
        with self.assertRaises(ValidationError):
            make_task(status="completed")

    def test_pending_task_must_not_have_completed_at(self) -> None:
        with self.assertRaises(ValidationError):
            make_task(completed_at="2026-12-02T11:00:00")

    def test_valid_completed_task(self) -> None:
        task = make_task(status="completed", completed_at="2026-12-02T11:00:00")
        self.assertTrue(task.is_completed)

    def test_non_normalised_values_are_rejected(self) -> None:
        for overrides in (
            {"title": " padded "},
            {"priority": "HIGH"},
            {"priority": "h"},
            {"category": ""},
            {"status": "Pending"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                make_task(**overrides)


class SerializationTests(unittest.TestCase):
    def test_to_dict_has_all_fields_in_order(self) -> None:
        data = make_task().to_dict()
        self.assertEqual(tuple(data), TASK_FIELDS)
        self.assertIsNone(data["completed_at"])

    def test_round_trip_through_json(self) -> None:
        task = make_task(status="completed", completed_at="2026-12-03T08:30:00")
        restored = Task.from_dict(json.loads(json.dumps(task.to_dict())))
        self.assertEqual(restored, task)

    def test_from_dict_rejects_missing_fields(self) -> None:
        data = make_task().to_dict()
        del data["priority"]
        with self.assertRaisesRegex(ValidationError, "missing"):
            Task.from_dict(data)

    def test_from_dict_rejects_unknown_fields(self) -> None:
        data = make_task().to_dict()
        data["tags"] = ["x"]
        with self.assertRaisesRegex(ValidationError, "unknown"):
            Task.from_dict(data)

    def test_from_dict_rejects_wrong_types(self) -> None:
        for field, value in (
            ("title", 5),
            ("due_date", 20261205),
            ("id", None),
            ("description", None),
            ("created_at", "yesterday"),
        ):
            data = make_task().to_dict()
            data[field] = value
            with self.subTest(field=field), self.assertRaises(ValidationError):
                Task.from_dict(data)

    def test_from_dict_rejects_non_objects(self) -> None:
        for value in ([], "task", None, 3):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Task.from_dict(value)


class DeadlineTests(unittest.TestCase):
    def test_overdue_when_pending_and_past_due(self) -> None:
        task = make_task(due_date="2026-12-01")
        self.assertTrue(task.is_overdue(date(2026, 12, 2)))

    def test_not_overdue_on_the_due_date_itself(self) -> None:
        task = make_task(due_date="2026-12-02")
        self.assertFalse(task.is_overdue(date(2026, 12, 2)))

    def test_completed_tasks_are_never_overdue(self) -> None:
        task = make_task(
            due_date="2020-01-01",
            status="completed",
            completed_at="2026-12-02T10:00:00",
        )
        self.assertFalse(task.is_overdue(date(2026, 12, 2)))

    def test_missing_deadline_is_never_overdue(self) -> None:
        task = make_task(due_date=None)
        self.assertIsNone(task.due)
        self.assertFalse(task.is_overdue(date(2999, 1, 1)))


if __name__ == "__main__":
    unittest.main()
