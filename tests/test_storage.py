"""Tests for JSON persistence (always in temporary directories)."""

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from typing import ClassVar
from unittest import mock

from task_manager import storage as storage_module
from task_manager.models import Task
from task_manager.storage import (
    DEFAULT_DATA_FILE,
    JSONStorage,
    StorageCorruptedError,
    StorageReadError,
    StorageWriteError,
)
from tests.support import FIXED_NOW

# Valid JSON nested so deeply that the parser gives up with RecursionError.
DEEP_ARRAY = "[" * 100_000 + "]" * 100_000


def sample_tasks() -> list[Task]:
    """Two valid tasks, one with non-ASCII text."""
    return [
        Task.create("Buy milk", "2 litres", "Home", "low", "2026-12-05", now=FIXED_NOW),
        Task.create(
            "Réviser l'examen", category="Study", priority="high", now=FIXED_NOW
        ),
    ]


class StorageTestCase(unittest.TestCase):
    """Gives every test its own temporary directory and data file path."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "nested" / "tasks.json"
        self.storage = JSONStorage(self.path)

    def write_raw(self, text: str) -> None:
        """Write raw text to the data file, creating parent folders."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def leftover_temp_files(self) -> list[Path]:
        """Temporary files the atomic writer may have left behind."""
        return list(self.path.parent.glob("*.tmp"))


class DefaultPathTests(unittest.TestCase):
    def test_default_path_is_inside_project_not_cwd(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        self.assertEqual(DEFAULT_DATA_FILE, project_root / "data" / "tasks.json")
        self.assertEqual(JSONStorage().path, DEFAULT_DATA_FILE)
        self.assertTrue(DEFAULT_DATA_FILE.is_absolute())


class LoadAndSaveTests(StorageTestCase):
    def test_missing_file_is_initialised_empty(self) -> None:
        self.assertFalse(self.path.exists())
        self.assertEqual(self.storage.load(), [])
        self.assertTrue(self.path.exists(), "missing directories and file are created")
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8")),
            {"version": 1, "tasks": []},
        )

    def test_save_then_load_round_trip(self) -> None:
        tasks = sample_tasks()
        self.storage.save(tasks)
        self.assertEqual(JSONStorage(self.path).load(), tasks)

    def test_file_is_readable_utf8_json(self) -> None:
        self.storage.save(sample_tasks())
        raw = self.path.read_bytes().decode("utf-8")
        self.assertIn("Réviser", raw, "non-ASCII text is stored as-is, not escaped")
        self.assertIn('\n    "tasks": [', raw, "indented for readability")

    def test_save_replaces_previous_contents(self) -> None:
        self.storage.save(sample_tasks())
        self.storage.save([])
        self.assertEqual(self.storage.load(), [])

    def test_empty_task_list_round_trip(self) -> None:
        self.storage.save([])
        self.assertEqual(self.storage.load(), [])


class CorruptedDataTests(StorageTestCase):
    INVALID_DOCUMENTS: ClassVar[dict[str, str]] = {
        "malformed json": "{ not json",
        "empty file": "",
        "truncated": '{"version": 1, "tasks": [',
        "top-level list": "[]",
        "missing tasks key": '{"version": 1}',
        "extra key": '{"version": 1, "tasks": [], "extra": 1}',
        "wrong version": '{"version": 2, "tasks": []}',
        "bool version": '{"version": true, "tasks": []}',
        "tasks not a list": '{"version": 1, "tasks": {}}',
        "task not an object": '{"version": 1, "tasks": ["x"]}',
        "duplicate top-level key": '{"version": 1, "tasks": [], "tasks": []}',
        "deeply nested": '{"version": 1, "tasks": ' + DEEP_ARRAY + "}",
        "huge integer": '{"version": ' + "1" * 5000 + ', "tasks": []}',
    }

    def test_duplicate_key_inside_a_task_is_rejected(self) -> None:
        task = sample_tasks()[0].to_dict()
        body = json.dumps(task)[:-1] + ', "status": "completed"}'
        self.write_raw('{"version": 1, "tasks": [' + body + "]}")
        with self.assertRaisesRegex(StorageCorruptedError, "duplicate key"):
            self.storage.load()

    def test_file_with_utf8_byte_order_mark_loads(self) -> None:
        tasks = sample_tasks()
        self.storage.save(tasks)
        self.path.write_bytes(b"\xef\xbb\xbf" + self.path.read_bytes())
        self.assertEqual(self.storage.load(), tasks)

    def test_invalid_documents_raise_and_are_preserved(self) -> None:
        for name, text in self.INVALID_DOCUMENTS.items():
            with self.subTest(name):
                self.write_raw(text)
                with self.assertRaises(StorageCorruptedError):
                    self.storage.load()
                self.assertEqual(
                    self.path.read_text(encoding="utf-8"),
                    text,
                    "corrupted data must never be overwritten",
                )

    def test_invalid_task_fields_raise(self) -> None:
        good = sample_tasks()[0].to_dict()
        for field, value in (
            ("priority", "urgent"),
            ("due_date", "2026-02-30"),
            ("status", "done"),
            ("title", ""),
        ):
            with self.subTest(field=field):
                bad = dict(good, **{field: value})
                self.write_raw(json.dumps({"version": 1, "tasks": [bad]}))
                with self.assertRaises(StorageCorruptedError):
                    self.storage.load()

    def test_duplicate_ids_raise(self) -> None:
        task = sample_tasks()[0].to_dict()
        self.write_raw(json.dumps({"version": 1, "tasks": [task, task]}))
        with self.assertRaisesRegex(StorageCorruptedError, "duplicate"):
            self.storage.load()

    def test_invalid_utf8_raises_corrupted(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b'{"version": 1, "tasks": [] \xff}')
        with self.assertRaises(StorageCorruptedError):
            self.storage.load()

    def test_backup_preserves_original_bytes(self) -> None:
        self.write_raw("{ corrupted")
        backup = self.storage.backup_corrupted_file(now=datetime(2026, 12, 2, 9, 0, 0))
        self.assertFalse(self.path.exists())
        self.assertEqual(backup.read_text(encoding="utf-8"), "{ corrupted")
        self.assertEqual(backup.name, "tasks.json.corrupted-20261202-090000.bak")
        self.assertEqual(backup.parent, self.path.parent)

    def test_backup_reports_errors_while_choosing_a_name(self) -> None:
        self.write_raw("{ corrupted")
        real_exists = Path.exists

        def exists(path: Path) -> bool:
            if path.name.endswith(".bak"):
                raise PermissionError("denied")
            return real_exists(path)

        with (
            mock.patch.object(Path, "exists", exists),
            self.assertRaises(StorageWriteError),
        ):
            self.storage.backup_corrupted_file()
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{ corrupted")

    def test_backup_never_overwrites_an_existing_backup(self) -> None:
        moment = datetime(2026, 12, 2, 9, 0, 0)
        self.write_raw("first")
        first = self.storage.backup_corrupted_file(now=moment)
        self.write_raw("second")
        second = self.storage.backup_corrupted_file(now=moment)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_text(encoding="utf-8"), "first")
        self.assertEqual(second.read_text(encoding="utf-8"), "second")


class FailureHandlingTests(StorageTestCase):
    def test_read_permission_error_is_reported(self) -> None:
        self.storage.save([])
        with (
            mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")),
            self.assertRaises(StorageReadError),
        ):
            self.storage.load()

    def test_path_that_is_a_directory_is_reported(self) -> None:
        self.path.mkdir(parents=True)
        with self.assertRaises(StorageReadError):
            self.storage.load()

    def test_failed_replace_keeps_old_file_and_cleans_temp(self) -> None:
        original = sample_tasks()
        self.storage.save(original)
        before = self.path.read_bytes()
        with (
            mock.patch.object(
                storage_module.os, "replace", side_effect=PermissionError("locked")
            ),
            self.assertRaises(StorageWriteError),
        ):
            self.storage.save([])
        self.assertEqual(self.path.read_bytes(), before, "old data must survive")
        self.assertEqual(self.leftover_temp_files(), [])
        self.assertEqual(self.storage.load(), original)

    def test_interrupted_write_keeps_old_file_and_cleans_temp(self) -> None:
        self.storage.save(sample_tasks())
        before = self.path.read_bytes()
        with (
            mock.patch.object(
                storage_module.os, "fsync", side_effect=OSError("disk full")
            ),
            self.assertRaises(StorageWriteError),
        ):
            self.storage.save([])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.leftover_temp_files(), [])

    def test_permission_error_while_checking_path_is_reported(self) -> None:
        denied = PermissionError("denied")
        with (
            mock.patch.object(Path, "exists", side_effect=denied),
            self.assertRaises(StorageReadError),
        ):
            self.storage.load()

    def test_failed_cleanup_does_not_hide_the_write_error(self) -> None:
        self.storage.save([])
        with (
            mock.patch.object(storage_module.os, "replace", side_effect=OSError("x")),
            mock.patch.object(Path, "unlink", side_effect=PermissionError("held")),
            self.assertRaises(StorageWriteError),
        ):
            self.storage.save(sample_tasks())
        # The stray temp file could not be deleted (unlink was blocked) but the
        # real file is untouched; remove the leftover so cleanup is tidy.
        self.assertEqual(self.storage.load(), [])
        for leftover in self.leftover_temp_files():
            leftover.unlink()

    def test_unwritable_directory_is_reported(self) -> None:
        blocker = self.dir / "blocker"
        blocker.write_text("i am a file", encoding="utf-8")
        storage = JSONStorage(blocker / "tasks.json")
        with self.assertRaises(StorageWriteError):
            storage.save([])

    def test_missing_file_that_cannot_be_created_is_reported(self) -> None:
        blocker = self.dir / "blocker"
        blocker.write_text("i am a file", encoding="utf-8")
        with self.assertRaises(StorageWriteError):
            JSONStorage(blocker / "tasks.json").load()


class AtomicWriteTests(StorageTestCase):
    def test_temp_file_is_created_in_same_directory_and_replaced(self) -> None:
        calls: list[tuple[str, str]] = []
        real_replace = os.replace

        def spy(src: str, dst: str) -> None:
            calls.append((str(src), str(dst)))
            real_replace(src, dst)

        with mock.patch.object(storage_module.os, "replace", side_effect=spy):
            self.storage.save(sample_tasks())

        self.assertEqual(len(calls), 1)
        src, dst = map(Path, calls[0])
        self.assertEqual(src.parent, self.path.parent)
        self.assertTrue(src.name.endswith(".tmp"))
        self.assertEqual(dst, self.path)
        self.assertFalse(src.exists())
        self.assertEqual(self.leftover_temp_files(), [])

    def test_unserialisable_data_never_touches_the_file(self) -> None:
        self.storage.save(sample_tasks())
        before = self.path.read_bytes()

        class Broken:
            def to_dict(self) -> dict[str, object]:
                return {"bad": object()}

        with self.assertRaises(TypeError):
            self.storage.save([Broken()])  # type: ignore[list-item]
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.leftover_temp_files(), [])


if __name__ == "__main__":
    unittest.main()
