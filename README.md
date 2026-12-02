# Python Task Manager

A command-line to-do application written in pure Python. You can add, update,
complete, search, filter, and sort tasks, and they are saved safely to a JSON
file. It has no runtime dependencies beyond the Python standard library.

The project is built like production software, not a quick script. It has a
layered architecture, strict input validation, atomic file writes, protection
against corrupted data, and an automated `unittest` suite with CLI tests that
run the real program.

## Key features

- **Full task lifecycle:** add, view, update, delete (with confirmation),
  complete, and reopen tasks.
- **Search:** case-insensitive keyword search across titles, descriptions,
  and categories.
- **Filters:** pending, completed, low/medium/high priority, by category, and
  overdue.
- **Sorting:** by creation date, title, due date, or priority, in either
  direction. Tasks without a due date are always listed last.
- **Statistics:** total, pending, completed, overdue, and high-priority
  pending tasks, plus the completion percentage.
- **Safe persistence:**
  - Every change is saved immediately with an atomic write (a temporary file
    is written, then swapped in).
  - A failed save never shows a success message and never changes the data
    shown in the app.
  - A corrupted data file is never overwritten. The app explains the problem
    and only makes a backup if you type `yes`.
- **Robust input handling:** invalid menu choices, empty titles, impossible
  dates such as `2026-02-30`, and over-long input are all rejected with clear
  messages. Ctrl+C and end-of-input exit cleanly with no traceback.
- **Windows-friendly:** the output is plain ASCII, which renders correctly in
  PowerShell. Wide characters (for example Chinese or Japanese titles) keep
  the table aligned.

## Technology stack

| Area | Choice |
| --- | --- |
| Language | Python 3.11+ (developed and tested locally on 3.14.5) |
| Runtime dependencies | None (standard library only) |
| Storage | JSON file (`json`, `pathlib`, `tempfile`, `os.replace`) |
| Data model | `dataclasses` (frozen), `uuid` |
| Tests | `unittest`, `unittest.mock`, `subprocess` |
| Lint / format | Ruff (development only) |
| CI | GitHub Actions: Ubuntu and Windows, Python 3.11 to 3.14 |

## Requirements

- Python **3.11 or newer**. Check with `python --version`.
- Windows, macOS, or Linux. The PowerShell instructions are below.

## Installation (Windows PowerShell)

```powershell
# 1. Get the code
git clone https://github.com/<your-username>/python-task-manager.git
cd python-task-manager

# 2. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks `Activate.ps1` because of its execution policy, you can
skip activation. Call the virtual environment's Python directly instead, as
in `.\.venv\Scripts\python.exe main.py`. Nothing needs to be installed to run
the app.

Optional development tool (linting and formatting):

```powershell
.\.venv\Scripts\python.exe -m pip install ruff==0.17.6
```

Ruff is pinned to the version the project was verified with, so lint results
do not change unexpectedly.

On macOS or Linux, use `source .venv/bin/activate` and `python3`.

## Running the application

```powershell
python main.py                                   # uses data/tasks.json
python main.py --data-file "$env:TEMP\demo.json" # use a different file
python main.py --version
python main.py --help
```

The default data file is `data/tasks.json` inside the project folder, no
matter which folder you run the command from. The file and the `data/` folder
are created automatically on first run.

## Example session

This is real output from `main.py`, run against a demo data file:

```text
============================================================
                 PYTHON TASK MANAGER v1.0.0
============================================================

 Total Tasks : 3
 Pending     : 2
 Completed   : 1
 Overdue     : 0

------------------------------------------------------------

 [1]  Add Task
 [2]  View All Tasks
 [3]  Update Task
 [4]  Delete Task
 [5]  Complete Task
 [6]  Reopen Task
 [7]  Search Tasks
 [8]  Filter Tasks
 [9]  Sort Tasks
 [10] View Statistics
 [0]  Exit

------------------------------------------------------------
 Enter your choice: 9
 ...
 Tasks sorted by Priority (high to low):

   #  Title                     Category      Priority  Status     Due Date
 ------------------------------------------------------------------------------
   1  Complete Python project   Study         high      pending    2026-12-05
   2  Prepare internship CV     Career        high      pending    -
   3  Renew library books       Personal      medium    completed  2026-11-28

 3 task(s) shown.
```

Overdue tasks are marked with `!` in the Due Date column. See
[docs/USER_GUIDE.md](docs/USER_GUIDE.md) for a walkthrough of every menu
option.

## Project structure

```text
python-task-manager/
├── main.py                  # entry point: arguments, wiring, startup errors
├── task_manager/
│   ├── __init__.py          # version and app name
│   ├── models.py            # Task dataclass, validation, (de)serialisation
│   ├── validators.py        # reusable input validation and limits
│   ├── storage.py           # JSON persistence, atomic save, corruption safety
│   ├── manager.py           # business logic (no terminal I/O)
│   └── cli.py               # interactive menus, prompts, tables
├── data/                    # tasks.json is created here at runtime (git-ignored)
├── tests/                   # unittest suite (+ support.py test doubles)
├── docs/
│   ├── ARCHITECTURE.md
│   ├── USER_GUIDE.md
│   └── TEST_REPORT.md
├── .github/workflows/tests.yml
├── .vscode/                 # test discovery and debug configurations
├── pyproject.toml           # project metadata and Ruff configuration
├── CHANGELOG.md
├── CLAUDE.md                # notes for AI-assisted maintenance
└── LICENSE                  # MIT
```

## Architecture

```text
main.py ──> cli.py ──> manager.py ──> storage.py
                │           │              │
                │           └──> models.py <┘
                │                   │
                └────────────> validators.py
```

The arrows show the main dependencies. Dependencies only point downwards:
upper layers may use any lower module (for example `cli.py` also uses
`validators.py` and the storage error types), but nothing lower in the
diagram imports anything above it.

- `cli.py` reads all user input and prints all output. The `main.py` entry
  point also prints startup messages. The other modules never touch the
  terminal.
- `manager.py` holds the business rules. It depends on a storage interface,
  not on JSON. A modification is saved first and applied in memory only after
  the save succeeds, so a failed save leaves everything unchanged.
- `storage.py` handles the file: strict loading, atomic writes, and
  protection of corrupted files.
- `validators.py` holds pure validation functions used by every layer.

There is more detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Task data model

```json
{
    "id": "c8f3a213-9cb1-4f76-810a-037ae24226c0",
    "title": "Complete Python project",
    "description": "Develop and test the task manager",
    "category": "Study",
    "priority": "high",
    "status": "pending",
    "created_at": "2026-12-02T10:00:00",
    "updated_at": "2026-12-02T10:00:00",
    "due_date": "2026-12-05",
    "completed_at": null
}
```

| Field | Rules |
| --- | --- |
| `id` | UUID4, generated automatically |
| `title` | required, 1-100 characters |
| `description` | optional, up to 500 characters |
| `category` | 1-30 characters; blank becomes `General` |
| `priority` | `low`, `medium` (default), or `high` |
| `status` | `pending` or `completed` |
| `created_at`, `updated_at`, `completed_at` | local time, `YYYY-MM-DDTHH:MM:SS` |
| `due_date` | optional `YYYY-MM-DD`; past dates are allowed |

The file stores tasks as `{"version": 1, "tasks": [...]}`.

## Running the tests

```powershell
python -m unittest discover -s tests -v
# or, without activating the virtual environment:
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The tests only use temporary folders and never touch `data/tasks.json`. The
CLI integration tests start `main.py` as a real subprocess with an isolated
`--data-file`. Time-dependent logic uses an injected fake clock, so results
are deterministic.

Lint and format checks (optional):

```powershell
python -m ruff check .
python -m ruff format --check .
```

The latest verified results are in [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

In VS Code, open the project folder itself (not a parent workspace). The
Testing panel then discovers the `unittest` suite, and the Run and Debug
panel offers configurations for `main.py`.

## Design decisions

- **Immutable tasks:** `Task` is a frozen dataclass that validates itself, so
  an invalid task cannot exist in memory. Updates create a modified copy.
- **UUIDs, not positions:** the numbers on screen only refer to the list
  currently displayed. The CLI maps each number back to the UUID from that
  same list, so sorting or filtering can never cause the wrong task to be
  edited or deleted.
- **Save-then-commit:** the manager saves the new task list before replacing
  its in-memory state. A failed save leaves nothing to roll back.
- **Strict loading:** loading is strict about:
  - unknown fields, duplicate JSON keys, and duplicate IDs;
  - inconsistent status and `completed_at` values.

  Any of these makes the app treat the file as corrupted. Saving a partly
  understood file could silently lose data.
- **Explicit recovery:** a corrupted file is only renamed to
  `tasks.json.corrupted-<timestamp>.bak` after you type `yes`. Nothing is
  ever deleted.
- **Injectable dependencies:** the clock, storage, input, and output are all
  injectable, so most tests need no mocking at all. Only the low-level
  file-failure tests patch `os` and `pathlib` calls to simulate errors such as
  a failed write.
- **Overdue means strictly before today:** a task due today is not overdue,
  and completed tasks are never overdue.

## Known limitations

- **Single user, single process.** There is no file locking. Two copies of
  the app writing to the same file can overwrite each other's changes, with
  the last save winning. The file itself is never left half-written.
- **Local time only.** Timestamps carry no time-zone offset. Moving the data
  file between time zones keeps the original local times.
- **Display width.** Character widths are estimated with `unicodedata`. Some
  emoji may be drawn wider or narrower by your terminal, which can shift a
  row slightly.
- **Command-line only.** There is no GUI, web interface, recurring tasks, or
  reminders.
- **Whole-file storage.** Every change rewrites the whole JSON file. This is
  fine for personal use (thousands of tasks), but not designed for very large
  datasets.

## Future improvements

- Subtasks, tags, and recurring tasks.
- Export to and import from CSV.
- A SQLite storage backend behind the same storage interface.
- Non-interactive command mode, for example `main.py add "Buy milk" --priority high`.
- A coverage report in CI.
- File locking for safe concurrent use.

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 AshAbiro.
