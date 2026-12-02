"""JSON persistence for tasks.

File format (UTF-8, indented)::

    {
        "version": 1,
        "tasks": [ {...task...}, ... ]
    }

Safety rules implemented here:

* Saving is atomic: data is written to a temporary file in the same
  directory, flushed to disk, and then moved over the real file with
  :func:`os.replace`. A crash mid-write leaves the previous file intact.
* A file that cannot be parsed or validated raises
  :class:`StorageCorruptedError`. It is never overwritten silently; the only
  way to replace it is :meth:`JSONStorage.backup_corrupted_file`, which the
  CLI calls only after the user explicitly agrees.
* Every failure is reported as a :class:`StorageError` subclass so callers
  never mistake a failed save for a successful one.

The storage is designed for a single user running a single process at a time.
It does not lock the file, so two copies of the program writing to the same
file concurrently may lose each other's changes.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from task_manager.models import Task
from task_manager.validators import ValidationError

FORMAT_VERSION = 1

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_FILE = PROJECT_ROOT / "data" / "tasks.json"


class StorageError(Exception):
    """Base class for all storage failures."""


class StorageCorruptedError(StorageError):
    """The data file exists but its contents are invalid."""


class StorageWriteError(StorageError):
    """The data file could not be written."""


class StorageReadError(StorageError):
    """The data file exists but could not be read (e.g. permissions)."""


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Build a JSON object, refusing repeated keys.

    Python's json module normally keeps only the last of two identical keys,
    which would silently discard data on the next save.
    """
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r} in a JSON object")
        result[key] = value
    return result


class JSONStorage:
    """Load and save tasks as JSON at ``path``.

    Args:
        path: Location of the JSON file. Defaults to ``data/tasks.json``
            inside the project, independent of the current working directory.

    """

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_DATA_FILE

    def load(self) -> list[Task]:
        """Return all stored tasks.

        A missing file is initialised with an empty task list. Any problem
        with an existing file raises a StorageError subclass and leaves the
        file untouched.
        """
        try:
            exists = self.path.exists()
            is_file = self.path.is_file()
        except OSError as error:  # e.g. no permission to look inside the folder
            raise StorageReadError(f"Could not access {self.path}: {error}") from error
        if not exists:
            self.save([])
            return []
        if not is_file:
            raise StorageReadError(f"{self.path} exists but is not a regular file.")

        try:
            # "utf-8-sig" also accepts files saved with a byte-order mark by
            # some Windows editors.
            text = self.path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as error:
            raise StorageCorruptedError(
                f"{self.path} is not valid UTF-8 text: {error}"
            ) from error
        except OSError as error:
            raise StorageReadError(f"Could not read {self.path}: {error}") from error

        try:
            data = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
        except json.JSONDecodeError as error:
            raise StorageCorruptedError(
                f"{self.path} contains malformed JSON "
                f"(line {error.lineno}, column {error.colno}): {error.msg}"
            ) from error
        except (ValueError, RecursionError) as error:
            # Duplicate keys, absurdly long numbers, or extremely deep nesting.
            raise StorageCorruptedError(
                f"{self.path} contains invalid JSON: {error}"
            ) from error

        return self._parse_document(data)

    def _parse_document(self, data: object) -> list[Task]:
        """Validate the overall JSON structure and build Task objects."""
        if not isinstance(data, dict):
            raise StorageCorruptedError(
                f"{self.path}: top level must be a JSON object."
            )
        if set(data) != {"version", "tasks"}:
            raise StorageCorruptedError(
                f"{self.path}: expected exactly the keys 'version' and 'tasks'."
            )
        version = data["version"]
        if type(version) is not int or version != FORMAT_VERSION:
            raise StorageCorruptedError(
                f"{self.path}: unsupported format version {version!r}."
            )
        raw_tasks = data["tasks"]
        if not isinstance(raw_tasks, list):
            raise StorageCorruptedError(f"{self.path}: 'tasks' must be a JSON array.")

        tasks: list[Task] = []
        seen_ids: set[str] = set()
        for position, raw_task in enumerate(raw_tasks, start=1):
            try:
                task = Task.from_dict(raw_task)
            except (ValidationError, TypeError) as error:
                raise StorageCorruptedError(
                    f"{self.path}: task #{position} is invalid: {error}"
                ) from error
            if task.id in seen_ids:
                raise StorageCorruptedError(
                    f"{self.path}: duplicate task id {task.id}."
                )
            seen_ids.add(task.id)
            tasks.append(task)
        return tasks

    def save(self, tasks: Iterable[Task]) -> None:
        """Atomically write ``tasks`` to disk.

        Raises StorageWriteError if anything goes wrong; in that case the
        previous file (if any) is left unchanged.
        """
        document = {
            "version": FORMAT_VERSION,
            "tasks": [task.to_dict() for task in tasks],
        }
        content = json.dumps(document, indent=4, ensure_ascii=False) + "\n"

        temp_path: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # The temporary file must live in the same directory so that
            # os.replace() is an atomic rename on the same filesystem.
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            temp_path = None
        except OSError as error:
            raise StorageWriteError(
                f"Could not save tasks to {self.path}: {error}"
            ) from error
        finally:
            if temp_path is not None:
                # Best effort: a failed cleanup must not hide the real error.
                with contextlib.suppress(OSError):
                    temp_path.unlink(missing_ok=True)

    def backup_corrupted_file(self, now: datetime | None = None) -> Path:
        """Rename an unreadable data file to a timestamped ``.bak`` file.

        The original bytes are preserved, never deleted. Returns the backup
        path. This must only be called after the user has agreed to it.
        """
        stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.corrupted-{stamp}.bak")
        counter = 1
        try:
            # Never overwrite an earlier backup: pick an unused name.
            while backup.exists():
                backup = self.path.with_name(
                    f"{self.path.name}.corrupted-{stamp}-{counter}.bak"
                )
                counter += 1
            os.rename(self.path, backup)
        except OSError as error:
            raise StorageWriteError(
                f"Could not back up {self.path} to {backup}: {error}"
            ) from error
        return backup
