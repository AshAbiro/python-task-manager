# CLAUDE.md: Python Task Manager

Guidance for AI coding assistants (and humans) working in this repository.

## Project

A command-line to-do application (v1.0.0) written with the **Python standard
library only** (Python 3.11+). Tasks are stored as JSON. Tests use `unittest`.

## Boundaries

* Keep all changes inside this repository.
* Never read, edit, or commit `data/tasks.json`: it holds the user's
  personal tasks. Use `--data-file` with a temporary path when running the
  app for testing. The only other file expected in `data/` is the
  git-ignored `data/debug-tasks.json` used by the VS Code "scratch data file"
  debug configuration.
* Do not change global Git or VS Code settings. Do not push to GitHub or
  create repositories without explicit approval.

## Architecture (see docs/ARCHITECTURE.md)

```text
main.py                 entry point: args, wiring, startup errors
task_manager/
  validators.py         pure validation functions + limits/constants
  models.py             frozen Task dataclass, (de)serialisation
  storage.py            JSONStorage: strict load, atomic save, corrupted-file backup
  manager.py            TaskManager: business logic, no terminal I/O
  cli.py                TaskManagerCLI: the only module that prompts/prints
tests/                  unittest suite; tests/support.py has fakes
```

Rules that must stay true:

1. `manager.py`, `storage.py`, `models.py`, `validators.py` never call
   `input()` or `print()`.
2. Every modification goes through `TaskManager._commit`: save the new list
   first, update memory only if saving succeeded.
3. Corrupted data is never overwritten or deleted without the user typing
   `yes`; backups are renames to `*.bak`.
4. CLI task selection maps a displayed number to a UUID from the same
   displayed snapshot.
5. Timestamps are local `YYYY-MM-DDTHH:MM:SS`; due dates `YYYY-MM-DD`.
   Use `validators.format_timestamp` / `parse_timestamp` / `parse_date`.
6. No runtime dependencies. Ruff is a dev tool only.

## Conventions

* PEP 8, 88-character lines, double quotes (Ruff format).
* Type hints on all functions (including test helpers); docstrings in
  imperative mood (enforced by Ruff's `D` rules).
* Raise `ValidationError` for bad input, `TaskNotFoundError` /
  `TaskStateError` for business-rule violations, `StorageError` subclasses
  for persistence failures. The CLI turns these into messages.
* Keep output ASCII-only (Windows PowerShell compatibility).
* Prefer clarity over cleverness; this is a portfolio project meant to be
  readable by beginner Python developers.

## Commands (PowerShell, from the project folder)

```powershell
# Create the virtual environment (once)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ruff==0.17.6   # optional dev tool

# Run the app
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --data-file $env:TEMP\scratch-tasks.json

# Run all tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Lint and format check
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

## Maintenance checklist

* Add or update tests for every behaviour change; run the full suite.
* Run Ruff lint and format checks before committing.
* Keep `README.md`, `docs/*.md`, and `CHANGELOG.md` consistent with the code.
  Update `docs/TEST_REPORT.md` only with results you actually ran.
* Bump the version in `task_manager/__init__.py` **and** `pyproject.toml`
  together, and add a `CHANGELOG.md` entry.
* If the JSON format changes, bump `FORMAT_VERSION` in `storage.py` and add a
  migration path; never silently drop unknown fields.
