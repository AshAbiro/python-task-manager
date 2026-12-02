"""Tests for the command-line interface and the main entry point.

Unit tests drive :class:`TaskManagerCLI` with scripted input and captured
output. Integration tests launch ``main.py`` as a real subprocess with an
isolated ``--data-file`` in a temporary directory.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import main
from task_manager.cli import (
    COL_TITLE,
    TaskManagerCLI,
    display_width,
    fit,
    resolve_corrupted_storage,
    truncate,
)
from task_manager.manager import TaskManager
from task_manager.models import Task
from task_manager.storage import JSONStorage, StorageCorruptedError
from task_manager.validators import MAX_INPUT_LENGTH
from tests.support import CapturedOutput, FakeClock, InMemoryStorage, ScriptedInput

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAIN_SCRIPT = PROJECT_ROOT / "main.py"

ENTER = ""  # pressing Enter (e.g. at "Press Enter to return...")


class CLITestCase(unittest.TestCase):
    """Runs the CLI against in-memory storage with a fixed clock."""

    def setUp(self) -> None:
        self.storage = InMemoryStorage()
        self.clock = FakeClock()
        self.manager = TaskManager(self.storage, clock=self.clock)

    def run_cli(self, *answers: str | BaseException) -> CapturedOutput:
        """Run the full menu loop with the given answers, then return output.

        When the answers run out, ScriptedInput raises EOFError, which the
        CLI must treat as a graceful exit.
        """
        output = CapturedOutput()
        TaskManagerCLI(self.manager, ScriptedInput(answers), output).run()
        return output

    def add(self, title: str, **kwargs: str | None) -> Task:
        return self.manager.add_task(title, **kwargs)


class MenuTests(CLITestCase):
    def test_dashboard_shows_real_counts(self) -> None:
        self.add("Late", due_date="2026-01-01")
        done = self.add("Done")
        self.manager.complete_task(done.id)
        text = self.run_cli("0").text
        self.assertIn("PYTHON TASK MANAGER v1.0.0", text)
        self.assertIn(" Total Tasks : 2", text)
        self.assertIn(" Pending     : 1", text)
        self.assertIn(" Completed   : 1", text)
        self.assertIn(" Overdue     : 1", text)
        self.assertIn("[10] View Statistics", text)
        self.assertIn("Goodbye", text)

    def test_invalid_menu_choices_are_rejected(self) -> None:
        text = self.run_cli("99", "abc", "", "0").text
        self.assertIn("Invalid choice '99'", text)
        self.assertIn("Invalid choice 'abc'", text)
        self.assertIn("Please enter a menu option.", text)
        self.assertIn("Goodbye", text)

    def test_excessively_long_input_is_rejected(self) -> None:
        text = self.run_cli("1" * (MAX_INPUT_LENGTH + 1), "0").text
        self.assertIn("Input must be at most", text)

    def test_byte_order_mark_from_piped_input_is_ignored(self) -> None:
        bom = chr(0xFEFF)  # Windows PowerShell 5.1 may prefix piped input with it
        text = self.run_cli(bom + "0").text
        self.assertNotIn("Invalid choice", text)
        self.assertIn("Goodbye! Your tasks are saved.", text)

    def test_long_input_at_pause_prompt_does_not_crash(self) -> None:
        text = self.run_cli("10", "x" * (MAX_INPUT_LENGTH + 1), "0").text
        self.assertIn("TASK STATISTICS", text)
        self.assertIn("Goodbye! Your tasks are saved.", text)

    def test_keyboard_interrupt_exits_gracefully(self) -> None:
        text = self.run_cli(KeyboardInterrupt()).text
        self.assertIn("Exiting Task Manager", text)
        self.assertNotIn("Traceback", text)

    def test_keyboard_interrupt_mid_action_does_not_save(self) -> None:
        text = self.run_cli("1", "Half typed", KeyboardInterrupt()).text
        self.assertIn("Exiting Task Manager", text)
        self.assertEqual(self.manager.tasks, [])
        self.assertEqual(self.storage.save_count, 0)

    def test_end_of_input_exits_gracefully(self) -> None:
        text = self.run_cli().text
        self.assertIn("Exiting Task Manager", text)


class AddTaskTests(CLITestCase):
    def test_add_task_with_all_fields(self) -> None:
        text = self.run_cli(
            "1", "Write report", "Quarterly", "Work", "high", "2026-12-24", ENTER, "0"
        ).text
        self.assertIn("[OK] Task 'Write report' added.", text)
        [task] = self.storage.saved
        self.assertEqual(
            (task.title, task.description, task.category, task.priority, task.due_date),
            ("Write report", "Quarterly", "Work", "high", "2026-12-24"),
        )

    def test_add_task_with_defaults(self) -> None:
        self.run_cli("1", "Just a title", ENTER, ENTER, ENTER, ENTER, ENTER, "0")
        [task] = self.manager.tasks
        self.assertEqual(
            (task.category, task.priority, task.due_date, task.description),
            ("General", "medium", None, ""),
        )

    def test_invalid_values_are_reprompted(self) -> None:
        text = self.run_cli(
            "1",
            "   ",
            "Valid title",
            ENTER,
            ENTER,
            "urgent",
            "low",
            "2026-02-30",
            "31/12/2026",
            "2026-12-31",
            ENTER,
            "0",
        ).text
        self.assertIn("Title cannot be empty.", text)
        self.assertIn("Priority must be one of", text)
        self.assertIn("is not a real calendar date", text)
        self.assertIn("Date must use the format YYYY-MM-DD", text)
        [task] = self.manager.tasks
        self.assertEqual((task.priority, task.due_date), ("low", "2026-12-31"))

    def test_too_many_invalid_attempts_cancels(self) -> None:
        text = self.run_cli("1", "", " ", "\t", ENTER, "0").text
        self.assertIn("Too many invalid attempts", text)
        self.assertEqual(self.manager.tasks, [])

    def test_storage_failure_is_reported_not_hidden(self) -> None:
        self.storage.fail_on_save = True
        text = self.run_cli(
            "1", "Will fail", ENTER, ENTER, ENTER, ENTER, ENTER, "0"
        ).text
        self.assertIn("[ERROR] Could not save your changes", text)
        self.assertNotIn("[OK]", text)
        self.assertEqual(self.manager.tasks, [])


class ViewTasksTests(CLITestCase):
    def test_empty_collection(self) -> None:
        text = self.run_cli("2", ENTER, "0").text
        self.assertIn("No tasks to display.", text)

    def test_table_and_details(self) -> None:
        long_title = "A" * 90
        self.add(long_title, description="hidden in table", due_date="2026-01-01")
        output = self.run_cli("2", "1", ENTER, "0")
        rows = [line for line in output.lines if "AAAA" in line]
        table_row = rows[0]
        self.assertIn("AAAAAAAAAAAAAAAAAAAAA...", table_row)
        self.assertLess(len(table_row), 80, "long titles must not break the layout")
        self.assertIn("2026-01-01 !", table_row)
        self.assertIn("! = overdue", output.text)
        self.assertIn("Description  : hidden in table", output.text)
        self.assertIn("(OVERDUE)", output.text)

    def test_wide_characters_keep_columns_aligned(self) -> None:
        self.add("買い物" * 10, category="仕事" * 8)  # CJK
        self.add("Plain title", category="Home")
        output = self.run_cli("2", ENTER, ENTER, "0")
        rows = [line for line in output.lines if line[:6].strip().isdigit()]
        self.assertEqual(len(rows), 2)
        # The Priority column starts at the same terminal column in both rows.
        starts = {display_width(row[: row.index("medium")]) for row in rows}
        self.assertEqual(len(starts), 1)
        self.assertLess(max(display_width(row) for row in rows), 80)

    def test_display_width_and_fit(self) -> None:
        self.assertEqual(display_width("abc"), 3)
        self.assertEqual(display_width("買い"), 4)
        self.assertEqual(display_width("e\u0301"), 1)  # e + combining accent
        self.assertEqual(display_width(fit("買" * 20, 9)), 9)
        self.assertEqual(fit("ab", 5), "ab   ")
        # Thai SARA I (U+0E34) and Devanagari vowel sign U (U+0941) are
        # combining marks with combining class 0; they still take no column.
        self.assertEqual(display_width("ก\u0e34"), 1)
        self.assertEqual(display_width("क\u0941छ"), 2)

    def test_truncate_helper(self) -> None:
        self.assertEqual(truncate("short", 10), "short")
        self.assertEqual(truncate("exactly10!", 10), "exactly10!")
        self.assertEqual(truncate("this is too long", 10), "this is...")
        self.assertEqual(len(truncate("x" * 500, 24)), 24)


class UpdateTaskTests(CLITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.task = self.add(
            "Old title",
            description="old desc",
            category="Home",
            priority="low",
            due_date="2026-12-10",
        )

    def test_enter_keeps_values(self) -> None:
        text = self.run_cli(
            "3", "1", ENTER, ENTER, ENTER, ENTER, ENTER, ENTER, "0"
        ).text
        self.assertIn("No changes were made.", text)
        self.assertEqual(self.manager.tasks, [self.task])

    def test_update_some_fields(self) -> None:
        self.clock.set(datetime(2026, 12, 2, 12, 0, 0))
        self.run_cli("3", "1", "New title", ENTER, "Work", "h", ENTER, ENTER, "0")
        task = self.manager.get_task(self.task.id)
        self.assertEqual(
            (task.title, task.description, task.category, task.priority, task.due_date),
            ("New title", "old desc", "Work", "high", "2026-12-10"),
        )
        self.assertEqual(task.updated_at, "2026-12-02T12:00:00")

    def test_dash_clears_optional_fields(self) -> None:
        self.run_cli("3", "1", ENTER, "-", ENTER, ENTER, "-", ENTER, "0")
        task = self.manager.get_task(self.task.id)
        self.assertEqual(task.description, "")
        self.assertIsNone(task.due_date)

    def test_invalid_task_number_and_cancel(self) -> None:
        text = self.run_cli("3", "5", "abc", ENTER, ENTER, "0").text
        self.assertIn("Please enter a task number between 1 and 1.", text)
        self.assertIn("Update cancelled.", text)
        self.assertEqual(self.manager.tasks, [self.task])

    def test_update_with_no_tasks(self) -> None:
        self.manager.delete_task(self.task.id)
        text = self.run_cli("3", ENTER, "0").text
        self.assertIn("There are no tasks to update.", text)


class DeleteTaskTests(CLITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.keep = self.add("Keep")
        self.remove = self.add("Remove")

    def test_delete_after_confirmation(self) -> None:
        text = self.run_cli("4", "2", "y", ENTER, "0").text
        self.assertIn("Task 'Remove' deleted.", text)
        self.assertEqual(self.manager.tasks, [self.keep])

    def test_declining_keeps_task(self) -> None:
        text = self.run_cli("4", "2", "n", ENTER, "0").text
        self.assertIn("Deletion cancelled", text)
        self.assertEqual(len(self.manager.tasks), 2)

    def test_invalid_confirmation_is_reasked(self) -> None:
        text = self.run_cli("4", "1", "maybe", "yes", ENTER, "0").text
        self.assertIn("Please answer 'y' (yes) or 'n' (no).", text)
        self.assertEqual(self.manager.tasks, [self.remove])

    def test_repeated_invalid_confirmation_keeps_task(self) -> None:
        self.run_cli("4", "1", "sure", "ok", "please", ENTER, "0")
        self.assertEqual(len(self.manager.tasks), 2)

    def test_invalid_selection_is_rejected(self) -> None:
        text = self.run_cli("4", "0", "3", "-1", ENTER, "0").text
        self.assertIn("between 1 and 2", text)
        self.assertEqual(len(self.manager.tasks), 2)


class CompleteReopenTests(CLITestCase):
    def test_complete_lists_only_pending_and_maps_to_correct_task(self) -> None:
        first = self.add("First")
        second = self.add("Second")
        self.manager.complete_task(first.id)
        # Only "Second" is pending, so it is number 1 in the selection list.
        text = self.run_cli("5", "1", ENTER, "0").text
        self.assertIn("Task 'Second' marked as completed.", text)
        self.assertTrue(self.manager.get_task(second.id).is_completed)

    def test_complete_when_all_completed(self) -> None:
        self.manager.complete_task(self.add("Only").id)
        text = self.run_cli("5", ENTER, "0").text
        self.assertIn("All tasks are already completed.", text)

    def test_reopen(self) -> None:
        task = self.add("Finished")
        self.manager.complete_task(task.id)
        text = self.run_cli("6", "1", ENTER, "0").text
        self.assertIn("reopened", text)
        reopened = self.manager.get_task(task.id)
        self.assertEqual(reopened.status, "pending")
        self.assertIsNone(reopened.completed_at)

    def test_reopen_with_nothing_completed(self) -> None:
        self.add("Pending")
        text = self.run_cli("6", ENTER, "0").text
        self.assertIn("There are no completed tasks to reopen.", text)


class SearchFilterSortTests(CLITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add("Buy milk", category="Home", priority="low", due_date="2026-11-01")
        self.add(
            "Write report", category="Work", priority="high", due_date="2026-12-20"
        )
        self.add("Call mum", category="home", priority="medium")

    def test_search(self) -> None:
        text = self.run_cli("7", "MILK", ENTER, "0").text
        self.assertIn("Results for 'MILK'", text)
        self.assertIn("Buy milk", text)
        self.assertIn("1 task(s) shown.", text)

    def test_search_no_results(self) -> None:
        text = self.run_cli("7", "zebra", ENTER, "0").text
        self.assertIn("No tasks match 'zebra'.", text)

    def test_filter_by_category_and_overdue(self) -> None:
        text = self.run_cli("8", "6", "HOME", ENTER, "8", "7", ENTER, "0").text
        self.assertIn("Categories in use: Home, Work", text)
        self.assertIn("2 task(s) shown.", text)
        self.assertIn("Overdue tasks:", text)

    def test_filter_with_no_matches(self) -> None:
        text = self.run_cli("8", "2", ENTER, "0").text
        self.assertIn("No tasks match this filter.", text)

    def test_sort_by_priority_high_first(self) -> None:
        output = self.run_cli("9", "7", ENTER, "0")
        rows = [
            line
            for line in output.lines
            if line.strip()[:1].isdigit() and ("pending" in line)
        ]
        self.assertEqual([row.split()[0] for row in rows], ["1", "2", "3"])
        self.assertIn("Write report", rows[0])
        self.assertIn("Buy milk", rows[2])

    @staticmethod
    def table_titles(output: CapturedOutput) -> list[str]:
        """Return the Title column of every task-table row, in display order."""
        prefix_width = 6  # " " + 3-wide number + 2 spaces
        return [
            line[prefix_width : prefix_width + COL_TITLE].rstrip()
            for line in output.lines
            if line[:prefix_width].strip().isdigit()
        ]

    def test_every_filter_option_shows_exactly_the_right_tasks(self) -> None:
        call = self.manager.search("Call mum")[0]
        self.manager.complete_task(call.id)
        expected = {
            ("1",): ["Buy milk", "Write report"],
            ("2",): ["Call mum"],
            ("3",): ["Buy milk"],
            ("4",): ["Call mum"],
            ("5",): ["Write report"],
            ("6", "HOME"): ["Buy milk", "Call mum"],
            ("7",): ["Buy milk"],  # pending + due 2026-11-01 < today 2026-12-02
        }
        for answers, titles in expected.items():
            with self.subTest(filter=answers):
                output = self.run_cli("8", *answers, ENTER, "0")
                self.assertEqual(self.table_titles(output), titles)
                self.assertIn(f"{len(titles)} task(s) shown.", output.text)

    def test_every_sort_option_orders_rows_correctly(self) -> None:
        # All three tasks share one creation second (the clock is frozen), so
        # the creation-date sorts also prove that ties keep insertion order.
        buy, write, call = "Buy milk", "Write report", "Call mum"
        expected = {
            "1": [buy, write, call],
            "2": [call, write, buy],
            "3": [buy, call, write],
            "4": [write, call, buy],
            "5": [buy, write, call],  # no due date last
            "6": [write, buy, call],  # no due date still last
            "7": [write, call, buy],  # high, medium, low
            "8": [buy, call, write],
        }
        for choice, titles in expected.items():
            with self.subTest(sort=choice):
                output = self.run_cli("9", choice, ENTER, "0")
                self.assertEqual(self.table_titles(output), titles)

    def test_blank_category_filter_cancels(self) -> None:
        text = self.run_cli("8", "6", ENTER, ENTER, "0").text
        self.assertIn("Filter cancelled.", text)
        self.assertNotIn("Tasks in category", text)

    def test_sort_does_not_change_selection_mapping(self) -> None:
        # Sort by title (Z-A) for display, then complete task #1 from the
        # complete menu, which always lists pending tasks in creation order.
        self.run_cli("9", "4", ENTER, "5", "1", ENTER, "0")
        completed = self.manager.filter_by_status("completed")
        self.assertEqual([t.title for t in completed], ["Buy milk"])


class StatisticsTests(CLITestCase):
    def test_statistics_screen(self) -> None:
        self.add("a", priority="high", due_date="2026-01-01")
        done = self.add("b")
        self.manager.complete_task(done.id)
        text = self.run_cli("10", ENTER, "0").text
        self.assertIn("Total tasks            : 2", text)
        self.assertIn("Overdue tasks          : 1", text)
        self.assertIn("High-priority pending  : 1", text)
        self.assertIn("50.0%", text)

    def test_statistics_with_no_tasks(self) -> None:
        text = self.run_cli("10", ENTER, "0").text
        self.assertIn("0.0%", text)


class CorruptedStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "tasks.json"
        self.path.write_text("{ this is not json", encoding="utf-8")
        self.storage = JSONStorage(self.path)

    def problem(self) -> StorageCorruptedError:
        try:
            self.storage.load()
        except StorageCorruptedError as error:
            return error
        self.fail("expected StorageCorruptedError")

    def test_default_answer_leaves_file_untouched(self) -> None:
        for answer in ("", "n", "y", "YES please"):
            with self.subTest(answer=answer):
                output = CapturedOutput()
                ok = resolve_corrupted_storage(
                    self.storage, self.problem(), ScriptedInput([answer]), output
                )
                self.assertFalse(ok)
                self.assertEqual(
                    self.path.read_text(encoding="utf-8"), "{ this is not json"
                )
                self.assertEqual(list(self.path.parent.glob("*.bak")), [])

    def test_yes_backs_up_and_starts_fresh(self) -> None:
        output = CapturedOutput()
        ok = resolve_corrupted_storage(
            self.storage, self.problem(), ScriptedInput(["yes"]), output
        )
        self.assertTrue(ok)
        [backup] = self.path.parent.glob("*.bak")
        self.assertEqual(backup.read_text(encoding="utf-8"), "{ this is not json")
        self.assertFalse(self.path.exists())
        self.assertEqual(self.storage.load(), [])

    def test_main_refuses_to_start_on_corrupted_file(self) -> None:
        output = CapturedOutput()
        code = main.main(["--data-file", str(self.path)], ScriptedInput([""]), output)
        self.assertEqual(code, main.EXIT_ERROR)
        self.assertIn("will NOT overwrite", output.text)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{ this is not json")

    def test_main_interrupt_at_recovery_prompt(self) -> None:
        output = CapturedOutput()
        code = main.main(
            ["--data-file", str(self.path)],
            ScriptedInput([KeyboardInterrupt()]),
            output,
        )
        self.assertEqual(code, main.EXIT_ERROR)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{ this is not json")

    def test_main_recovers_after_yes(self) -> None:
        output = CapturedOutput()
        code = main.main(
            ["--data-file", str(self.path)], ScriptedInput(["yes", "0"]), output
        )
        self.assertEqual(code, main.EXIT_OK)
        self.assertEqual(len(list(self.path.parent.glob("*.bak"))), 1)
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8")),
            {"version": 1, "tasks": []},
        )


class CLIIntegrationTests(unittest.TestCase):
    """Run main.py in a real subprocess with an isolated data file."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.data_file = self.tmp / "sub" / "tasks.json"

    def launch(
        self, *lines: str, close_stdin_early: bool = False
    ) -> subprocess.CompletedProcess[str]:
        """Run main.py from an unrelated working directory."""
        stdin = "\n".join(lines) + ("" if close_stdin_early else "\n")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        return subprocess.run(
            [sys.executable, str(MAIN_SCRIPT), "--data-file", str(self.data_file)],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=self.tmp,
            env=env,
            timeout=60,
            check=False,
        )

    def stored_titles(self) -> list[str]:
        data = json.loads(self.data_file.read_text(encoding="utf-8"))
        return [task["title"] for task in data["tasks"]]

    def test_full_workflow_and_persistence_across_restarts(self) -> None:
        first = self.launch(
            "1",
            "Plan trip",
            "Book hotel",
            "Travel",
            "high",
            "2026-12-20",
            "",
            "1",
            "Café visit",
            "",
            "",
            "low",
            "",
            "",
            "5",
            "1",
            "",
            "0",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stderr, "")
        self.assertIn("Task 'Plan trip' added.", first.stdout)
        self.assertIn("Task 'Plan trip' marked as completed.", first.stdout)
        self.assertEqual(self.stored_titles(), ["Plan trip", "Café visit"])

        # View (Enter skips details, Enter leaves the pause), delete #2, stats.
        second = self.launch("2", "", "", "4", "2", "y", "", "10", "", "0")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(" Total Tasks : 2", second.stdout, "tasks loaded after restart")
        self.assertIn("Plan trip", second.stdout)
        self.assertIn("Café visit", second.stdout)
        self.assertIn("Task 'Café visit' deleted.", second.stdout)
        self.assertIn("100.0%", second.stdout)

        third = self.launch("0")
        self.assertIn(" Total Tasks : 1", third.stdout)
        self.assertIn(" Completed   : 1", third.stdout)
        self.assertEqual(self.stored_titles(), ["Plan trip"])

    def test_end_of_input_exits_cleanly(self) -> None:
        result = self.launch("1", "Unfinished", close_stdin_early=True)
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        self.assertIn("Exiting Task Manager", result.stdout)
        self.assertEqual(self.stored_titles(), [], "half-entered task is not saved")

    def test_corrupted_file_is_not_overwritten(self) -> None:
        self.data_file.parent.mkdir(parents=True)
        self.data_file.write_text('{"version": 1, "tasks": [oops]}', encoding="utf-8")
        result = self.launch("", "0")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        self.assertEqual(
            self.data_file.read_text(encoding="utf-8"),
            '{"version": 1, "tasks": [oops]}',
        )

    def test_version_flag(self) -> None:
        result = subprocess.run(
            [sys.executable, str(MAIN_SCRIPT), "--version"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("Task Manager 1.0.0", result.stdout)


if __name__ == "__main__":
    unittest.main()
