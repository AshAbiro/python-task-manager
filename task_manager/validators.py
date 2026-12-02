"""Reusable input validation functions.

Every validator accepts raw user input (or a stored value), returns a
normalised value, and raises :class:`ValidationError` with a human-readable
message when the value is not acceptable. Validators never print anything
and never read from the terminal, so they can be reused by the model, the
business logic, and the command-line interface alike.

Field-length limits (documented in the README and user guide):

* Title: 1-100 characters
* Description: 0-500 characters
* Category: 1-30 characters (defaults to ``General`` when left blank)
* Search keyword: 1-100 characters
* Any single line of terminal input: at most 1000 characters
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Iterable
from datetime import date, datetime

MAX_TITLE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 500
MAX_CATEGORY_LENGTH = 30
MAX_KEYWORD_LENGTH = 100
MAX_INPUT_LENGTH = 1000

DEFAULT_CATEGORY = "General"

PRIORITY_LOW = "low"
PRIORITY_MEDIUM = "medium"
PRIORITY_HIGH = "high"
PRIORITIES: tuple[str, ...] = (PRIORITY_LOW, PRIORITY_MEDIUM, PRIORITY_HIGH)

STATUS_PENDING = "pending"
STATUS_COMPLETED = "completed"
STATUSES: tuple[str, ...] = (STATUS_PENDING, STATUS_COMPLETED)

DATE_FORMAT = "%Y-%m-%d"
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"

# [0-9] rather than \d: in Python, \d also matches non-ASCII digits.
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TIMESTAMP_PATTERN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
)

# Short aliases accepted for priorities, e.g. "h" or "3" for "high".
_PRIORITY_ALIASES = {
    "l": PRIORITY_LOW,
    "1": PRIORITY_LOW,
    "m": PRIORITY_MEDIUM,
    "2": PRIORITY_MEDIUM,
    "h": PRIORITY_HIGH,
    "3": PRIORITY_HIGH,
}

# Unicode categories: Cc = control, Cs = surrogate, Zl/Zp = line/paragraph
# separators.
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs", "Zl", "Zp"})
# Invisible characters that reverse the direction of the text after them.
_BIDI_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")

_YES_ANSWERS = frozenset({"y", "yes"})
_NO_ANSWERS = frozenset({"n", "no"})


class ValidationError(ValueError):
    """Raised when a value fails validation."""


def _require_str(value: object, field_name: str) -> str:
    """Return ``value`` if it is a string, otherwise raise ValidationError."""
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text.")
    return value


def _check_length(value: str, field_name: str, maximum: int) -> None:
    """Raise ValidationError if ``value`` is longer than ``maximum``."""
    if len(value) > maximum:
        raise ValidationError(
            f"{field_name} must be at most {maximum} characters (got {len(value)})."
        )


def _is_forbidden_character(character: str) -> bool:
    """Return True for characters that could break the terminal layout.

    Ordinary Unicode text (accents, CJK, emoji, non-breaking spaces) is
    allowed; control characters, line/paragraph separators, lone surrogates,
    and bidirectional overrides are not.
    """
    return (
        unicodedata.category(character) in _FORBIDDEN_CATEGORIES
        or character in _BIDI_CONTROLS
    )


def _check_printable(value: str, field_name: str) -> None:
    """Reject control characters such as newlines, tabs or escape codes."""
    if any(_is_forbidden_character(character) for character in value):
        raise ValidationError(
            f"{field_name} must not contain control characters or line breaks."
        )


def validate_input_length(raw: str) -> str:
    """Reject a single line of terminal input that is excessively long."""
    _require_str(raw, "Input")
    _check_length(raw, "Input", MAX_INPUT_LENGTH)
    return raw


def validate_title(raw: object) -> str:
    """Return a stripped, non-empty title of at most 100 characters."""
    title = _require_str(raw, "Title").strip()
    if not title:
        raise ValidationError("Title cannot be empty.")
    _check_length(title, "Title", MAX_TITLE_LENGTH)
    _check_printable(title, "Title")
    return title


def validate_description(raw: object) -> str:
    """Return a stripped description (may be empty) of at most 500 characters."""
    description = _require_str(raw, "Description").strip()
    _check_length(description, "Description", MAX_DESCRIPTION_LENGTH)
    _check_printable(description, "Description")
    return description


def validate_category(raw: object) -> str:
    """Return a stripped category, using ``General`` when blank."""
    category = _require_str(raw, "Category").strip()
    if not category:
        return DEFAULT_CATEGORY
    _check_length(category, "Category", MAX_CATEGORY_LENGTH)
    _check_printable(category, "Category")
    return category


def validate_priority(raw: object) -> str:
    """Return ``low``, ``medium`` or ``high``.

    Matching is case-insensitive and the aliases ``l/m/h`` and ``1/2/3`` are
    accepted for convenience.
    """
    text = _require_str(raw, "Priority").strip().lower()
    if text in PRIORITIES:
        return text
    if text in _PRIORITY_ALIASES:
        return _PRIORITY_ALIASES[text]
    raise ValidationError("Priority must be one of: low, medium, high.")


def validate_status(raw: object) -> str:
    """Return ``pending`` or ``completed`` (case-insensitive)."""
    text = _require_str(raw, "Status").strip().lower()
    if text not in STATUSES:
        raise ValidationError("Status must be one of: pending, completed.")
    return text


def parse_date(raw: str) -> date:
    """Parse a strict ``YYYY-MM-DD`` string into a :class:`date`.

    Raises ValidationError for the wrong format and for impossible calendar
    dates such as ``2026-02-30``.
    """
    text = _require_str(raw, "Date").strip()
    if not _DATE_PATTERN.fullmatch(text):
        raise ValidationError("Date must use the format YYYY-MM-DD (e.g. 2026-12-31).")
    try:
        return datetime.strptime(text, DATE_FORMAT).date()
    except ValueError:
        raise ValidationError(f"'{text}' is not a real calendar date.") from None


def validate_due_date(raw: object) -> str | None:
    """Return a normalised ``YYYY-MM-DD`` string, or ``None`` when blank.

    Past dates are allowed on purpose: users may record work that is already
    late.
    """
    if raw is None:
        return None
    text = _require_str(raw, "Due date").strip()
    if not text:
        return None
    return parse_date(text).strftime(DATE_FORMAT)


def parse_timestamp(raw: object, field_name: str = "Timestamp") -> datetime:
    """Parse a stored ``YYYY-MM-DDTHH:MM:SS`` local timestamp."""
    text = _require_str(raw, field_name)
    if not _TIMESTAMP_PATTERN.fullmatch(text):
        raise ValidationError(f"{field_name} must use the format YYYY-MM-DDTHH:MM:SS.")
    try:
        return datetime.strptime(text, TIMESTAMP_FORMAT)
    except ValueError:
        raise ValidationError(
            f"{field_name} '{text}' is not a real date/time."
        ) from None


def format_timestamp(moment: datetime) -> str:
    """Format a datetime using the application's timestamp convention."""
    return moment.strftime(TIMESTAMP_FORMAT)


def validate_task_id(raw: object) -> str:
    """Return a canonical lowercase UUID string or raise ValidationError."""
    text = _require_str(raw, "Task ID").strip()
    if not text:
        raise ValidationError("Task ID is missing.")
    try:
        parsed = uuid.UUID(text)
    except ValueError:
        raise ValidationError(f"'{text}' is not a valid task ID.") from None
    canonical = str(parsed)
    if canonical != text.lower():
        # uuid.UUID also accepts forms like "{...}" or "urn:uuid:..." which we
        # do not want in stored data.
        raise ValidationError(f"'{text}' is not a valid task ID.")
    return canonical


def validate_menu_choice(raw: str, valid_choices: Iterable[str]) -> str:
    """Return the stripped choice if it is one of ``valid_choices``."""
    choices = list(valid_choices)
    choice = _require_str(raw, "Choice").strip()
    if choice not in choices:
        raise ValidationError(
            f"Invalid choice '{choice}'. Please enter one of: {', '.join(choices)}."
            if choice
            else "Please enter a menu option."
        )
    return choice


def validate_task_number(raw: str, task_count: int) -> int:
    """Convert a 1-based task number into a 0-based list index."""
    text = _require_str(raw, "Task number").strip()
    if task_count <= 0:
        raise ValidationError("There are no tasks to choose from.")
    if not text.isdecimal() or not text.isascii():
        raise ValidationError(f"Please enter a task number between 1 and {task_count}.")
    number = int(text)
    if not 1 <= number <= task_count:
        raise ValidationError(f"Please enter a task number between 1 and {task_count}.")
    return number - 1


def validate_confirmation(raw: str) -> bool:
    """Return True for yes/y and False for no/n; anything else is invalid."""
    answer = _require_str(raw, "Answer").strip().lower()
    if answer in _YES_ANSWERS:
        return True
    if answer in _NO_ANSWERS:
        return False
    raise ValidationError("Please answer 'y' (yes) or 'n' (no).")


def validate_search_keyword(raw: str) -> str:
    """Return a stripped, non-empty search keyword of at most 100 characters."""
    keyword = _require_str(raw, "Search keyword").strip()
    if not keyword:
        raise ValidationError("Search keyword cannot be empty.")
    _check_length(keyword, "Search keyword", MAX_KEYWORD_LENGTH)
    # The keyword is echoed back to the screen, so it gets the same check as
    # stored text (no terminal escape codes).
    _check_printable(keyword, "Search keyword")
    return keyword
