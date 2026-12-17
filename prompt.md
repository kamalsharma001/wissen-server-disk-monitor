# Prompts Used During Development

A concise, non-repetitive log of the prompts used to explore the problem, align on architecture and edge cases, build the modules, review AI mistakes, and verify the final tool.

---

### 1. Exploring the Problem Statement
- *"Go through the PDF in the folder and explain in plain terms what the company is asking us to build—what the app should do, what inputs it takes, and what output is expected. Don't write any code yet."*

---

### 2. Working Through Edge Cases & Architectural Decisions
- *"Thinking about missing dates first, how should we handle them? Should we treat consecutive available records as consecutive days, or require actual consecutive calendar dates?"*
- *"Before finalizing `days_to_full`, compare averaging individual transition growth rates vs. dividing total net growth by total elapsed calendar days using a simple example with missing dates."*
- *"Let's go with total net growth divided by total elapsed calendar days. Now explain when each of the four alerts should fire again after already firing, and how the app should behave when it doesn't have enough historical data yet."*
- *"If the calculated `days_to_full` estimate is `4.2` days, what should we display—`4d`, `5d`, or `4.2d`? Also, how should we handle duplicate host/date records, zero or negative `total_gb`, missing columns, invalid dates, non-numeric values, and numeric rule IDs like `'2'` vs `'10'`?"*
- *"Use `floor` for displaying `days_to_full` while keeping the threshold comparison unrounded, allow `used_gb` to exceed `total_gb`, keep the latest valid duplicate with a warning, and combine everything we discussed into a clear requirements checklist."*

---

### 3. Project Structure & Step-by-Step Implementation
- *"Create the folder structure and empty files first without implementing any logic, and show me the project tree to review before we start coding."*
- *"Implement the project one module at a time—starting with `monitor/models.py` (typed dataclasses), then `monitor/loader.py`, `monitor/rules.py`, `monitor/formatter.py`, and finally `alerts.py`—keeping everything simple and standard-library only."*

---

### 4. Reviewing & Fixing Validation Gaps in `loader.py`
- *"Looking closely at `loader.py`, I noticed a few gaps we should fix: reject duplicate CSV column names (including duplicates caused by whitespace), detect duplicate keys inside JSON objects instead of keeping the last one, surface malformed CSV parsing errors clearly, and skip rows with unexpected extra fields with a line-numbered warning on `stderr` instead of silently discarding them."*

---

### 5. Building Tests & Sample Inputs
- *"Write independent `pytest` suites (`test_loader.py`, `test_rules.py`, `test_formatter.py`, and subprocess-based `test_cli.py`) covering boundaries, missing dates, invalid inputs, sorting, and `stdout`/`stderr` isolation—without modifying source files during test creation."*
- *"Populate `examples/disk_usage.csv` and `examples/rules.json` with realistic data that genuinely satisfies the rule logic and outputs the four expected alert lines from the brief."*

---

### 6. Independent Verification & Precision Fixes
- *"Do an independent verification of the whole implementation against the official PDF without changing code yet. Report verified requirements, any bugs or ambiguities, and missing test cases."*
- *"Apply the approved fixes: use `Decimal` to fix floating-point precision drift in disk utilization and inode divergence boundaries, reject configurations where `hysteresis_pct > threshold_pct`, add the missing test cases, and run the complete test suite."*

---

### 7. Documentation, Presentation & GitHub Submission
- *"Finalize a concise one-page `README.md` covering how to run the tool and tests, stdlib-only dependencies, our specification assumptions, the 114 passing tests, and honest notes on what the AI got wrong and what we fixed."*
- *"Create a clean, light-theme 6-slide presentation for the 6-minute walkthrough with concise speaker notes, set up `.gitignore` to exclude caches and temporary lock files, verify there are no secrets or leftover files, and push the project cleanly to GitHub."*
