"""Interactive command-line interface.

The CLI is the only layer that talks to the user. It reads input through an
injectable ``input_func`` and writes through ``output_func`` so tests can
drive it with scripted answers and capture everything it prints.

Task selection is always done from a numbered snapshot of tasks shown on
screen. The number the user types is mapped back to that snapshot's task ID,
so sorting or filtering can never cause the wrong task to be modified.

Output uses plain ASCII so it renders correctly in Windows PowerShell.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from task_manager import __version__, validators
from task_manager.manager import (
    SORT_BY_CREATED,
    SORT_BY_DUE_DATE,
    SORT_BY_PRIORITY,
    SORT_BY_TITLE,
    UNSET,
    TaskManager,
    TaskManagerError,
)
from task_manager.models import Task
from task_manager.storage import JSONStorage, StorageError
from task_manager.validators import ValidationError

T = TypeVar("T")
InputFunc = Callable[[str], str]
OutputFunc = Callable[[str], None]

WIDTH = 60
MAX_ATTEMPTS = 3
CLEAR_MARKER = "-"
BYTE_ORDER_MARK = chr(0xFEFF)

# Table column widths. Total line width stays under 80 characters.
COL_NUMBER = 3
COL_TITLE = 24
COL_CATEGORY = 12
COL_PRIORITY = 8
COL_STATUS = 9
COL_DUE = 12

MAIN_MENU: tuple[tuple[str, str], ...] = (
    ("1", "Add Task"),
    ("2", "View All Tasks"),
    ("3", "Update Task"),
    ("4", "Delete Task"),
    ("5", "Complete Task"),
    ("6", "Reopen Task"),
    ("7", "Search Tasks"),
    ("8", "Filter Tasks"),
    ("9", "Sort Tasks"),
    ("10", "View Statistics"),
    ("0", "Exit"),
)

FILTER_MENU: tuple[tuple[str, str], ...] = (
    ("1", "Pending tasks"),
    ("2", "Completed tasks"),
    ("3", "Low priority"),
    ("4", "Medium priority"),
    ("5", "High priority"),
    ("6", "By category"),
    ("7", "Overdue tasks"),
    ("0", "Back to main menu"),
)

# choice -> (label, sort key, descending)
SORT_OPTIONS: dict[str, tuple[str, str, bool]] = {
    "1": ("Creation date (oldest first)", SORT_BY_CREATED, False),
    "2": ("Creation date (newest first)", SORT_BY_CREATED, True),
    "3": ("Title (A-Z)", SORT_BY_TITLE, False),
    "4": ("Title (Z-A)", SORT_BY_TITLE, True),
    "5": ("Due date (earliest first, no date last)", SORT_BY_DUE_DATE, False),
    "6": ("Due date (latest first, no date last)", SORT_BY_DUE_DATE, True),
    "7": ("Priority (high to low)", SORT_BY_PRIORITY, True),
    "8": ("Priority (low to high)", SORT_BY_PRIORITY, False),
}


class InputCancelledError(Exception):
    """The user cancelled an action or gave too many invalid answers."""


def char_width(character: str) -> int:
    """Return how many terminal columns a character occupies (0, 1 or 2).

    Wide East Asian characters (e.g. Chinese, Japanese) take two columns;
    combining accents and invisible format characters take none. This is an
    approximation: some emoji are drawn differently by different terminals.
    """
    # Mn/Me: combining marks (accents, Thai/Hindi vowel signs); Cf: invisible
    # formatting characters such as the zero-width joiner.
    if unicodedata.category(character) in ("Mn", "Me", "Cf"):
        return 0
    if unicodedata.east_asian_width(character) in ("W", "F"):
        return 2
    return 1


def display_width(text: str) -> int:
    """Return the number of terminal columns ``text`` occupies."""
    return sum(char_width(character) for character in text)


def truncate(text: str, width: int) -> str:
    """Shorten ``text`` to fit ``width`` columns, ending with '...' if cut."""
    if display_width(text) <= width:
        return text
    limit = width - 3 if width > 3 else width
    kept: list[str] = []
    used = 0
    for character in text:
        size = char_width(character)
        if used + size > limit:
            break
        kept.append(character)
        used += size
    return "".join(kept) + ("..." if width > 3 else "")


def fit(text: str, width: int) -> str:
    """Truncate ``text`` and pad it with spaces to exactly ``width`` columns."""
    shortened = truncate(text, width)
    return shortened + " " * (width - display_width(shortened))


class TaskManagerCLI:
    """Menu-driven terminal front end for :class:`TaskManager`."""

    def __init__(
        self,
        manager: TaskManager,
        input_func: InputFunc = input,
        output_func: OutputFunc = print,
    ) -> None:
        self.manager = manager
        self._input = input_func
        self._output = output_func
        self._actions: dict[str, Callable[[], None]] = {
            "1": self.add_task,
            "2": self.view_tasks,
            "3": self.update_task,
            "4": self.delete_task,
            "5": self.complete_task,
            "6": self.reopen_task,
            "7": self.search_tasks,
            "8": self.filter_tasks,
            "9": self.sort_tasks,
            "10": self.show_statistics,
        }

    # ------------------------------------------------------------ main loop

    def run(self) -> None:
        """Show the main menu until the user exits.

        Ctrl+C and end-of-input (Ctrl+Z / Ctrl+D) exit cleanly. Every change
        is saved as soon as it is made, so exiting never loses data.
        """
        try:
            while True:
                self.show_main_menu()
                choice = self._read_choice(MAIN_MENU)
                if choice == "0":
                    self.say("\n Goodbye! Your tasks are saved.")
                    return
                self._run_action(self._actions[choice])
        except (KeyboardInterrupt, EOFError):
            self.say("\n\n Exiting Task Manager. Your saved tasks are safe. Goodbye!")

    def _run_action(self, action: Callable[[], None]) -> None:
        """Run one menu action, turning expected errors into messages."""
        try:
            action()
        except InputCancelledError as cancelled:
            self.warning(str(cancelled) or "Action cancelled.")
        except StorageError as error:
            self.error(f"Could not save your changes: {error}")
            self.error("Nothing was changed. Please fix the problem and try again.")
        except (TaskManagerError, ValidationError) as error:
            self.error(str(error))
        self.pause()

    # ---------------------------------------------------------- output helpers

    def say(self, message: str = "") -> None:
        """Print a plain line."""
        self._output(message)

    def success(self, message: str) -> None:
        """Print a success message."""
        self.say(f" [OK] {message}")

    def warning(self, message: str) -> None:
        """Print a warning message."""
        self.say(f" [!] {message}")

    def error(self, message: str) -> None:
        """Print an error message."""
        self.say(f" [ERROR] {message}")

    def heading(self, title: str) -> None:
        """Print a section heading."""
        self.say()
        self.say("=" * WIDTH)
        self.say(title.center(WIDTH).rstrip())
        self.say("=" * WIDTH)

    def pause(self) -> None:
        """Wait for Enter before returning to the menu.

        Whatever is typed is ignored, so even invalid input cannot fail here.
        """
        self._input("\n Press Enter to return to the main menu...")

    def show_main_menu(self) -> None:
        """Print the dashboard header and the main menu."""
        stats = self.manager.statistics()
        self.heading(f"PYTHON TASK MANAGER v{__version__}")
        self.say()
        self.say(f" Total Tasks : {stats.total}")
        self.say(f" Pending     : {stats.pending}")
        self.say(f" Completed   : {stats.completed}")
        self.say(f" Overdue     : {stats.overdue}")
        self.say()
        self.say("-" * WIDTH)
        self._print_menu(MAIN_MENU)
        self.say("-" * WIDTH)

    def _print_menu(self, options: Sequence[tuple[str, str]]) -> None:
        self.say()
        for key, label in options:
            self.say(f" {'[' + key + ']':<5}{label}")
        self.say()

    def print_task_table(self, tasks: Sequence[Task]) -> None:
        """Print tasks as a numbered table (numbers start at 1)."""
        if not tasks:
            self.warning("No tasks to display.")
            return
        today = self.manager.today()
        header = (
            f" {'#':>{COL_NUMBER}}  {'Title':<{COL_TITLE}}"
            f"  {'Category':<{COL_CATEGORY}}"
            f"  {'Priority':<{COL_PRIORITY}}  {'Status':<{COL_STATUS}}  Due Date"
        )
        self.say()
        self.say(header)
        self.say(" " + "-" * (len(header) - 1 + COL_DUE - len("Due Date")))
        any_overdue = False
        for number, task in enumerate(tasks, start=1):
            due = task.due_date or "-"
            if task.is_overdue(today):
                due += " !"
                any_overdue = True
            self.say(
                f" {number:>{COL_NUMBER}}"
                f"  {fit(task.title, COL_TITLE)}"
                f"  {fit(task.category, COL_CATEGORY)}"
                f"  {task.priority:<{COL_PRIORITY}}  {task.status:<{COL_STATUS}}  {due}"
            )
        self.say()
        summary = f" {len(tasks)} task(s) shown."
        if any_overdue:
            summary += "  ! = overdue"
        self.say(summary)

    def print_task_details(self, task: Task) -> None:
        """Print every field of a single task."""
        self.heading("TASK DETAILS")
        overdue = " (OVERDUE)" if task.is_overdue(self.manager.today()) else ""
        rows = (
            ("Title", task.title),
            ("Description", task.description or "-"),
            ("Category", task.category),
            ("Priority", task.priority),
            ("Status", task.status),
            ("Due date", (task.due_date or "-") + overdue),
            ("Created at", task.created_at),
            ("Updated at", task.updated_at),
            ("Completed at", task.completed_at or "-"),
            ("ID", task.id),
        )
        for label, value in rows:
            self.say(f" {label:<13}: {value}")

    # ----------------------------------------------------------- input helpers

    def _read(self, prompt: str) -> str:
        """Read one line of input, rejecting excessively long input."""
        # Windows PowerShell 5.1 can put an invisible byte-order mark in front
        # of piped input; it is never meaningful, so drop it.
        raw = self._input(prompt).lstrip(BYTE_ORDER_MARK)
        return validators.validate_input_length(raw)

    def _ask(self, prompt: str, validator: Callable[[str], T]) -> T:
        """Prompt until ``validator`` accepts the answer.

        After MAX_ATTEMPTS invalid answers the action is cancelled so the user
        is never stuck in an endless loop.
        """
        for _ in range(MAX_ATTEMPTS):
            try:
                return validator(self._read(prompt))
            except ValidationError as error:
                self.error(str(error))
        raise InputCancelledError(
            "Too many invalid attempts. Returning to the main menu."
        )

    def _read_choice(self, options: Sequence[tuple[str, str]]) -> str:
        """Read a menu choice, re-prompting (without limit) on bad input."""
        valid = [key for key, _ in options]
        while True:
            try:
                return validators.validate_menu_choice(
                    self._read(" Enter your choice: "), valid
                )
            except ValidationError as error:
                self.error(str(error))

    def _confirm(self, prompt: str) -> bool:
        """Ask a yes/no question; invalid answers are re-asked."""
        return self._ask(f" {prompt} (y/n): ", validators.validate_confirmation)

    def select_task(self, tasks: Sequence[Task], action: str) -> Task:
        """Show ``tasks`` and let the user pick one by its number.

        The returned Task comes from the displayed snapshot, so its ID is the
        one the user saw on screen. Pressing Enter cancels.
        """
        snapshot = list(tasks)
        self.print_task_table(snapshot)

        def parse(raw: str) -> Task:
            if not raw.strip():
                raise InputCancelledError(f"{action.capitalize()} cancelled.")
            return snapshot[validators.validate_task_number(raw, len(snapshot))]

        return self._ask(
            f"\n Enter the number of the task to {action} (Enter to cancel): ", parse
        )

    # ----------------------------------------------------------------- actions

    def add_task(self) -> None:
        """Feature 1: collect details and create a task."""
        self.heading("ADD TASK")
        title = self._ask(" Title (required): ", validators.validate_title)
        description = self._ask(
            " Description (optional): ", validators.validate_description
        )
        category = self._ask(
            f" Category (Enter for '{validators.DEFAULT_CATEGORY}'): ",
            validators.validate_category,
        )
        priority = self._ask(
            " Priority [low/medium/high] (Enter for medium): ",
            lambda raw: validators.validate_priority(
                raw.strip() or validators.PRIORITY_MEDIUM
            ),
        )
        due_date = self._ask(
            " Due date YYYY-MM-DD (optional): ", validators.validate_due_date
        )
        task = self.manager.add_task(
            title=title,
            description=description,
            category=category,
            priority=priority,
            due_date=due_date,
        )
        self.success(f"Task '{task.title}' added.")

    def view_tasks(self) -> None:
        """Feature 2: list all tasks and optionally show one in detail."""
        self.heading("ALL TASKS")
        tasks = self.manager.tasks
        self.print_task_table(tasks)
        if not tasks:
            return

        def parse(raw: str) -> Task | None:
            if not raw.strip():
                return None
            return tasks[validators.validate_task_number(raw, len(tasks))]

        task = self._ask(
            "\n Enter a task number to see details (Enter to go back): ", parse
        )
        if task is not None:
            self.print_task_details(task)

    def update_task(self) -> None:
        """Feature 3: edit fields; Enter keeps a value, '-' clears it."""
        self.heading("UPDATE TASK")
        tasks = self.manager.tasks
        if not tasks:
            self.warning("There are no tasks to update.")
            return
        task = self.select_task(tasks, "update")
        self.print_task_details(task)
        self.say()
        self.say(" Press Enter to keep the current value.")
        self.say(
            f" Type '{CLEAR_MARKER}' to clear an optional field"
            " (description, due date)."
        )
        self.say()

        def keep_or(validate: Callable[[str], Any]) -> Callable[[str], Any]:
            """Blank input means "keep the current value"."""
            return lambda raw: UNSET if not raw.strip() else validate(raw)

        def clearable(validate: Callable[[str], Any]) -> Callable[[str], Any]:
            """Like keep_or, but CLEAR_MARKER clears the optional field."""

            def parse(raw: str) -> Any:
                if raw.strip() == CLEAR_MARKER:
                    return validate("")
                return keep_or(validate)(raw)

            return parse

        answers: dict[str, Any] = {
            "title": self._ask(
                f" Title [{task.title}]: ", keep_or(validators.validate_title)
            ),
            "description": self._ask(
                f" Description [{truncate(task.description, 40) or '-'}]: ",
                clearable(validators.validate_description),
            ),
            "category": self._ask(
                f" Category [{task.category}]: ", keep_or(validators.validate_category)
            ),
            "priority": self._ask(
                f" Priority [{task.priority}]: ", keep_or(validators.validate_priority)
            ),
            "due_date": self._ask(
                f" Due date [{task.due_date or '-'}]: ",
                clearable(validators.validate_due_date),
            ),
        }
        changes = {name: value for name, value in answers.items() if value is not UNSET}
        updated = self.manager.update_task(task.id, **changes)
        if updated == task:
            self.warning("No changes were made.")
        else:
            self.success(f"Task '{updated.title}' updated.")

    def delete_task(self) -> None:
        """Feature 4: delete a task after explicit confirmation."""
        self.heading("DELETE TASK")
        tasks = self.manager.tasks
        if not tasks:
            self.warning("There are no tasks to delete.")
            return
        task = self.select_task(tasks, "delete")
        if not self._confirm(f"Permanently delete '{task.title}'?"):
            self.warning("Deletion cancelled. The task was kept.")
            return
        self.manager.delete_task(task.id)
        self.success(f"Task '{task.title}' deleted.")

    def complete_task(self) -> None:
        """Feature 5: mark a pending task as completed."""
        self.heading("COMPLETE TASK")
        pending = self.manager.filter_by_status(validators.STATUS_PENDING)
        if not pending:
            if self.manager.tasks:
                self.warning("All tasks are already completed.")
            else:
                self.warning("There are no tasks to complete.")
            return
        task = self.select_task(pending, "complete")
        completed = self.manager.complete_task(task.id)
        self.success(f"Task '{completed.title}' marked as completed.")

    def reopen_task(self) -> None:
        """Feature 6: move a completed task back to pending."""
        self.heading("REOPEN TASK")
        completed = self.manager.filter_by_status(validators.STATUS_COMPLETED)
        if not completed:
            self.warning("There are no completed tasks to reopen.")
            return
        task = self.select_task(completed, "reopen")
        reopened = self.manager.reopen_task(task.id)
        self.success(f"Task '{reopened.title}' reopened (now pending).")

    def search_tasks(self) -> None:
        """Feature 7: keyword search across title, description, category."""
        self.heading("SEARCH TASKS")
        keyword = self._ask(" Search keyword: ", validators.validate_search_keyword)
        results = self.manager.search(keyword)
        if not results:
            self.warning(f"No tasks match '{keyword}'.")
            return
        self.say(f"\n Results for '{keyword}':")
        self.print_task_table(results)

    def filter_tasks(self) -> None:
        """Feature 8: show a filtered subset of tasks."""
        self.heading("FILTER TASKS")
        self._print_menu(FILTER_MENU)
        choice = self._read_choice(FILTER_MENU)
        if choice == "0":
            return
        if choice == "1":
            label, results = "Pending tasks", self.manager.filter_by_status("pending")
        elif choice == "2":
            label, results = (
                "Completed tasks",
                self.manager.filter_by_status("completed"),
            )
        elif choice in {"3", "4", "5"}:
            priority = {"3": "low", "4": "medium", "5": "high"}[choice]
            label = f"{priority.capitalize()} priority tasks"
            results = self.manager.filter_by_priority(priority)
        elif choice == "6":
            categories = self.manager.categories()
            if not categories:
                self.warning("There are no tasks, so there are no categories yet.")
                return
            self.say(f" Categories in use: {', '.join(categories)}")

            def parse_category(raw: str) -> str:
                if not raw.strip():
                    raise InputCancelledError("Filter cancelled.")
                return validators.validate_category(raw)

            category = self._ask(" Category (Enter to cancel): ", parse_category)
            label = f"Tasks in category '{category}'"
            results = self.manager.filter_by_category(category)
        else:
            label, results = "Overdue tasks", self.manager.overdue_tasks()

        self.say(f"\n {label}:")
        if results:
            self.print_task_table(results)
        else:
            self.warning("No tasks match this filter.")

    def sort_tasks(self) -> None:
        """Feature 9: display tasks in a chosen order (display only)."""
        self.heading("SORT TASKS")
        options = [(key, label) for key, (label, _, _) in SORT_OPTIONS.items()]
        options.append(("0", "Back to main menu"))
        self._print_menu(options)
        choice = self._read_choice(options)
        if choice == "0":
            return
        label, sort_by, descending = SORT_OPTIONS[choice]
        self.say(f"\n Tasks sorted by {label}:")
        self.print_task_table(self.manager.sort_tasks(sort_by, descending=descending))

    def show_statistics(self) -> None:
        """Feature 10: print summary statistics."""
        self.heading("TASK STATISTICS")
        stats = self.manager.statistics()
        percent = stats.completion_percentage
        filled = round(percent / 5)
        bar = "#" * filled + "-" * (20 - filled)
        self.say()
        self.say(f" Total tasks            : {stats.total}")
        self.say(f" Pending tasks          : {stats.pending}")
        self.say(f" Completed tasks        : {stats.completed}")
        self.say(f" Overdue tasks          : {stats.overdue}")
        self.say(f" High-priority pending  : {stats.high_priority_pending}")
        self.say(f" Completion             : [{bar}] {percent:.1f}%")


def resolve_corrupted_storage(
    storage: JSONStorage,
    problem: StorageError,
    input_func: InputFunc = input,
    output_func: OutputFunc = print,
) -> bool:
    """Explain a corrupted data file and ask how to proceed.

    Returns True only if the user typed ``yes`` and the file was safely
    renamed to a backup, so the application may start with an empty list.
    Returns False (leaving the file untouched) in every other case.
    """
    output_func("")
    output_func(" [ERROR] Your task file could not be loaded:")
    output_func(f"         {problem}")
    output_func("")
    output_func(" To protect your data, Task Manager will NOT overwrite this file.")
    output_func(" You can either:")
    output_func("   - exit now and repair the file yourself (default), or")
    output_func("   - type 'yes' to rename it to a .bak backup and start with")
    output_func("     an empty task list. Nothing is deleted.")
    output_func("")
    answer = input_func(" Back up the file and start fresh? Type 'yes' to confirm: ")
    if answer.lstrip(BYTE_ORDER_MARK).strip().lower() != "yes":
        output_func(" [!] No changes were made. Exiting.")
        return False
    backup = storage.backup_corrupted_file()
    output_func(f" [OK] The damaged file was saved as: {backup}")
    return True
