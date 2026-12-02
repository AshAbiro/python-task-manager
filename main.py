"""Entry point for the Python Task Manager.

Usage (from the project directory)::

    python main.py                      # use data/tasks.json
    python main.py --data-file my.json  # use another file
    python main.py --version
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from task_manager import APP_NAME, __version__
from task_manager.cli import (
    InputFunc,
    OutputFunc,
    TaskManagerCLI,
    resolve_corrupted_storage,
)
from task_manager.manager import TaskManager
from task_manager.storage import JSONStorage, StorageCorruptedError, StorageError

EXIT_OK = 0
EXIT_ERROR = 1


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="main.py",
        description=f"{APP_NAME}: manage your to-do list from the terminal.",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="path to the JSON task file (default: data/tasks.json in the project)",
    )
    parser.add_argument(
        "--version", action="version", version=f"{APP_NAME} {__version__}"
    )
    return parser


def _make_console_safe() -> None:
    """Avoid crashes when printing characters the console cannot encode.

    When output is redirected (for example to a file on Windows), Python may
    use a legacy code page. Replacing unencodable characters is better than
    crashing with UnicodeEncodeError.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def load_manager(
    storage: JSONStorage, input_func: InputFunc, output_func: OutputFunc
) -> TaskManager | None:
    """Load tasks, asking the user what to do if the file is corrupted.

    Returns None when the application should exit without starting.
    """
    try:
        return TaskManager(storage)
    except StorageCorruptedError as problem:
        if not resolve_corrupted_storage(storage, problem, input_func, output_func):
            return None
        return TaskManager(storage)


def main(
    argv: Sequence[str] | None = None,
    input_func: InputFunc = input,
    output_func: OutputFunc = print,
) -> int:
    """Run the application and return a process exit code."""
    args = build_parser().parse_args(argv)
    storage = JSONStorage(args.data_file)
    try:
        manager = load_manager(storage, input_func, output_func)
        if manager is None:
            return EXIT_ERROR
        TaskManagerCLI(manager, input_func, output_func).run()
    except StorageError as error:
        output_func(f" [ERROR] {error}")
        return EXIT_ERROR
    except (KeyboardInterrupt, EOFError):
        output_func("\n Exiting Task Manager. No changes were made. Goodbye!")
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    _make_console_safe()
    sys.exit(main())
