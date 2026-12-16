# Testing Strategy & Verification — Server Disk Capacity Monitor

## Objectives
The test suite validates real-world data resilience, stateful rule accuracy across time, exact boundary precision, and strict CLI stream/exit-code behavior without relying on third-party runtime packages.

## Running Tests
```bash
python -m pytest -v
```
`pytest` is only required to execute the test suite; the CLI tool itself uses only the Python standard library (tested on Python `3.12.9` with `pytest 9.1.1`).

## Test Suite Breakdown (114 Tests)

| File | Count | Scope |
| :--- | :---: | :--- |
| `tests/test_loader.py` | 70 | Reordered CSV headers, UTF-8 BOM, invalid dates/numbers/`NaN`/`inf`, `total_gb <= 0`, `used_gb < 0`, `used_gb > total_gb`, extra/incomplete fields, duplicate `(host, date)` retention, missing/duplicate CSV headers, `strict=True` malformed quoting, duplicate JSON keys, duplicate rule IDs, invalid rule bounds (`hysteresis_pct > threshold_pct`), empty arrays/files |
| `tests/test_rules.py` | 15 | `utilization_pct` hysteresis & strict re-arm boundary; `daily_growth_gb` `streak_days=1`/`2` & calendar-gap reset; `days_to_full` full lookback window, zero/negative growth, missing-date normalization, recovery re-arming, `floor` display, overfilled clamp (`0d`); `inode_divergence` Day-1 baseline & crossings; IEEE-754 `Decimal` boundaries (`57/100`, `28.1/100`, `85.2 - 3.1`); multi-host & multi-rule isolation |
| `tests/test_formatter.py` | 17 | Exact 4-rule output templates, ascending `date` sort, numeric rule IDs (`2` before `10`) before lexicographic IDs, deterministic `host` tie-breakers, whole/fractional/non-scientific number formatting, missing `context_days` & invalid `rule_type` errors |
| `tests/test_cli.py` | 12 | End-to-end `subprocess` runs from external `cwd`, exact 4-line `examples/` output, silent `stdout` on no-alert runs, exit codes (`0`, `1`, `2`), `stderr` warning/error isolation, unsorted/duplicate CSV CLI run, invalid rule schema CLI failure |

## Additional Verification Checks
- **Stdlib-only audit:** AST import inspection across `alerts.py` and `monitor/*.py` confirmed zero non-standard-library dependencies.
- **Clean-copy execution:** Copied the repository to an isolated temporary directory and ran `python -s alerts.py examples/disk_usage.csv examples/rules.json` (user site-packages disabled), confirming exit code `0`, empty `stderr`, and the exact four expected alert lines.
