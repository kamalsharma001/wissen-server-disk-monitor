# Engineering Decisions — Server Disk Capacity Monitor

This document records design choices made where the assessment brief leaves room for interpretation.

## 1. Missing Calendar Dates
- **`daily_growth_gb`:** Requires consecutive calendar dates (`delta_days == 1`). Any calendar gap resets the streak to `0`, because consecutive daily increases cannot be verified across unobserved days.
- **`days_to_full`:** Uses the configured `lookback_days` latest available transitions and computes average daily growth as `net_growth / elapsed_calendar_days` (`(end_used - start_used) / (end_date - start_date).days`). This prevents missing-day gaps from inflating daily rates and avoids weighting short 1-day spikes equally with multi-day gaps.
- **`inode_divergence`:** Compares against the previous observed snapshot so a single missed snapshot does not silently suppress a real threshold crossing.
- **`utilization_pct`:** Evaluated per observed snapshot in chronological order.

## 2. Rule Activation, Recovery, and History Requirements
- **`utilization_pct`:** Uses hysteresis; fires at `>= threshold_pct` and re-arms only when utilization drops strictly below `threshold_pct - hysteresis_pct`.
- **`daily_growth_gb`:** Fires once when a qualifying consecutive-day streak first activates; any calendar gap or shortfall `< min_delta_gb` resets the streak and re-arms the rule.
- **`days_to_full`:** Waits until a complete lookback window of transitions is available (avoiding premature alerts on partial history, consistent with the PDF example timeline). Fires on entry into `<= max_days_left` when `avg_daily_growth > 0` and re-arms after recovery (`days_left > max_days_left` or `avg_daily_growth <= 0`).
- **`inode_divergence`:** Requires a prior baseline snapshot below `min_gap_pct`, so it never fires on a host's first snapshot.

## 3. Input Validation & Deduplication
- **Fail fast on structural/config errors:** Missing files, unreadable UTF-8, missing/duplicate/whitespace-duplicate CSV headers, malformed CSV quoting (`strict=True`), invalid JSON, duplicate JSON keys (`object_pairs_hook`), duplicate rule IDs, unknown rule types, and invalid bounds (including `hysteresis_pct > threshold_pct`) raise `LoaderError` and exit `1`.
- **Resilient CSV row handling:** Invalid rows (bad dates, `total_gb <= 0`, `used_gb < 0`, invalid `inode_pct`, `NaN`/`inf`, incomplete or extra fields) are skipped with line-numbered warnings on `stderr`.
- **Overfilled disks & duplicates:** `used_gb > total_gb` is permitted (`>= 100%` utilization; `days_to_full` displays `0d`). Duplicate `(host, date)` rows keep the latest valid occurrence with a `stderr` warning.

## 4. Numeric Precision, Sorting & Formatting
- **Decimal precision:** Percentage metrics (`disk_util_pct`, `inode_gap_pct`) and utilization re-arm thresholds (`threshold_pct - hysteresis_pct`) use standard-library `Decimal(str(...))` to prevent IEEE-754 drift on exact boundaries (e.g., `57/100`, `28.1/100`, `85.2 - 3.1`).
- **Threshold vs display in `days_to_full`:** Compares exact unrounded floating-point `days_left <= max_days_left` and displays `max(0, math.floor(days_left))` as `(Xd)`.
- **Ordering & number formatting:** Sorts by `date` ascending, ASCII-numeric rule IDs numerically (`2` before `10`), non-numeric IDs lexicographically, then `host`. Strips `.0` on whole numbers and avoids scientific notation.
