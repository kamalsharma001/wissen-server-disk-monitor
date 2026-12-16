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
- **Missing calendar dates:** `daily_growth_gb` requires `delta_days == 1` (gaps reset the streak); `days_to_full` uses the last `lookback_days` available transitions with `net_growth / elapsed_calendar_days`; `inode_divergence` compares consecutive observed snapshots (and requires a prior baseline snapshot, so it never fires on Day 1).
- **Re-triggering & history:** All rules re-arm on recovery (including `days_to_full` when `days_left > max_days_left` or `growth <= 0`). `days_to_full` waits for a full `lookback_days` transition window.
- **Validation & duplicates:** Invalid CSV rows skip with a `stderr` warning; `used_gb > total_gb` is allowed; duplicate `(host, date)` rows keep the latest valid occurrence with a `stderr` warning. Missing columns, duplicate headers, or invalid JSON rules fail fast.
- **Ordering & formatting:** Alerts sort by `date`, numeric rule IDs (`2` before `10`), non-numeric IDs lexicographically, then `host`. `days_to_full` checks unrounded floats and displays `max(0, floor(days_left))` as `(Xd)`; thresholds omit `.0` on whole numbers.

## Testing & Verification
Verified via `python -m pytest -v` (**114 passed**) across `tests/test_loader.py` (70), `tests/test_rules.py` (15), `tests/test_formatter.py` (17), and `tests/test_cli.py` (12), covering rule boundaries, gaps, unsorted/duplicate CSV rows, invalid configs, and subprocess CLI `stdout`/`stderr`/exit codes, plus clean-copy execution with `python -s`.

## AI Assistance & Corrections
An AI assistant helped scaffold and implement the modules, tests, examples, and README after edge-case rules were defined. During review and verification, the following real issues were identified and corrected:
- Initial `monitor/loader.py` did not reject duplicate/whitespace-duplicate CSV headers, duplicate JSON keys, malformed CSV quoting (`strict=True`), `hysteresis_pct > threshold_pct`, and silently discarded extra CSV row fields instead of warning and skipping.
- Float division `(used_gb / total_gb) * 100.0` and `threshold_pct - hysteresis_pct` caused IEEE-754 boundary misses (e.g., `57/100`, `28.1/100`, `85.2 - 3.1`); switched those calculations to `Decimal`.
- Updated `monitor/formatter.py` to cast numbers to `float` before `.is_integer()` for Python `< 3.12` compatibility.
