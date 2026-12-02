# Test Report

**Project:** Python Task Manager v1.0.0
**Date of final verification:** 2026-12-02
**Platform:** Windows 11 Home (10.0.26300), Windows PowerShell 5.1 and Git Bash
**Primary interpreter:** CPython 3.14.5, in the project `.venv`

This report contains only results that were actually produced. Anything that
was not verified is listed under [Not verified](#not-verified).

## 1. Automated test suite

Command (run from the project folder):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Final result: **173 tests, 0 failures, 0 errors, 0 skipped.**

| Test module | Tests | Covers |
| --- | ---: | --- |
| `tests/test_cli.py` | 52 | menus, every filter and sort option, add/update/delete/complete/reopen flows, invalid input, deletion confirmation, Ctrl+C and end-of-input, storage-failure messages, corrupted-file prompt, wide-character tables, **subprocess integration tests** of `main.py` |
| `tests/test_manager.py` | 44 | CRUD, complete/reopen, search, filters, sorting (including same-second ties), statistics, rollback after failed saves, persistence across restarts |
| `tests/test_validators.py` | 32 | titles, descriptions, categories, priorities, statuses, dates (format, impossible dates, leap days, full-width digits), timestamps, menu choices, task numbers, confirmations, task IDs, search keywords, input length, control characters |
| `tests/test_storage.py` | 25 | missing file initialisation, round trip, UTF-8/BOM handling, malformed and invalid JSON structures, duplicate keys and IDs, deep nesting, huge integers, permission errors, failed/interrupted writes, atomic replacement, corrupted-file backups |
| `tests/test_models.py` | 20 | task creation, UUID uniqueness (500 tasks), immutability, invariants, serialisation and deserialisation, deadline and overdue rules |

### Same suite on other Python versions

The final code was copied (only the files Git would commit) into a scratch
folder and the suite was run with standalone interpreters downloaded into
that scratch folder. Nothing was installed globally.

| Interpreter | Result |
| --- | --- |
| CPython 3.11.15 | 173 tests OK |
| CPython 3.12.13 | 173 tests OK |
| CPython 3.13.13 | 173 tests OK |
| CPython 3.14.5 | 173 tests OK |

After each run, the copy's `data/` folder still contained only `.gitkeep`.

## 2. Lint and format

```powershell
.\.venv\Scripts\python.exe -m ruff check .          # All checks passed!
.\.venv\Scripts\python.exe -m ruff format --check . # 20 files already formatted
```

Ruff 0.17.6, configured in `pyproject.toml` with target `py311`. The lint
covers the 15 Python files. The format check also includes the Markdown
documents, because Ruff 0.17 checks the code blocks inside Markdown files. Ruff is a
development tool only and is pinned to this version in CI and in the docs.

## 3. CLI end-to-end verification (final code)

`main.py` was run as a real process with scripted input against data files in
a temporary folder (`--data-file`). Results of the final run:

| Scenario | Result |
| --- | --- |
| Session 1: add three tasks (one with an alias priority `l`, one with all defaults) | 3 x `[OK] ... added` |
| Session 2: view and details (overdue marker), update with `-` to clear the description and due date, complete, search (`MILK`, case-insensitive), overdue filter, sort by due date, statistics | all `[OK]`; statistics showed 0 overdue and 33.3% after completing the only overdue task |
| Session 3 (new process): dashboard shows the saved state; reopen; delete with `y` | `Total Tasks : 3` on start, then `[OK]` for reopen and delete |
| JSON on disk after session 3 | exactly the two expected tasks with the expected status, priority, due date and description |
| Session 4: data file made read-only (`attrib +R`), then add a task | `[ERROR] Could not save your changes` and `Nothing was changed`; no `[OK]`; dashboard total stayed at 2; file SHA-256 unchanged; no leftover `.tmp` files |
| Session 5: truncated JSON file, answer Enter at the recovery prompt | explanation shown, `No changes were made. Exiting.`, exit code 1; file SHA-256 unchanged; no `.bak` created |
| Piped input from Windows PowerShell 5.1 (adds a byte-order mark) | `"0" \| python main.py ...` exits normally with code 0 |

## 4. Independent verification during development

Three review rounds with independent reviewer agents were run during
development. Every finding was re-checked by a separate agent that tried to
refute it, and only confirmed findings were acted on.

| Round | Confirmed findings | Outcome |
| --- | ---: | --- |
| 1. Code review (data integrity, adversarial CLI testing, spec compliance, test quality) | 19 (1 major, the rest minor or nit) | all fixed, with regression tests |
| 2. Fix verification (each fix reverted in a copy to check that a test fails) and a regression hunt | 5 (1 minor, 4 nits) | all fixed; one missing regression test added |
| 3. Final audit (end-to-end, repository hygiene, documentation accuracy, CI and version compatibility) | 15 (none critical or major; mostly documentation accuracy) | all fixed (see below) |

Examples of defects found and fixed:

- **Over-long input:** typing more than 1000 characters at the "Press Enter"
  prompt crashed the app with a traceback.
- **Duplicate JSON keys:** these were silently accepted, so the next save
  could discard data. They are now rejected as corrupted.
- **Unusual JSON:** deeply nested JSON and huge integers produced tracebacks.
  They are now treated as corrupted files.
- **Byte-order mark:** files and piped input starting with a UTF-8 BOM are
  now handled.
- **Same-second ties:** tasks created in the same second were sorted by a
  random UUID. They now keep insertion order.
- **Unicode text:** non-breaking spaces and emoji were wrongly rejected, and
  CJK, Thai and Hindi text broke the table layout.
- **Search echo:** the search keyword could print terminal escape codes. It is
  now validated.

### What round 3 verified (code state before its own small fixes)

These checks were performed by the audit agents in scratch copies. The
documentation and BOM fixes made afterwards were re-verified with the full
suite, lint, `actionlint`, and the end-to-end run in section 3.

- **Menus:** every main menu option (0-10), filter option (0-7) and sort
  option (0-8) was run, with dashboard and statistics counts checked by hand
  against the JSON file.
- **Persistence:** state carried over correctly across 4 separate processes.
- **Corrupted files:** 32 variants were tested with the answers Enter, `n`,
  `y`, garbage and end-of-input. The file bytes were unchanged unless `yes`
  was typed. With `yes`, the backup was byte-identical to the original and a
  fresh file was created. No tracebacks occurred.
- **Real save failures during a session:** read-only file, write permission
  denied with `icacls`, data folder replaced by a file, and file held open by
  another process. Each was tested with add, update, delete, complete and
  reopen. In every case: `[ERROR]`, no `[OK]`, unchanged in-app state,
  unchanged file, no temp files left, and the app kept running.
- **End-of-input:** closing input at 14 different prompts gave no traceback
  and no partial save.
- **KeyboardInterrupt:** injected at each of 39 prompts. It never escaped,
  and the file always stayed valid.
- **Default data location:** `data/tasks.json` is created inside the project
  folder even when the app is started from another folder.

## 5. Test isolation

- **Temporary storage:** every test that touches the file system uses
  `tempfile.TemporaryDirectory()`. The CLI tests use in-memory storage, or
  `--data-file` inside a temporary folder.
- **Suite in a copy:** the suite was run in a copy of the repository. Its
  `data/` folder contained only `.gitkeep` before and after (same hash), and
  no new files appeared anywhere in the copy.
- **Temp folder:** with `TEMP`/`TMP` pointed at an empty folder, the suite
  left that folder empty afterwards.
- **Real data:** the real `data/` folder contains only `.gitkeep`.
  `data/tasks.json` has never been created or read during development or
  testing.

## 6. Repository hygiene

- **Files Git would commit:** `git status --porcelain --untracked-files=all`
  lists only source, tests, documentation, configuration, `LICENSE` and
  `data/.gitkeep`.
- **Ignored files:** `git check-ignore` confirms that these are excluded:
  - `data/tasks.json`, any `data/*.json`, and `*.tmp` and `*.bak` files
    (including the app's temp and backup files);
  - `.env` and `.env.*`;
  - `.venv/`, `__pycache__/`, `.ruff_cache/`, `.pytest_cache/`, `.coverage`
    and `htmlcov/`.
- **Sensitive-data scan:** all committable files were searched for
  credentials, tokens, API keys, emails, absolute and home paths, user and
  machine names. No secrets or private paths were found. A reference to the
  author's local workspace folder in `CLAUDE.md` was found and removed.
- **VS Code configuration:** the `.vscode` files contain no absolute or
  machine-specific paths.

## 7. GitHub Actions configuration (local checks only)

- **YAML:** `.github/workflows/tests.yml` parses with PyYAML.
- **Triggers and permissions:** the workflow runs on `push` and
  `pull_request`, with `permissions: contents: read`.
- **Matrix:** `ubuntu-latest` and `windows-latest` × Python 3.11, 3.12, 3.13
  and 3.14, plus a Ruff lint and format job.
- **actionlint:** version 1.7.12 reported no issues.
- **Actions:** only official actions are used. `actions/checkout@v7` and
  `actions/setup-python@v7` were confirmed to exist with `gh api` and
  `git ls-remote`.
- **Local run of the CI commands:** the test, lint and format commands from
  the workflow pass locally on Windows.

**The workflow has not run on GitHub yet**, because the repository has not
been published. No CI result is claimed.

## Not verified

- **Linux:** the Linux half of the CI matrix (`ubuntu-latest`) could not be
  run locally, because WSL and Docker are not available. The code has no
  platform-specific branches, but Linux results are unconfirmed until CI
  runs.
- **A real Ctrl+C keypress:** this could not be sent to a piped child
  process. Ctrl+C handling is covered by injecting `KeyboardInterrupt` at
  every prompt, in unit tests and in the round-3 audit.
- **Killing the process during the atomic rename:** not tested. The design
  relies on `os.replace` being atomic.
- **Emoji column widths:** these are approximations, and some terminals may
  draw certain emoji wider or narrower.
- **Code coverage:** no coverage percentage was measured.
