"""Tests for the TaskManager business logic."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from task_manager.manager import (
    SORT_BY_CREATED,
    SORT_BY_DUE_DATE,
    SORT_BY_PRIORITY,
    SORT_BY_TITLE,
    TaskManager,
    TaskNotFoundError,
    TaskStateError,
)
from task_manager.models import TASK_FIELDS, Task
from task_manager.storage import JSONStorage, StorageWriteError
from task_manager.validators import ValidationError
from tests.support import FakeClock, InMemoryStorage

MISSING_ID = "00000000-0000-4000-8000-000000000000"


class ManagerTestCase(unittest.TestCase):
    """Provides a manager with in-memory storage and a controllable clock."""

    def setUp(self) -> None:
        self.storage = InMemoryStorage()
        self.clock = FakeClock()
        self.manager = TaskManager(self.storage, clock=self.clock)

    def add(self, title: str, **kwargs: str | None) -> Task:
        """Add a task, advancing the clock one minute so order is distinct."""
        task = self.manager.add_task(title, **kwargs)
        self.clock.set(self.clock.now + timedelta(minutes=1))
        return task


class CreateAndReadTests(ManagerTestCase):
    def test_empty_manager(self) -> None:
        self.assertEqual(self.manager.tasks, [])
        self.assertEqual(self.manager.categories(), [])

    def test_add_task_saves_and_returns_task(self) -> None:
        task = self.manager.add_task("Write report", "Q4", "Work", "high", "2026-12-10")
        self.assertEqual(self.manager.tasks, [task])
        self.assertEqual(self.storage.saved, [task])
        self.assertEqual(task.created_at, "2026-12-02T10:00:00")
        self.assertEqual(task.status, "pending")

    def test_get_task_by_id(self) -> None:
        first = self.add("First")
        second = self.add("Second")
        self.assertEqual(self.manager.get_task(second.id), second)
        self.assertEqual(self.manager.get_task(first.id.upper()), first)

    def test_get_missing_or_invalid_id(self) -> None:
        with self.assertRaises(TaskNotFoundError):
            self.manager.get_task(MISSING_ID)
        with self.assertRaises(ValidationError):
            self.manager.get_task("")
        with self.assertRaises(ValidationError):
            self.manager.get_task("not-an-id")

    def test_invalid_add_does_not_save(self) -> None:
        with self.assertRaises(ValidationError):
            self.manager.add_task("   ")
        with self.assertRaises(ValidationError):
            self.manager.add_task("Ok", priority="critical")
        self.assertEqual(self.storage.save_count, 0)
        self.assertEqual(self.manager.tasks, [])

    def test_tasks_property_returns_a_copy(self) -> None:
        self.add("One")
        snapshot = self.manager.tasks
        snapshot.clear()
        self.assertEqual(len(self.manager.tasks), 1)

    def test_categories_are_unique_and_sorted(self) -> None:
        self.add("a", category="work")
        self.add("b", category="Home")
        self.add("c", category="Work")
        self.assertEqual(self.manager.categories(), ["Home", "work"])


class UpdateTests(ManagerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.task = self.add(
            "Original",
            description="desc",
            category="Home",
            priority="low",
            due_date="2026-12-10",
        )

    def test_update_changes_fields_and_timestamp(self) -> None:
        updated = self.manager.update_task(
            self.task.id, title="New", priority="high", category="Work"
        )
        self.assertEqual(updated.title, "New")
        self.assertEqual(updated.priority, "high")
        self.assertEqual(updated.category, "Work")
        self.assertEqual(updated.description, "desc", "unchanged fields are kept")
        self.assertEqual(updated.id, self.task.id)
        self.assertEqual(updated.created_at, self.task.created_at)
        self.assertEqual(updated.updated_at, "2026-12-02T10:01:00")
        self.assertEqual(self.storage.saved, [updated])

    def test_clear_optional_fields(self) -> None:
        updated = self.manager.update_task(self.task.id, description="", due_date=None)
        self.assertEqual(updated.description, "")
        self.assertIsNone(updated.due_date)

    def test_no_op_update_does_not_save_or_touch_timestamp(self) -> None:
        saves = self.storage.save_count
        same = self.manager.update_task(self.task.id, title="Original", priority="LOW")
        self.assertEqual(same, self.task)
        self.assertEqual(self.storage.save_count, saves)

    def test_invalid_update_values_are_rejected(self) -> None:
        for kwargs in ({"title": "  "}, {"priority": "x"}, {"due_date": "2026-13-01"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                self.manager.update_task(self.task.id, **kwargs)
        self.assertEqual(self.manager.get_task(self.task.id), self.task)

    def test_update_missing_task(self) -> None:
        with self.assertRaises(TaskNotFoundError):
            self.manager.update_task(MISSING_ID, title="x")

    def test_update_preserves_completion_state(self) -> None:
        done = self.manager.complete_task(self.task.id)
        updated = self.manager.update_task(self.task.id, title="Renamed")
        self.assertEqual(updated.status, "completed")
        self.assertEqual(updated.completed_at, done.completed_at)


class DeleteTests(ManagerTestCase):
    def test_delete_removes_only_the_selected_task(self) -> None:
        a, b, c = self.add("A"), self.add("B"), self.add("C")
        removed = self.manager.delete_task(b.id)
        self.assertEqual(removed, b)
        self.assertEqual(self.manager.tasks, [a, c])
        self.assertEqual(self.storage.saved, [a, c])

    def test_delete_missing_task(self) -> None:
        self.add("A")
        with self.assertRaises(TaskNotFoundError):
            self.manager.delete_task(MISSING_ID)
        self.assertEqual(len(self.manager.tasks), 1)


class CompleteAndReopenTests(ManagerTestCase):
    def test_complete_sets_status_and_timestamps(self) -> None:
        task = self.add("Do it")
        self.clock.set(datetime(2026, 12, 3, 8, 30, 0))
        done = self.manager.complete_task(task.id)
        self.assertEqual(done.status, "completed")
        self.assertEqual(done.completed_at, "2026-12-03T08:30:00")
        self.assertEqual(done.updated_at, "2026-12-03T08:30:00")

    def test_completing_twice_is_rejected_gracefully(self) -> None:
        task = self.add("Do it")
        done = self.manager.complete_task(task.id)
        saves = self.storage.save_count
        with self.assertRaises(TaskStateError):
            self.manager.complete_task(task.id)
        self.assertEqual(self.manager.get_task(task.id), done)
        self.assertEqual(self.storage.save_count, saves)

    def test_reopen_clears_completion(self) -> None:
        task = self.add("Do it")
        self.manager.complete_task(task.id)
        self.clock.set(datetime(2026, 12, 4, 9, 0, 0))
        reopened = self.manager.reopen_task(task.id)
        self.assertEqual(reopened.status, "pending")
        self.assertIsNone(reopened.completed_at)
        self.assertEqual(reopened.updated_at, "2026-12-04T09:00:00")

    def test_reopening_pending_task_is_rejected(self) -> None:
        task = self.add("Do it")
        with self.assertRaises(TaskStateError):
            self.manager.reopen_task(task.id)


class SearchAndFilterTests(ManagerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.report = self.add(
            "Write REPORT",
            description="quarterly numbers",
            category="Work",
            priority="high",
            due_date="2026-12-01",
        )
        self.milk = self.add(
            "Buy milk",
            description="semi-skimmed",
            category="Home",
            priority="low",
            due_date="2026-12-02",
        )
        self.gym = self.add(
            "Gym", category="Health", priority="medium", due_date="2026-11-01"
        )
        self.manager.complete_task(self.gym.id)
        self.read = self.add("Read book", category="home", priority="high")

    def test_search_is_case_insensitive_across_fields(self) -> None:
        self.assertEqual(
            [t.id for t in self.manager.search("report")], [self.report.id]
        )
        self.assertEqual([t.id for t in self.manager.search("SKIMMED")], [self.milk.id])
        self.assertEqual(
            [t.id for t in self.manager.search("hOmE")], [self.milk.id, self.read.id]
        )

    def test_search_with_no_results(self) -> None:
        self.assertEqual(self.manager.search("nothing-matches"), [])

    def test_search_rejects_blank_keyword(self) -> None:
        with self.assertRaises(ValidationError):
            self.manager.search("   ")

    def test_filter_by_status(self) -> None:
        pending = self.manager.filter_by_status("pending")
        self.assertEqual(
            {t.id for t in pending}, {self.report.id, self.milk.id, self.read.id}
        )
        self.assertEqual(
            [t.id for t in self.manager.filter_by_status("completed")], [self.gym.id]
        )
        with self.assertRaises(ValidationError):
            self.manager.filter_by_status("archived")

    def test_filter_by_priority(self) -> None:
        self.assertEqual(
            [t.id for t in self.manager.filter_by_priority("high")],
            [self.report.id, self.read.id],
        )
        self.assertEqual(
            [t.id for t in self.manager.filter_by_priority("low")], [self.milk.id]
        )
        self.assertEqual(
            [t.id for t in self.manager.filter_by_priority("medium")], [self.gym.id]
        )

    def test_filter_by_category_ignores_case(self) -> None:
        self.assertEqual(
            [t.id for t in self.manager.filter_by_category("HOME")],
            [self.milk.id, self.read.id],
        )
        self.assertEqual(self.manager.filter_by_category("Garden"), [])

    def test_overdue_excludes_completed_and_today(self) -> None:
        # Today is 2026-12-02: report (12-01) is overdue; milk (12-02) is due
        # today, so not overdue; gym (11-01) is completed, so never overdue.
        self.assertEqual([t.id for t in self.manager.overdue_tasks()], [self.report.id])

    def test_overdue_follows_the_clock(self) -> None:
        self.clock.set(datetime(2026, 12, 3, 0, 0, 0))
        self.assertEqual(
            {t.id for t in self.manager.overdue_tasks()}, {self.report.id, self.milk.id}
        )


class SortTests(ManagerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.b = self.add("banana", priority="low", due_date="2026-12-20")
        self.a = self.add("Apple", priority="high")
        self.c = self.add("cherry", priority="medium", due_date="2026-12-10")
        self.d = self.add("date", priority="high", due_date="2026-12-15")

    def ids(self, sort_by: str, descending: bool = False) -> list[str]:
        return [t.id for t in self.manager.sort_tasks(sort_by, descending=descending)]

    def test_sort_by_created(self) -> None:
        order = [self.b.id, self.a.id, self.c.id, self.d.id]
        self.assertEqual(self.ids(SORT_BY_CREATED), order)
        self.assertEqual(self.ids(SORT_BY_CREATED, True), order[::-1])

    def test_sort_by_title_is_case_insensitive(self) -> None:
        self.assertEqual(
            self.ids(SORT_BY_TITLE), [self.a.id, self.b.id, self.c.id, self.d.id]
        )
        self.assertEqual(
            self.ids(SORT_BY_TITLE, True), [self.d.id, self.c.id, self.b.id, self.a.id]
        )

    def test_sort_by_due_date_puts_missing_dates_last(self) -> None:
        self.assertEqual(
            self.ids(SORT_BY_DUE_DATE), [self.c.id, self.d.id, self.b.id, self.a.id]
        )
        self.assertEqual(
            self.ids(SORT_BY_DUE_DATE, True),
            [self.b.id, self.d.id, self.c.id, self.a.id],
        )

    def test_sort_by_priority_descending_is_high_first(self) -> None:
        # Ties (Apple, date are both high) keep creation order.
        self.assertEqual(
            self.ids(SORT_BY_PRIORITY, True),
            [self.a.id, self.d.id, self.c.id, self.b.id],
        )
        self.assertEqual(
            self.ids(SORT_BY_PRIORITY), [self.b.id, self.c.id, self.a.id, self.d.id]
        )

    def test_sorting_does_not_change_stored_order_or_identity(self) -> None:
        before = self.manager.tasks
        sorted_tasks = self.manager.sort_tasks(SORT_BY_TITLE)
        self.assertEqual(self.manager.tasks, before)
        for task in sorted_tasks:
            self.assertEqual(self.manager.get_task(task.id), task)

    def test_sort_a_subset(self) -> None:
        subset = [self.d, self.b]
        result = self.manager.sort_tasks(SORT_BY_TITLE, tasks=subset)
        self.assertEqual([t.id for t in result], [self.b.id, self.d.id])

    def test_unknown_sort_key(self) -> None:
        with self.assertRaises(ValueError):
            self.manager.sort_tasks("colour")

    def test_ties_keep_insertion_order_for_tasks_added_in_the_same_second(self) -> None:
        manager = TaskManager(InMemoryStorage(), clock=FakeClock())  # frozen clock
        added = [manager.add_task(name, priority="high") for name in "FEDCBA"]
        added_ids = [task.id for task in added]

        def ids(sort_by: str, descending: bool = False) -> list[str]:
            return [t.id for t in manager.sort_tasks(sort_by, descending=descending)]

        self.assertEqual(ids(SORT_BY_CREATED), added_ids)
        self.assertEqual(ids(SORT_BY_CREATED, True), added_ids[::-1])
        self.assertEqual(ids(SORT_BY_PRIORITY, True), added_ids)
        self.assertEqual(ids(SORT_BY_DUE_DATE), added_ids)

    def test_sort_empty_collection(self) -> None:
        empty = TaskManager(InMemoryStorage(), clock=FakeClock())
        for key in (SORT_BY_CREATED, SORT_BY_TITLE, SORT_BY_DUE_DATE, SORT_BY_PRIORITY):
            self.assertEqual(empty.sort_tasks(key), [])


class StatisticsTests(ManagerTestCase):
    def test_statistics_for_empty_collection(self) -> None:
        stats = self.manager.statistics()
        self.assertEqual(
            (
                stats.total,
                stats.pending,
                stats.completed,
                stats.overdue,
                stats.high_priority_pending,
            ),
            (0, 0, 0, 0, 0),
        )
        self.assertEqual(stats.completion_percentage, 0.0)

    def test_statistics_counts(self) -> None:
        overdue_high = self.add("a", priority="high", due_date="2026-11-30")
        self.add("b", priority="high")
        done_high_overdue = self.add("c", priority="high", due_date="2026-01-01")
        self.add("d", priority="low", due_date="2027-01-01")
        self.manager.complete_task(done_high_overdue.id)

        stats = self.manager.statistics()
        self.assertEqual(stats.total, 4)
        self.assertEqual(stats.pending, 3)
        self.assertEqual(stats.completed, 1)
        self.assertEqual(stats.overdue, 1, "completed tasks never count as overdue")
        self.assertEqual(stats.high_priority_pending, 2)
        self.assertAlmostEqual(stats.completion_percentage, 25.0)
        self.assertLessEqual(stats.overdue, stats.pending)
        self.assertEqual(self.manager.overdue_tasks()[0].id, overdue_high.id)

    def test_all_completed_is_100_percent(self) -> None:
        for title in ("x", "y"):
            self.manager.complete_task(self.add(title).id)
        self.assertEqual(self.manager.statistics().completion_percentage, 100.0)


class StorageFailureRollbackTests(ManagerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.task = self.add("Keep me", priority="low")
        self.before = self.manager.tasks
        self.storage.fail_on_save = True

    def assert_unchanged(self) -> None:
        self.assertEqual(self.manager.tasks, self.before)
        self.assertEqual(self.storage.saved, self.before)

    def test_failed_add_is_rolled_back(self) -> None:
        with self.assertRaises(StorageWriteError):
            self.manager.add_task("New")
        self.assert_unchanged()

    def test_failed_update_is_rolled_back(self) -> None:
        with self.assertRaises(StorageWriteError):
            self.manager.update_task(self.task.id, title="Changed")
        self.assert_unchanged()

    def test_failed_delete_is_rolled_back(self) -> None:
        with self.assertRaises(StorageWriteError):
            self.manager.delete_task(self.task.id)
        self.assert_unchanged()

    def test_failed_complete_and_reopen_are_rolled_back(self) -> None:
        with self.assertRaises(StorageWriteError):
            self.manager.complete_task(self.task.id)
        self.assert_unchanged()
        self.storage.fail_on_save = False
        self.manager.complete_task(self.task.id)
        completed = self.manager.tasks
        self.storage.fail_on_save = True
        with self.assertRaises(StorageWriteError):
            self.manager.reopen_task(self.task.id)
        self.assertEqual(self.manager.tasks, completed)


class PersistenceAcrossRestartTests(unittest.TestCase):
    def test_tasks_survive_a_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tasks.json"
            first = TaskManager(JSONStorage(path), clock=FakeClock())
            kept = first.add_task(
                "Persist me", "details", "Study", "high", "2026-12-24"
            )
            gone = first.add_task("Delete me")
            first.complete_task(kept.id)
            first.delete_task(gone.id)
            first.update_task(kept.id, description="edited")

            # A brand-new manager and storage object simulate a restart.
            second = TaskManager(JSONStorage(path), clock=FakeClock())
            self.assertEqual(second.tasks, first.tasks)
            restored = second.get_task(kept.id)
            self.assertEqual(restored.description, "edited")
            self.assertEqual(restored.status, "completed")
            self.assertEqual(restored.completed_at, "2026-12-02T10:00:00")
            self.assertEqual(restored.created_at, "2026-12-02T10:00:00")
            # The file on disk keeps tasks in insertion order with stable keys.
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([t["id"] for t in raw["tasks"]], [kept.id])
            self.assertEqual(list(raw["tasks"][0]), list(TASK_FIELDS))


if __name__ == "__main__":
    unittest.main()
