# Architecture

Task Manager is a layered command-line application. Each layer has one job,
and dependencies only point downwards: an upper layer may use any lower
module (for example `cli.py` calls `validators.py` directly and catches the
storage error types), but a lower module never imports an upper one. The
diagram shows the main call path.

```text
              +-------------------------------+
  user  <-->  |  cli.py  (TaskManagerCLI)     |   menus, prompts, tables, messages
              +---------------+---------------+
                              | calls methods, catches errors
              +---------------v---------------+
              |  manager.py  (TaskManager)    |   business rules, queries, statistics
              +-------+---------------+-------+
                      | builds        | load() / save(tasks)
              +-------v------+  +-----v---------------------+
              |  models.py   |  |  storage.py (JSONStorage) |   atomic JSON persistence
              |  (Task)      |  +---------------------------+
              +-------+------+
                      | validates with
              +-------v-------------------------------------+
              |  validators.py   pure functions, no I/O     |
              +---------------------------------------------+

  main.py: parses --data-file / --version, wires the layers together,
           handles startup errors and corrupted storage.
```

## Layers

| Module | Responsibility | Knows about the terminal? |
| --- | --- | --- |
| `validators.py` | Normalise and validate raw values (titles, dates, priorities, menu choices, task numbers, confirmations, IDs). Raises `ValidationError`. Holds the field-length limits and constants. | No |
| `models.py` | The frozen `Task` dataclass: creation, field and cross-field validation, JSON (de)serialisation, overdue check. | No |
| `storage.py` | `JSONStorage`: load/validate the JSON document, atomic save, backup of corrupted files. Raises `StorageError` subclasses. | No |
| `manager.py` | `TaskManager`: add, update, delete, complete, reopen, search, filter, sort, statistics. Depends on a storage *protocol*, not on JSON. | No |
| `cli.py` | `TaskManagerCLI`: menus and prompts. The only place that reads input and prints output (through injectable functions). | Yes |
| `main.py` | Entry point and composition root. | Yes (startup messages) |

Because only `cli.py` and `main.py` touch the terminal, the business logic can
be tested directly and could be reused behind another interface (for example
a web API) without changes.

## Data flow of a modification

Example: completing a task.

1. `cli.py` lists the pending tasks as a numbered *snapshot* and reads a
   number. `validators.validate_task_number` turns it into an index into that
   snapshot, giving the task's UUID.
2. `TaskManager.complete_task(task_id)` finds the task by UUID, rejects it if
   it is already completed (`TaskStateError`), and builds a modified copy with
   `dataclasses.replace` (tasks are immutable).
3. The manager builds a *new* list containing the copy and calls
   `storage.save(new_list)`.
4. `JSONStorage.save` writes the JSON to a temporary file in the same folder,
   flushes and `fsync`s it, then `os.replace`s it over `tasks.json`.
5. Only if the save succeeded does the manager replace its in-memory list.
   If it failed, the `StorageError` propagates, the in-memory state is
   unchanged, and the CLI prints an error instead of a success message.

This "save first, then commit in memory" rule gives every modification an
all-or-nothing behaviour without needing explicit rollback code.

## Key design decisions

### Immutable tasks
`Task` is a `@dataclass(frozen=True)`. Validation runs in `__post_init__`, so
an invalid `Task` cannot exist, and no code can change a task without going
through the manager (which saves it).

### UUIDs, not list positions
Every task has a UUID. Task numbers shown on screen are only positions in the
list currently displayed; the CLI maps them back to UUIDs from that same
snapshot. Sorting and filtering produce new lists and never change the stored
order, so they cannot cause the wrong task to be edited.

### Timestamp convention
`created_at`, `updated_at` and `completed_at` are **local time without a
timezone**, formatted `YYYY-MM-DDTHH:MM:SS` (ISO 8601, second precision).
Due dates are `YYYY-MM-DD`. "Today" for overdue checks is the local date.
Because local time can move backwards (daylight saving, clock changes), the
model does not require `updated_at >= created_at`.

The manager receives a `clock` function (default `datetime.now`), so tests use
a fixed clock and are deterministic.

### Overdue rule
A task is overdue when it is **pending** and its due date is **strictly
before** today. Tasks due today are not overdue; completed tasks are never
overdue; tasks without a due date are never overdue. Therefore overdue tasks
are always a subset of pending tasks.

### Sorting rules
`TaskManager.sort_tasks` returns a new list:

| Key | Ascending | Descending |
| --- | --- | --- |
| `created` | oldest first | newest first |
| `title` | A-Z, case-insensitive | Z-A |
| `due_date` | earliest first | latest first |
| `priority` | low, medium, high | high, medium, low |

Tasks **without a due date always appear last** when sorting by due date, in
both directions. Ties are broken by the order in which tasks were added
(their position in the stored list), so results are deterministic even for
tasks created within the same second. Tied tasks keep that order, except for
"creation date, newest first", where a later-added task counts as newer.

### Storage format and safety
```json
{
    "version": 1,
    "tasks": [ { "...": "one object per task" } ]
}
```

* The default file is `data/tasks.json` relative to the **project folder**
  (computed from `storage.py`'s location), not the current working directory.
  `--data-file` selects another file.
* A missing file (and its folders) is created with an empty task list.
* Loading is strict: malformed JSON, invalid UTF-8, wrong top-level shape,
  unknown or missing fields, invalid values, inconsistent status /
  `completed_at`, and duplicate IDs all raise `StorageCorruptedError`.
  Unknown fields are rejected rather than ignored because ignoring them would
  silently drop them on the next save.
* A corrupted file is **never** overwritten automatically. At startup the user
  is told what is wrong and can either exit (default) or type `yes` to rename
  the file to `tasks.json.corrupted-YYYYMMDD-HHMMSS.bak` and start fresh.
  Nothing is ever deleted.
* Unreadable files (permissions) raise `StorageReadError`; failed writes raise
  `StorageWriteError` and leave the previous file intact.

### Concurrency
The application is designed for **one user running one process at a time**.
There is no file locking; running two copies against the same file can lose
changes (last writer wins). Atomic replacement still guarantees the file is
never left half-written.

### Input limits
| Field | Limit |
| --- | --- |
| Title | 1-100 characters, required |
| Description | 0-500 characters |
| Category | 1-30 characters, blank becomes `General` |
| Search keyword | 1-100 characters |
| Any line of input | at most 1000 characters |

Control characters (such as newlines or escape codes) are rejected in text
fields so they cannot break the table layout. A question inside an action
allows up to three attempts; after the third invalid answer the action is
cancelled and the main menu is shown again. Menu choices (main, Filter and
Sort menus) are re-asked until a valid option is entered. A byte-order mark
at the start of an input line (added by Windows PowerShell 5.1 when piping)
is ignored.

## Error handling summary

| Error | Raised by | Handled by | User sees |
| --- | --- | --- | --- |
| `ValidationError` | validators, model, manager | CLI prompt loop / action wrapper | `[ERROR] <reason>` and the question again |
| `TaskNotFoundError`, `TaskStateError` | manager | CLI action wrapper | `[ERROR] <reason>` |
| `StorageWriteError` | storage | CLI action wrapper | `[ERROR] Could not save your changes...` (state unchanged) |
| `StorageCorruptedError` | storage at startup | `main.py` + `resolve_corrupted_storage` | explanation and an explicit `yes` prompt |
| `StorageReadError` | storage at startup | `main.py` | `[ERROR] ...`, exit code 1 |
| `KeyboardInterrupt` / `EOFError` | any prompt | `TaskManagerCLI.run` / `main.py` | a goodbye message, no traceback |

## Testing architecture

* `tests/support.py` provides `FakeClock`, `InMemoryStorage` (which can
  simulate save failures), `ScriptedInput` (raises `EOFError` when answers run
  out) and `CapturedOutput`.
* Storage tests use `tempfile.TemporaryDirectory` and `unittest.mock` to
  simulate permission errors, failed `os.replace` and failed `fsync`.
* CLI integration tests run `main.py` as a real subprocess with
  `--data-file` inside a temporary directory, so real task data is never
  touched.
