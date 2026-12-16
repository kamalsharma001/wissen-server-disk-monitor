"""CSV snapshot and JSON rule loading with input validation."""

from __future__ import annotations

import csv
import datetime
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TextIO, Tuple, Union

from monitor.models import (
    DailyGrowthRule,
    DaysToFullRule,
    DiskSnapshot,
    InodeDivergenceRule,
    Rule,
    UtilizationRule,
)

REQUIRED_CSV_COLUMNS = ("date", "host", "used_gb", "total_gb", "inode_pct")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class LoaderError(Exception):
    """Raised when input files cannot be read or fail structural validation."""


def _warn(stream: TextIO, message: str) -> None:
    """Write a non-fatal warning message to the warning stream."""
    print(f"Warning: {message}", file=stream)


def _parse_iso_date(raw: str) -> datetime.date:
    """Parse a strict YYYY-MM-DD calendar date string."""
    value = raw.strip()
    if not _ISO_DATE_RE.match(value):
        raise ValueError(f"invalid date format '{raw}' (expected YYYY-MM-DD)")
    return datetime.date.fromisoformat(value)


def _parse_finite_float(raw: str, field_name: str) -> float:
    """Parse a finite floating-point number from a string."""
    value = raw.strip()
    if not value:
        raise ValueError(f"missing numeric value for '{field_name}'")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"non-finite numeric value '{raw}' for '{field_name}'")
    return num


def _parse_snapshot_row(
    row: Dict[str, Optional[str]],
    line_num: int,
    warn_stream: TextIO,
) -> Optional[DiskSnapshot]:
    """Validate and parse one CSV row into a DiskSnapshot, or return None on error."""
    if any(row.get(col) is None for col in REQUIRED_CSV_COLUMNS):
        _warn(warn_stream, f"line {line_num}: incomplete CSV row; skipping")
        return None

    try:
        snap_date = _parse_iso_date(row["date"] or "")
        host = (row["host"] or "").strip()
        if not host:
            raise ValueError("empty host")

        used_gb = _parse_finite_float(row["used_gb"] or "", "used_gb")
        total_gb = _parse_finite_float(row["total_gb"] or "", "total_gb")
        inode_pct = _parse_finite_float(row["inode_pct"] or "", "inode_pct")
    except ValueError as exc:
        _warn(warn_stream, f"line {line_num}: {exc}; skipping")
        return None

    if total_gb <= 0:
        _warn(warn_stream, f"line {line_num}: total_gb must be > 0 (got {total_gb}); skipping")
        return None
    if used_gb < 0:
        _warn(warn_stream, f"line {line_num}: used_gb must be >= 0 (got {used_gb}); skipping")
        return None
    if not (0.0 <= inode_pct <= 100.0):
        _warn(
            warn_stream,
            f"line {line_num}: inode_pct must be between 0 and 100 (got {inode_pct}); skipping",
        )
        return None

    return DiskSnapshot(
        date=snap_date,
        host=host,
        used_gb=used_gb,
        total_gb=total_gb,
        inode_pct=inode_pct,
    )


def load_snapshots(
    csv_path: Union[str, Path],
    warn_stream: Optional[TextIO] = None,
) -> Dict[str, List[DiskSnapshot]]:
    """Load, validate, deduplicate, and chronologically sort snapshots per host."""
    stream = warn_stream if warn_stream is not None else sys.stderr
    path = Path(csv_path)

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            if reader.fieldnames is None:
                raise LoaderError(f"CSV file '{path}' is empty or missing a header row")

            normalized_fields = [name.strip() for name in reader.fieldnames]
            seen_cols = set()
            duplicate_cols: List[str] = []
            for col in normalized_fields:
                if col in seen_cols and col not in duplicate_cols:
                    duplicate_cols.append(col)
                seen_cols.add(col)
            if duplicate_cols:
                display_cols = ", ".join(col or "<empty>" for col in duplicate_cols)
                raise LoaderError(f"CSV file '{path}' contains duplicate column(s): {display_cols}")

            missing = [col for col in REQUIRED_CSV_COLUMNS if col not in normalized_fields]
            if missing:
                raise LoaderError(
                    f"CSV file '{path}' is missing required column(s): {', '.join(missing)}"
                )
            reader.fieldnames = normalized_fields

            deduped: Dict[Tuple[str, datetime.date], DiskSnapshot] = {}
            for line_num, row in enumerate(reader, start=2):
                if None in row:
                    _warn(stream, f"line {line_num}: unexpected extra CSV field(s); skipping")
                    continue
                if all(v is None or v.strip() == "" for v in row.values()):
                    continue

                snapshot = _parse_snapshot_row(row, line_num, stream)
                if snapshot is None:
                    continue

                key = (snapshot.host, snapshot.date)
                if key in deduped:
                    _warn(
                        stream,
                        f"line {line_num}: duplicate record for host '{snapshot.host}' "
                        f"on {snapshot.date.isoformat()}; keeping latest occurrence",
                    )
                deduped[key] = snapshot
    except OSError as exc:
        raise LoaderError(f"Unable to read CSV file '{path}': {exc}") from exc
    except UnicodeDecodeError as exc:
        raise LoaderError(f"Unable to decode CSV file '{path}' as UTF-8: {exc}") from exc
    except csv.Error as exc:
        raise LoaderError(f"Malformed CSV in file '{path}': {exc}") from exc

    grouped: Dict[str, List[DiskSnapshot]] = {}
    for snapshot in deduped.values():
        grouped.setdefault(snapshot.host, []).append(snapshot)

    for host_snapshots in grouped.values():
        host_snapshots.sort(key=lambda snap: snap.date)

    return grouped


def _require_non_empty_str(obj: Dict[str, Any], key: str, idx: int) -> str:
    """Validate and return a stripped non-empty string field from a rule dict."""
    if key not in obj:
        raise LoaderError(f"Rule at index {idx} is missing required field '{key}'")
    value = obj[key]
    if not isinstance(value, str) or not value.strip():
        raise LoaderError(f"Rule at index {idx} field '{key}' must be a non-empty string")
    return value.strip()


def _require_rule_id(obj: Dict[str, Any], idx: int) -> str:
    """Validate and normalize a rule id (non-empty string or non-bool integer)."""
    if "id" not in obj:
        raise LoaderError(f"Rule at index {idx} is missing required field 'id'")
    value = obj["id"]
    if isinstance(value, bool):
        raise LoaderError(f"Rule at index {idx} field 'id' must be a string")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise LoaderError(f"Rule at index {idx} field 'id' must be a non-empty string")


def _require_finite_number(
    obj: Dict[str, Any],
    key: str,
    idx: int,
    min_val: Optional[float] = None,
    max_val: Optional[float] = None,
) -> float:
    """Validate and return a finite numeric field within optional inclusive bounds."""
    if key not in obj:
        raise LoaderError(f"Rule at index {idx} is missing required field '{key}'")
    value = obj[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LoaderError(f"Rule at index {idx} field '{key}' must be a number")
    num = float(value)
    if not math.isfinite(num):
        raise LoaderError(f"Rule at index {idx} field '{key}' must be finite")
    if min_val is not None and num < min_val:
        raise LoaderError(f"Rule at index {idx} field '{key}' must be >= {min_val}")
    if max_val is not None and num > max_val:
        raise LoaderError(f"Rule at index {idx} field '{key}' must be <= {max_val}")
    return num


def _require_positive_int(obj: Dict[str, Any], key: str, idx: int) -> int:
    """Validate and return a positive integer field (>= 1)."""
    if key not in obj:
        raise LoaderError(f"Rule at index {idx} is missing required field '{key}'")
    value = obj[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise LoaderError(f"Rule at index {idx} field '{key}' must be an integer >= 1")
    return value


def _parse_utilization_rule(obj: Dict[str, Any], rule_id: str, host: str, idx: int) -> Rule:
    threshold_pct = _require_finite_number(obj, "threshold_pct", idx, min_val=0.0, max_val=100.0)
    hysteresis_pct = _require_finite_number(obj, "hysteresis_pct", idx, min_val=0.0, max_val=100.0)
    if hysteresis_pct > threshold_pct:
        raise LoaderError(
            f"Rule '{rule_id}' at index {idx} field 'hysteresis_pct' must be <= threshold_pct"
        )
    return UtilizationRule(
        id=rule_id,
        host=host,
        threshold_pct=threshold_pct,
        hysteresis_pct=hysteresis_pct,
    )


def _parse_daily_growth_rule(obj: Dict[str, Any], rule_id: str, host: str, idx: int) -> Rule:
    min_delta_gb = _require_finite_number(obj, "min_delta_gb", idx, min_val=0.0)
    streak_days = _require_positive_int(obj, "streak_days", idx)
    return DailyGrowthRule(
        id=rule_id,
        host=host,
        min_delta_gb=min_delta_gb,
        streak_days=streak_days,
    )


def _parse_days_to_full_rule(obj: Dict[str, Any], rule_id: str, host: str, idx: int) -> Rule:
    lookback_days = _require_positive_int(obj, "lookback_days", idx)
    max_days_left = _require_finite_number(obj, "max_days_left", idx, min_val=0.0)
    return DaysToFullRule(
        id=rule_id,
        host=host,
        lookback_days=lookback_days,
        max_days_left=max_days_left,
    )


def _parse_inode_divergence_rule(obj: Dict[str, Any], rule_id: str, host: str, idx: int) -> Rule:
    min_gap_pct = _require_finite_number(obj, "min_gap_pct", idx, min_val=0.0, max_val=100.0)
    return InodeDivergenceRule(
        id=rule_id,
        host=host,
        min_gap_pct=min_gap_pct,
    )


_RuleBuilder = Callable[[Dict[str, Any], str, str, int], Rule]

_RULE_BUILDERS: Dict[str, _RuleBuilder] = {
    "utilization_pct": _parse_utilization_rule,
    "daily_growth_gb": _parse_daily_growth_rule,
    "days_to_full": _parse_days_to_full_rule,
    "inode_divergence": _parse_inode_divergence_rule,
}


def _no_duplicate_json_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    """Construct a dict from JSON object pairs while rejecting duplicate keys."""
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise LoaderError(f"Duplicate JSON key '{key}' in rules configuration")
        result[key] = value
    return result


def load_rules(json_path: Union[str, Path]) -> List[Rule]:
    """Load and strictly validate rule configurations from a JSON file."""
    path = Path(json_path)

    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LoaderError(f"Unable to read rules file '{path}': {exc}") from exc
    except UnicodeDecodeError as exc:
        raise LoaderError(f"Unable to decode rules file '{path}' as UTF-8: {exc}") from exc

    try:
        data = json.loads(raw_text, object_pairs_hook=_no_duplicate_json_keys)
    except json.JSONDecodeError as exc:
        raise LoaderError(f"Invalid JSON in rules file '{path}': {exc}") from exc

    if not isinstance(data, list):
        raise LoaderError(f"Rules file '{path}' must contain a JSON array of rule objects")

    rules: List[Rule] = []
    seen_ids = set()

    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            raise LoaderError(f"Rule at index {idx} must be a JSON object")

        rule_id = _require_rule_id(item, idx)
        if rule_id in seen_ids:
            raise LoaderError(f"Duplicate rule id '{rule_id}' at index {idx}")
        seen_ids.add(rule_id)

        host = _require_non_empty_str(item, "host", idx)
        rule_type = _require_non_empty_str(item, "type", idx)

        builder = _RULE_BUILDERS.get(rule_type)
        if builder is None:
            raise LoaderError(f"Rule '{rule_id}' at index {idx} has unknown type '{rule_type}'")

        rules.append(builder(item, rule_id, host, idx))

    return rules
