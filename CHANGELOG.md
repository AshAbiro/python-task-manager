# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-02

First release.

### Added

- Interactive terminal menu with a live dashboard (total, pending, completed,
  and overdue counts).
- Add, view (table plus a detail view), update, delete (requires
  confirmation), complete, and reopen tasks.
- Update screen: Enter keeps the current value, and `-` clears the
  description or due date.
- Case-insensitive search across title, description, and category.
- Filters: pending, completed, low/medium/high priority, category, overdue.
- Sorting by creation date, title, due date, or priority, in both
  directions. Tasks without a due date are listed last. Ties keep the order
  in which tasks were added, except "creation date, newest first", where a
  later-added task counts as newer.
- Statistics screen with a completion bar. Division by zero cannot occur.
- JSON storage (`data/tasks.json`, or another file via `--data-file`):
  - UTF-8 with or without a BOM.
  - Atomic saves through a temporary file in the same folder.
  - Strict validation on load, rejecting duplicate keys, duplicate IDs,
    unknown fields, and inconsistent states.
- Corrupted-file protection: the file is never overwritten. After you type
  `yes`, it is renamed to a timestamped `.bak` backup.
- Input validation:
  - Titles, descriptions, categories, priorities, statuses, and dates
    (including impossible calendar dates).
  - Menu choices, task numbers, confirmations, task IDs, and input over
    1000 characters.
  - Control characters and bidirectional-override characters are rejected.
- Graceful handling of Ctrl+C and end-of-input, with no tracebacks.
- An invisible byte-order mark at the start of piped input (added by Windows
  PowerShell 5.1) is ignored.
- Display-width-aware table layout for wide (CJK) characters.
- `unittest` suite (unit tests plus subprocess-based CLI integration tests).
- GitHub Actions workflow: Ubuntu and Windows, Python 3.11 to 3.14, plus a
  Ruff lint and format job (Ruff pinned to 0.17.6).
- MIT License.
- VS Code test discovery and debug configurations.
- Documentation: README, architecture, user guide, test report, CLAUDE.md.
