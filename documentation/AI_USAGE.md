# AI Usage Log — Server Disk Capacity Monitor

**AI Tool Used:** Antigravity (Gemini 4 Hydrogen)  
**Scope:** End-to-end requirements analysis, modular architecture, implementation, `pytest` test suite, sample inputs, verification, and documentation for `Chandigarh_AI_Question.pdf`.

---

## 1. Problem Understanding & Requirement Extraction
- **Purpose:** Extract exact specifications and surface ambiguities before writing any code.
- **Prompt Summary:** *"Go through the PDF properly, explain what the application is supposed to do, its inputs, and expected output—no implementation or code yet."*
- **AI Contribution:** Read `Chandigarh_AI_Question.pdf` and summarized the CLI goal, CSV/JSON input schemas, all four rule definitions, exact output format, and evaluation deliverables. Highlighted key ambiguities early: missing calendar dates, rule ID ordering, `days_to_full` rounding/re-firing, Day-1 `inode_divergence` behavior, and dirty CSV handling.
- **Verification / Decisions:** Follow-up prompts resolved each ambiguity step by step before coding:
  - Missing dates: reset `daily_growth_gb` streaks on gaps (`delta_days != 1`), normalize `days_to_full` via `net_growth / elapsed_calendar_days` across concrete numerical examples, and compare `inode_divergence` against the last observed snapshot.
  - History & re-firing: episode-based re-arming across all four rules; wait for a full `lookback_days` transition window for `days_to_full` (verified against the PDF's own `2026-09-02` example data).
  - Formatting & validation: `floor` display for `days_to_full` with unrounded trigger checks, numeric-first rule ID ordering (`2` before `10`), `used_gb > total_gb` allowed, latest valid occurrence kept on duplicate `(host, date)`, and a combined requirements checklist.

---

## 2. Architecture & Incremental Implementation
- **Purpose:** Scaffold a clean standard-library Python layout and implement each module sequentially with review gates.
- **Prompt Summary:** *"Create the folder structure and empty files first without implementation, then implement `monitor/models.py`, `monitor/loader.py`, `monitor/rules.py`, `monitor/formatter.py`, `alerts.py`, and `examples/` one file at a time."*
- **AI Contribution:**
  - Created `alerts.py`, `monitor/` (`models.py`, `loader.py`, `rules.py`, `formatter.py`), `tests/`, `examples/`, and `README.md`.
  - Implemented immutable typed dataclasses (`DiskSnapshot`, four rule classes, `Alert`), CSV/JSON loaders, stateful rule evaluators, numeric-aware alert sorting/formatting, and the `argparse` CLI entry point.
  - Populated `examples/disk_usage.csv` and `examples/rules.json` to satisfy the implemented rules and produce the four exact PDF output lines.
- **Review & Corrections Applied:**
  - **Duplicate CSV headers:** Initial `monitor/loader.py` did not reject duplicate column names (including duplicates revealed after stripping whitespace); added explicit duplicate-header validation raising `LoaderError`.
  - **Duplicate JSON keys:** `json.loads` silently accepted repeated keys in JSON objects; added `object_pairs_hook=_no_duplicate_json_keys` to reject them.
  - **Malformed CSV quoting:** Enabled `csv.DictReader(..., strict=True)` and caught `csv.Error` to raise `LoaderError`.
  - **Extra CSV fields:** Initial `monitor/loader.py` silently discarded excess fields via `row.pop(None, None)`; updated at user direction to skip the row and emit a line-numbered warning to `stderr`.
  - **Python `< 3.12` formatting compatibility:** Updated `_format_number` in `monitor/formatter.py` to cast `float(value)` before calling `.is_integer()`.

---

## 3. Test Generation & End-to-End CLI Checks
- **Purpose:** Build an independent `pytest` suite and verify actual CLI execution without modifying source code during test runs.
- **Prompt Summary:** *"Write focused tests in `tests/test_loader.py`, `tests/test_rules.py`, `tests/test_formatter.py`, and `tests/test_cli.py`, and run end-to-end CLI checks."*
- **AI Contribution:**
  - Created 67 loader tests, 12 rule-engine tests, 17 formatter tests, and 10 `subprocess`-based CLI tests (106 tests total at that milestone).
  - Pre-example end-to-end verification accurately reported exit code `1` on the still-empty `examples/` placeholders before they were populated, and verified exit code `0` / empty `stdout` on no-alert inputs and non-zero exit codes on missing/invalid files and CLI args.

---

## 4. Independent Verification, Precision Fix & Additional Edge Cases
- **Purpose:** Audit the completed codebase against `Chandigarh_AI_Question.pdf` without editing files first, then apply approved fixes.
- **Prompt Summary:** *"Perform an independent verification against the PDF; report verified requirements, potential bugs, missing tests, and recommended changes; then apply the approved corrections."*
- **Issues Found & Corrected:**
  1. **IEEE-754 floating-point precision drift:** `(used_gb / total_gb) * 100.0` evaluated `57/100 * 100.0` as `56.99999999999999 < 57` and `53.0 - (28/100 * 100.0)` as `24.999999999999996 < 25`, while `85.2 - 3.1` drifted to `82.10000000000001`. Updated `DiskSnapshot._disk_util_decimal` / `inode_gap_pct` in `monitor/models.py` and `rearm_below` in `monitor/rules.py` to use standard-library `Decimal(str(...))`.
  2. **Hysteresis bound validation:** Updated `_parse_utilization_rule` in `monitor/loader.py` to reject `hysteresis_pct > threshold_pct`.
  3. **Missing test coverage:** Added 8 new tests covering IEEE-754 exact percentage/hysteresis boundaries, `daily_growth_gb` with `streak_days=1`, multiple rules on the same host, `hysteresis_pct == threshold_pct` / `hysteresis_pct > threshold_pct`, whitespace-host deduplication, and CLI runs with invalid rule schemas and duplicate CSV rows.

---

## 5. Final Verification & Documentation
- **Final Regression Audit & Verification Commands Executed:**
  - `python -m pytest -v` / `python -m pytest -q`: **114 passed, 0 failed** (`test_loader.py`: 70, `test_rules.py`: 15, `test_formatter.py`: 17, `test_cli.py`: 12).
  - `python alerts.py examples/disk_usage.csv examples/rules.json`: Exited `0` with empty `stderr` and all four expected lines on `stdout`.
  - AST import scan across `alerts.py` and `monitor/*.py`: Confirmed zero non-standard-library imports (`Non-stdlib imports: []`).
  - Clean-copy execution: Copied the project into a temporary directory and ran `python -s alerts.py examples/disk_usage.csv examples/rules.json` (user site-packages disabled), confirming exit code `0`, empty `stderr`, and exact alert output, plus separate warning (`stdout` alerts only, `stderr` warnings) and missing-file error checks (`stderr` only, exit `1`).
- **Documentation:** Finalized the one-page `README.md` (34 lines) reflecting Python 3.12.9 testing, optional `pytest` usage, specification assumptions, `114 passed`, and verified AI corrections.
