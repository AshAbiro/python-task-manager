# User Guide

This guide walks through every menu option of Task Manager. Start the app
from the project folder:

```powershell
python main.py
```

The main menu shows live counts and the available options:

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
 ...
 [10] View Statistics
 [0]  Exit
------------------------------------------------------------
 Enter your choice:
```

Type the number of an option and press Enter. After each action you will see
`Press Enter to return to the main menu...`.

## General rules

| Situation | What happens |
| --- | --- |
| Invalid answer (for example a bad date) | `[ERROR] <reason>` is printed and the question is asked again. |
| Three invalid answers to a question inside an action (for example a title, date, task number or y/n) | The action is cancelled and you return to the menu. Nothing is saved. |
| Invalid choice in the main menu or the Filter/Sort menus | An error is shown and the menu question is simply asked again (no limit). |
| Pressing Enter at a "choose a task" prompt | Cancels the action. |
| Ctrl+C or Ctrl+Z then Enter (end of input) | The app exits cleanly. Every change made before that is already saved. |
| A save fails (for example the disk is full or the file is locked) | `[ERROR] Could not save your changes` is shown and nothing changes. |

Message prefixes: `[OK]` means success, `[!]` is a warning or notice, and
`[ERROR]` means something was rejected or failed.

Limits: titles can be 1-100 characters, descriptions up to 500, categories up
to 30, search keywords up to 100, and any single line of input up to 1000
characters. Text fields cannot contain line breaks or other control
characters.

---

## [1] Add Task

You will be asked for these fields, one at a time:

| Prompt | Required? | Notes |
| --- | --- | --- |
| Title | yes | Leading and trailing spaces are removed. A blank or spaces-only title is rejected. |
| Description | no | Press Enter to leave it empty. |
| Category | no | Press Enter to use `General`. |
| Priority | no | `low`, `medium`, or `high` (any capitalisation). Shortcuts: `l`/`m`/`h` or `1`/`2`/`3`. Enter means `medium`. |
| Due date | no | `YYYY-MM-DD`, for example `2026-12-31`. Past dates are allowed. Impossible dates such as `2026-02-30` are rejected. |

```text
 Title (required): Complete Python project
 Description (optional): Develop and test the task manager
 Category (Enter for 'General'): Study
 Priority [low/medium/high] (Enter for medium): high
 Due date YYYY-MM-DD (optional): 2026-12-05
 [OK] Task 'Complete Python project' added.
```

The task gets a unique ID, a creation timestamp, and the status `pending`.

## [2] View All Tasks

Shows every task in the order they were added:

```text
   #  Title                     Category      Priority  Status     Due Date
 ------------------------------------------------------------------------------
   1  Complete Python project   Study         high      pending    2026-12-05
   2  Renew library books       Personal      medium    completed  2026-11-28
   3  Prepare internship CV     Career        high      pending    -

 3 task(s) shown.

 Enter a task number to see details (Enter to go back): 1
```

- Long titles and categories are shortened with `...` so the table stays
  aligned.
- `-` means no due date.
- An overdue task shows `!` after its due date, with a legend under the table.

Typing a number shows every field of that task, including its description,
timestamps, and ID.

## [3] Update Task

1. Choose the task by its number.
2. The current values are shown.
3. For each field:
   - press **Enter** to keep the current value;
   - type a new value to change it;
   - type **`-`** to clear an optional field (description or due date).

```text
 Title [Complete Python project]:
 Description [Develop and test the task manager]: -
 Category [Study]:
 Priority [high]: medium
 Due date [2026-12-05]: 2026-12-10
 [OK] Task 'Complete Python project' updated.
```

If you change nothing, you will see `No changes were made.` and the "updated"
timestamp stays the same. Updating a completed task keeps it completed.

## [4] Delete Task

Choose a task, then confirm:

```text
 Permanently delete 'Renew library books'? (y/n): y
 [OK] Task 'Renew library books' deleted.
```

Only `y`/`yes` deletes and only `n`/`no` cancels. Any other answer is asked
again. After three invalid answers the deletion is cancelled and the task is
kept.

## [5] Complete Task

Only **pending** tasks are listed. Choose one to mark it completed. The
completion time is recorded:

```text
 [OK] Task 'Prepare internship CV' marked as completed.
```

If every task is already completed you will see
`All tasks are already completed.`

## [6] Reopen Task

Only **completed** tasks are listed. Reopening sets the status back to
`pending` and clears the completion time.

## [7] Search Tasks

Enter a keyword. The search ignores capitalisation and looks in the title,
description, and category:

```text
 Search keyword: python

 Results for 'python':

   #  Title                     Category      Priority  Status     Due Date
 ------------------------------------------------------------------------------
   1  Complete Python project   Study         high      pending    2026-12-05

 1 task(s) shown.
```

If nothing matches you will see `No tasks match '<keyword>'.`

## [8] Filter Tasks

| Option | Shows |
| --- | --- |
| 1 | Pending tasks |
| 2 | Completed tasks |
| 3 / 4 / 5 | Low / medium / high priority tasks |
| 6 | One category. The categories in use are listed first; matching ignores capitalisation. Press Enter to cancel. |
| 7 | Overdue tasks: pending tasks whose due date is **before today** |
| 0 | Back to the main menu |

A task due today is **not** overdue. Completed tasks are never overdue.

## [9] Sort Tasks

| Option | Order |
| --- | --- |
| 1 / 2 | Creation date, oldest or newest first |
| 3 / 4 | Title, A-Z or Z-A (ignoring capitalisation) |
| 5 / 6 | Due date, earliest or latest first. Tasks **without** a due date are always listed last. |
| 7 / 8 | Priority, high to low or low to high |
| 0 | Back to the main menu |

Sorting only changes what is displayed; it does not change the stored order.
Tasks that tie (for example two `high` tasks) keep the order they were added
in. The one exception is option 2, "newest first": a task added later counts
as newer, so it comes first even if both were created in the same second. The numbers shown in a sorted list are only for that display.
Update, Delete, Complete, and Reopen always show their own numbered list, so
sorting can never cause the wrong task to be changed.

## [10] View Statistics

```text
 Total tasks            : 3
 Pending tasks          : 2
 Completed tasks        : 1
 Overdue tasks          : 0
 High-priority pending  : 2
 Completion             : [#######-------------] 33.3%
```

With no tasks, the completion rate is shown as 0.0%.

## [0] Exit

Prints a goodbye message. Every change was already saved when it was made,
so there is nothing else to save.

---

## Where your data lives

- By default: `data/tasks.json` in the project folder. This file is excluded
  from Git so your personal tasks are never committed.
- To use another file: `python main.py --data-file path\to\my-tasks.json`.

### If the data file is damaged

If the file cannot be read (for example after a bad manual edit), the app
will **not** start with an empty list and will **not** overwrite the file. It
shows the problem and asks:

```text
 Back up the file and start fresh? Type 'yes' to confirm:
```

- Press Enter (or type anything else) to exit with the file untouched. You
  can then fix it in a text editor.
- Type `yes` to rename it to `tasks.json.corrupted-YYYYMMDD-HHMMSS.bak` in the
  same folder and start with an empty list. The backup keeps the original
  contents exactly.

Only run one copy of the app at a time against the same file. Two copies
saving at once can overwrite each other's changes.
