# Server Disk Capacity Monitor

A Python 3 CLI tool that reads daily server disk and inode usage CSV snapshots, evaluates configurable JSON capacity rules per host, and prints triggered alerts in chronological order.

## Rules Supported
- **`utilization_pct`**: Fires at `(used_gb / total_gb * 100) >= threshold_pct`; suppressed until utilization drops strictly below `threshold_pct - hysteresis_pct`.
- **`daily_growth_gb`**: Fires when daily `used_gb` growth is `>= min_delta_gb` for `streak_days` consecutive calendar days (only on the day the streak activates).
- **`days_to_full`**: Estimates remaining days using net growth over the last `lookback_days` transitions and fires on entry into `<= max_days_left` when `growth > 0`.
- **`inode_divergence`**: Fires when `inode_pct - disk_util_pct` crosses from `< min_gap_pct` to `>= min_gap_pct`.

## Installation & Run
Requires Python 3 (tested on Python 3.12.9). Runtime uses only the **Python standard library** with no third-party dependencies to install; `pytest` is optional and only needed to run the test suite.

```bash
python alerts.py examples/disk_usage.csv examples/rules.json
python -m pytest -v
```

Alerts print only to `stdout` (nothing prints when no rules fire). Warnings and errors go to `stderr`; fatal input/CLI errors exit non-zero.

## Assumptions for Specification Ambiguities

- **Missing dates:** `daily_growth_gb` resets its streak when a calendar day is missing. `days_to_full` calculates average growth using the actual elapsed days. `inode_divergence` compares consecutive available snapshots and requires a previous snapshot.
- **Alert re-triggering:** Rules can trigger again after recovery. `days_to_full` also resets when the estimated time to full exceeds the configured limit or growth becomes zero or negative.
- **Input validation:** Invalid CSV rows are skipped with a warning. Duplicate rows keep the latest valid entry. Missing columns, duplicate headers, and invalid JSON configurations produce errors. Disk usage above total capacity is allowed.
- **Alert ordering and formatting:** Alerts are sorted by date, then rule ID (numeric IDs first, in numerical order), and host. `days_to_full` uses unrounded values for comparisons and displays the result as whole days. Unnecessary decimal zeros are removed from output.

## Testing & Verification
Verified via `python -m pytest -v` (**114 passed**) across `tests/test_loader.py` (70), `tests/test_rules.py` (15), `tests/test_formatter.py` (17), and `tests/test_cli.py` (12), covering rule boundaries, gaps, unsorted/duplicate CSV rows, invalid configs, and subprocess CLI `stdout`/`stderr`/exit codes, plus clean-copy execution with `python -s`.

## AI Assistance & Corrections

AI was used to help build the project, write tests, create sample inputs, and review the implementation.

During testing and code review, we identified and fixed the following issues:

- **CSV and JSON validation:** The initial code did not properly detect duplicate CSV headers, duplicate JSON keys, malformed CSV rows, and some invalid configurations. These checks were added to make input handling more reliable.
- **Floating-point precision:** Some calculations produced slightly incorrect results at exact threshold boundaries. We corrected this by using Python's standard-library `Decimal` for percentage and hysteresis calculations.
- **Number formatting:** We fixed a formatting compatibility issue to ensure numbers are displayed correctly across supported Python versions.

All corrections were followed by additional tests and verification.
