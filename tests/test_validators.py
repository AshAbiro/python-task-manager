"""Tests for task_manager.validators."""

import unittest
from datetime import date, datetime

from task_manager import validators as v
from task_manager.validators import ValidationError

# "2026-12-31" written with full-width digits, which must be rejected.
FULL_WIDTH_DATE = "".join(chr(0xFF10 + int(d)) for d in "2026") + "-12-31"


class TitleValidationTests(unittest.TestCase):
    def test_valid_title_is_stripped(self) -> None:
        self.assertEqual(v.validate_title("  Write report  "), "Write report")

    def test_empty_title_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            v.validate_title("")

    def test_whitespace_only_title_is_rejected(self) -> None:
        for raw in ("   ", "\t", " \t  "):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_title(raw)

    def test_title_length_limit(self) -> None:
        self.assertEqual(len(v.validate_title("x" * v.MAX_TITLE_LENGTH)), 100)
        with self.assertRaises(ValidationError):
            v.validate_title("x" * (v.MAX_TITLE_LENGTH + 1))

    def test_title_with_control_characters_is_rejected(self) -> None:
        for raw in (
            "line one\nline two",
            "tab\there",
            "esc\x1b[31mred",
            "line\u2028sep",
            "evil\u202etxt.exe",
            "nul\x00",
        ):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_title(raw)

    def test_ordinary_unicode_spacing_and_emoji_are_allowed(self) -> None:
        for raw in (
            "New\u00a0York trip",
            "買い物\u3000リスト",
            "Family \U0001f468\u200d\U0001f469\u200d\U0001f467 dinner",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(v.validate_title(raw), raw)

    def test_non_string_title_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            v.validate_title(42)

    def test_unicode_title_is_allowed(self) -> None:
        self.assertEqual(v.validate_title("Café plans"), "Café plans")


class OptionalTextValidationTests(unittest.TestCase):
    def test_description_may_be_empty(self) -> None:
        self.assertEqual(v.validate_description("   "), "")

    def test_description_length_limit(self) -> None:
        v.validate_description("d" * v.MAX_DESCRIPTION_LENGTH)
        with self.assertRaises(ValidationError):
            v.validate_description("d" * (v.MAX_DESCRIPTION_LENGTH + 1))

    def test_blank_category_defaults_to_general(self) -> None:
        self.assertEqual(v.validate_category("  "), v.DEFAULT_CATEGORY)

    def test_category_is_stripped_and_limited(self) -> None:
        self.assertEqual(v.validate_category(" Study "), "Study")
        with self.assertRaises(ValidationError):
            v.validate_category("c" * (v.MAX_CATEGORY_LENGTH + 1))


class PriorityAndStatusTests(unittest.TestCase):
    def test_valid_priorities_case_insensitive(self) -> None:
        self.assertEqual(v.validate_priority("HIGH"), "high")
        self.assertEqual(v.validate_priority(" Medium "), "medium")

    def test_priority_aliases(self) -> None:
        self.assertEqual(v.validate_priority("l"), "low")
        self.assertEqual(v.validate_priority("2"), "medium")
        self.assertEqual(v.validate_priority("h"), "high")

    def test_invalid_priorities(self) -> None:
        for raw in ("", "urgent", "4", "hi", "0"):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_priority(raw)

    def test_valid_and_invalid_status(self) -> None:
        self.assertEqual(v.validate_status("Completed"), "completed")
        self.assertEqual(v.validate_status("pending"), "pending")
        for raw in ("done", "", "in progress"):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_status(raw)


class DateValidationTests(unittest.TestCase):
    def test_valid_date(self) -> None:
        self.assertEqual(v.validate_due_date("2026-12-31"), "2026-12-31")
        self.assertEqual(v.parse_date("2026-12-31"), date(2026, 12, 31))

    def test_blank_or_none_due_date_means_no_deadline(self) -> None:
        self.assertIsNone(v.validate_due_date(""))
        self.assertIsNone(v.validate_due_date("   "))
        self.assertIsNone(v.validate_due_date(None))

    def test_past_due_dates_are_allowed(self) -> None:
        self.assertEqual(v.validate_due_date("1999-01-01"), "1999-01-01")

    def test_leap_day(self) -> None:
        self.assertEqual(v.validate_due_date("2028-02-29"), "2028-02-29")
        with self.assertRaises(ValidationError):
            v.validate_due_date("2026-02-29")

    def test_invalid_formats(self) -> None:
        for raw in (
            "31-12-2026",
            "2026/12/31",
            "20261231",
            "2026-1-5",
            "tomorrow",
            "2026-12-31T10:00",
            FULL_WIDTH_DATE,
        ):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_due_date(raw)

    def test_impossible_calendar_dates(self) -> None:
        for raw in ("2026-02-30", "2026-13-01", "2026-00-10", "2026-04-31"):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_due_date(raw)

    def test_timestamp_round_trip(self) -> None:
        moment = datetime(2026, 12, 2, 9, 5, 7)
        text = v.format_timestamp(moment)
        self.assertEqual(text, "2026-12-02T09:05:07")
        self.assertEqual(v.parse_timestamp(text), moment)

    def test_invalid_timestamps(self) -> None:
        for raw in (
            "2026-12-02",
            "2026-12-02 10:00:00",
            "2026-12-02T25:00:00",
            "2026-12-02T10:00:00+00:00",
            None,
        ):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.parse_timestamp(raw)


class SelectionValidationTests(unittest.TestCase):
    def test_menu_choice(self) -> None:
        self.assertEqual(v.validate_menu_choice(" 3 ", ["1", "2", "3"]), "3")
        for raw in ("", "4", "abc", "1.0", "-1"):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_menu_choice(raw, ["1", "2", "3"])

    def test_task_number_maps_to_zero_based_index(self) -> None:
        self.assertEqual(v.validate_task_number("1", 3), 0)
        self.assertEqual(v.validate_task_number(" 3 ", 3), 2)

    def test_invalid_task_numbers(self) -> None:
        for raw in ("0", "4", "-1", "", "one", "1.5", "²"):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_task_number(raw, 3)

    def test_task_number_with_no_tasks(self) -> None:
        with self.assertRaises(ValidationError):
            v.validate_task_number("1", 0)

    def test_confirmation(self) -> None:
        for raw in ("y", "Y", "yes", " YES "):
            self.assertTrue(v.validate_confirmation(raw))
        for raw in ("n", "No"):
            self.assertFalse(v.validate_confirmation(raw))
        for raw in ("", "maybe", "yep", "1"):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_confirmation(raw)

    def test_task_id(self) -> None:
        good = "c8f3a213-9cb1-4f76-810a-037ae24226c0"
        self.assertEqual(v.validate_task_id(good), good)
        self.assertEqual(v.validate_task_id(good.upper()), good)
        for raw in ("", "   ", "not-a-uuid", "{" + good + "}", "urn:uuid:" + good):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                v.validate_task_id(raw)

    def test_search_keyword(self) -> None:
        self.assertEqual(v.validate_search_keyword("  milk "), "milk")
        with self.assertRaises(ValidationError):
            v.validate_search_keyword("   ")
        with self.assertRaises(ValidationError):
            v.validate_search_keyword("k" * (v.MAX_KEYWORD_LENGTH + 1))
        escape = chr(27)
        with self.assertRaises(ValidationError):
            v.validate_search_keyword(f"{escape}[2Jclear screen")

    def test_excessively_long_input(self) -> None:
        v.validate_input_length("a" * v.MAX_INPUT_LENGTH)
        with self.assertRaises(ValidationError):
            v.validate_input_length("a" * (v.MAX_INPUT_LENGTH + 1))


if __name__ == "__main__":
    unittest.main()
