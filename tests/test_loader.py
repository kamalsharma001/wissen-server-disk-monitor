"""Tests for CSV snapshot and JSON rule loading in monitor.loader."""

from __future__ import annotations

import datetime
import io
import json
from pathlib import Path

import pytest

from monitor.loader import LoaderError, load_rules, load_snapshots
from monitor.models import (
    DailyGrowthRule,
    DaysToFullRule,
    DiskSnapshot,
    InodeDivergenceRule,
    UtilizationRule,
)

HEADER = "date,host,used_gb,total_gb,inode_pct"


def _write_csv(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def _write_json(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 1. Valid CSV loading, column order independence, chronological sorting
# ---------------------------------------------------------------------------


def test_load_snapshots_valid_reordered_columns_bom_and_sorting(tmp_path: Path) -> None:
    csv_path = tmp_path / "usage.csv"
    csv_content = (
        "\ufeffinode_pct,host,total_gb,date,used_gb\n"
        "66.5,db-prod-01,1000,2026-09-03,865\n"
        "\n"
        "78.5,app-node-02,500,2026-09-01,310\n"
        "62.0,db-prod-01,1000,2026-09-01,740\n"
        "64.0,db-prod-01,1000,2026-09-02,790\n"
        "99.0,app-node-02,500,2026-09-02,520\n"  # used_gb > total_gb is allowed
    )
    csv_path.write_text(csv_content, encoding="utf-8")

    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    assert warnings.getvalue() == ""
    assert set(grouped.keys()) == {"db-prod-01", "app-node-02"}

    assert grouped["db-prod-01"] == [
        DiskSnapshot(datetime.date(2026, 9, 1), "db-prod-01", 740.0, 1000.0, 62.0),
        DiskSnapshot(datetime.date(2026, 9, 2), "db-prod-01", 790.0, 1000.0, 64.0),
        DiskSnapshot(datetime.date(2026, 9, 3), "db-prod-01", 865.0, 1000.0, 66.5),
    ]
    assert grouped["app-node-02"] == [
        DiskSnapshot(datetime.date(2026, 9, 1), "app-node-02", 310.0, 500.0, 78.5),
        DiskSnapshot(datetime.date(2026, 9, 2), "app-node-02", 520.0, 500.0, 99.0),
    ]


def test_load_snapshots_ignores_extra_header_columns(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "extra_col.csv",
        (
            "date,host,region,used_gb,total_gb,inode_pct\n"
            "2026-09-01,db-prod-01,ap-south-1,100,500,25.0\n"
        ),
    )
    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    assert warnings.getvalue() == ""
    assert grouped["db-prod-01"] == [
        DiskSnapshot(datetime.date(2026, 9, 1), "db-prod-01", 100.0, 500.0, 25.0)
    ]


# ---------------------------------------------------------------------------
# 2. Invalid CSV rows
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_row",
    [
        "2026/09/01,h1,100,500,50.0",        # wrong date separator
        "20260901,h1,100,500,50.0",          # compact ISO date rejected
        "2026-02-30,h1,100,500,50.0",        # impossible calendar date
        "not-a-date,h1,100,500,50.0",        # non-date string
        "2026-09-01,,100,500,50.0",          # blank host
        "2026-09-01,   ,100,500,50.0",       # whitespace-only host
        "2026-09-01,h1,abc,500,50.0",        # non-numeric used_gb
        "2026-09-01,h1,100,xyz,50.0",        # non-numeric total_gb
        "2026-09-01,h1,100,500,n/a",         # non-numeric inode_pct
        "2026-09-01,h1,,500,50.0",           # empty used_gb
        "2026-09-01,h1,NaN,500,50.0",        # NaN
        "2026-09-01,h1,100,inf,50.0",        # Infinity
        "2026-09-01,h1,100,500,-Infinity",   # -Infinity
        "2026-09-01,h1,100,0,50.0",          # zero total_gb
        "2026-09-01,h1,100,-10,50.0",        # negative total_gb
        "2026-09-01,h1,-1,500,50.0",         # negative used_gb
        "2026-09-01,h1,100,500,-0.1",        # inode_pct < 0
        "2026-09-01,h1,100,500,100.1",       # inode_pct > 100
        "2026-09-01,h1,100,500",             # incomplete row (fewer columns)
    ],
)
def test_load_snapshots_skips_invalid_rows_with_warning(
    tmp_path: Path, bad_row: str
) -> None:
    csv_path = _write_csv(
        tmp_path,
        "bad_row.csv",
        f"{HEADER}\n{bad_row}\n2026-09-02,h1,120,500,55.0\n",
    )
    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    assert "line 2:" in warnings.getvalue()
    assert grouped == {
        "h1": [DiskSnapshot(datetime.date(2026, 9, 2), "h1", 120.0, 500.0, 55.0)]
    }


def test_load_snapshots_default_stderr_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_csv(
        tmp_path,
        "stderr.csv",
        f"{HEADER}\n2026-09-01,h1,10,0,50\n",
    )
    grouped = load_snapshots(csv_path)

    captured = capsys.readouterr()
    assert grouped == {}
    assert captured.out == ""
    assert "Warning: line 2:" in captured.err


# ---------------------------------------------------------------------------
# 3. Duplicate (host, date) records
# ---------------------------------------------------------------------------


def test_load_snapshots_duplicate_host_date_keeps_latest_valid_occurrence(
    tmp_path: Path,
) -> None:
    csv_path = _write_csv(
        tmp_path,
        "dup.csv",
        (
            f"{HEADER}\n"
            "2026-09-01,h1,100,500,40.0\n"
            "2026-09-01,h1,150,500,45.0\n"
            "2026-09-01,h1,150,0,45.0\n"   # invalid later duplicate should not erase prior valid row
        ),
    )
    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    warn_text = warnings.getvalue()
    assert "line 3: duplicate record for host 'h1' on 2026-09-01" in warn_text
    assert "line 4: total_gb must be > 0" in warn_text
    assert grouped["h1"] == [
        DiskSnapshot(datetime.date(2026, 9, 1), "h1", 150.0, 500.0, 45.0)
    ]


# ---------------------------------------------------------------------------
# 4. Missing headers, missing required columns, duplicate normalized headers
# ---------------------------------------------------------------------------


def test_load_snapshots_empty_file_raises_loader_error(tmp_path: Path) -> None:
    csv_path = _write_csv(tmp_path, "empty.csv", "")
    with pytest.raises(LoaderError, match="missing a header"):
        load_snapshots(csv_path)


@pytest.mark.parametrize(
    "header",
    [
        "date,host,used_gb,total_gb",
        "host,used_gb,total_gb,inode_pct",
        "date,host,used_gb,inode_pct",
    ],
)
def test_load_snapshots_missing_required_columns_raises_loader_error(
    tmp_path: Path, header: str
) -> None:
    csv_path = _write_csv(tmp_path, "missing_col.csv", f"{header}\n")
    with pytest.raises(LoaderError, match="missing required column"):
        load_snapshots(csv_path)


@pytest.mark.parametrize(
    "header",
    [
        "date,host,used_gb,used_gb,total_gb,inode_pct",
        "date,host, used_gb ,used_gb,total_gb,inode_pct",
        "date,host,used_gb,total_gb,inode_pct,,",
    ],
)
def test_load_snapshots_duplicate_headers_raises_loader_error(
    tmp_path: Path, header: str
) -> None:
    csv_path = _write_csv(tmp_path, "dup_header.csv", f"{header}\n")
    with pytest.raises(LoaderError, match="duplicate column"):
        load_snapshots(csv_path)


# ---------------------------------------------------------------------------
# 5. Extra CSV values
# ---------------------------------------------------------------------------


def test_load_snapshots_skips_row_with_extra_values_and_warns(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "extra_values.csv",
        (
            f"{HEADER}\n"
            "2026-09-01,h1,100,500,40.0,unexpected_extra\n"
            "2026-09-02,h1,120,500,42.0\n"
        ),
    )
    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    assert "line 2: unexpected extra CSV field(s); skipping" in warnings.getvalue()
    assert grouped == {
        "h1": [DiskSnapshot(datetime.date(2026, 9, 2), "h1", 120.0, 500.0, 42.0)]
    }


# ---------------------------------------------------------------------------
# 6. Empty CSV with valid headers
# ---------------------------------------------------------------------------


def test_load_snapshots_headers_only_returns_empty_dict(tmp_path: Path) -> None:
    csv_path = _write_csv(tmp_path, "header_only.csv", f"{HEADER}\n\n")
    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    assert grouped == {}
    assert warnings.getvalue() == ""


# ---------------------------------------------------------------------------
# 7. Malformed CSV and missing CSV files
# ---------------------------------------------------------------------------


def test_load_snapshots_missing_file_raises_loader_error(tmp_path: Path) -> None:
    with pytest.raises(LoaderError, match="Unable to read CSV file"):
        load_snapshots(tmp_path / "does_not_exist.csv")


def test_load_snapshots_malformed_csv_quoting_raises_loader_error(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "malformed.csv",
        f'{HEADER}\n2026-09-01,"unclosed_quote,100,500,40.0\n',
    )
    with pytest.raises(LoaderError, match="Malformed CSV"):
        load_snapshots(csv_path)


def test_load_snapshots_invalid_utf8_raises_loader_error(tmp_path: Path) -> None:
    csv_path = tmp_path / "bad_encoding.csv"
    csv_path.write_bytes(b"\xff\xfe\x00\x00")
    with pytest.raises(LoaderError, match="Unable to decode CSV file"):
        load_snapshots(csv_path)


# ---------------------------------------------------------------------------
# 8. Valid JSON rules for all four rule types
# ---------------------------------------------------------------------------


def test_load_rules_all_four_types(tmp_path: Path) -> None:
    payload = [
        {
            "id": "1",
            "host": "db-prod-01",
            "type": "utilization_pct",
            "threshold_pct": 85,
            "hysteresis_pct": 3,
        },
        {
            "id": 2,
            "host": "app-node-02",
            "type": "daily_growth_gb",
            "min_delta_gb": 40.5,
            "streak_days": 2,
        },
        {
            "id": " 3 ",
            "host": "db-prod-01",
            "type": "days_to_full",
            "lookback_days": 4,
            "max_days_left": 5,
        },
        {
            "id": "4",
            "host": "app-node-02",
            "type": "inode_divergence",
            "min_gap_pct": 25,
        },
    ]
    json_path = _write_json(tmp_path, "rules.json", json.dumps(payload))

    rules = load_rules(json_path)

    assert rules == [
        UtilizationRule(id="1", host="db-prod-01", threshold_pct=85.0, hysteresis_pct=3.0),
        DailyGrowthRule(id="2", host="app-node-02", min_delta_gb=40.5, streak_days=2),
        DaysToFullRule(id="3", host="db-prod-01", lookback_days=4, max_days_left=5.0),
        InodeDivergenceRule(id="4", host="app-node-02", min_gap_pct=25.0),
    ]


# ---------------------------------------------------------------------------
# 9. Invalid JSON, duplicate keys, duplicate IDs, unknown types, invalid params
# ---------------------------------------------------------------------------


def test_load_rules_missing_file_raises_loader_error(tmp_path: Path) -> None:
    with pytest.raises(LoaderError, match="Unable to read rules file"):
        load_rules(tmp_path / "missing.json")


def test_load_rules_invalid_json_raises_loader_error(tmp_path: Path) -> None:
    json_path = _write_json(tmp_path, "bad.json", "[{invalid json}]")
    with pytest.raises(LoaderError, match="Invalid JSON"):
        load_rules(json_path)


@pytest.mark.parametrize("raw_json", ['{"id": "1"}', '"not-a-list"', "123", "null"])
def test_load_rules_non_array_root_raises_loader_error(
    tmp_path: Path, raw_json: str
) -> None:
    json_path = _write_json(tmp_path, "non_list.json", raw_json)
    with pytest.raises(LoaderError, match="must contain a JSON array"):
        load_rules(json_path)


def test_load_rules_duplicate_json_key_raises_loader_error(tmp_path: Path) -> None:
    raw_json = (
        '[{"id": "1", "host": "h1", "type": "inode_divergence", '
        '"min_gap_pct": 20, "min_gap_pct": 25}]'
    )
    json_path = _write_json(tmp_path, "dup_key.json", raw_json)
    with pytest.raises(LoaderError, match="Duplicate JSON key 'min_gap_pct'"):
        load_rules(json_path)


def test_load_rules_duplicate_rule_ids_raises_loader_error(tmp_path: Path) -> None:
    payload = [
        {"id": "1", "host": "h1", "type": "inode_divergence", "min_gap_pct": 25},
        {"id": 1, "host": "h2", "type": "inode_divergence", "min_gap_pct": 30},
    ]
    json_path = _write_json(tmp_path, "dup_ids.json", json.dumps(payload))
    with pytest.raises(LoaderError, match="Duplicate rule id '1'"):
        load_rules(json_path)


def test_load_rules_unknown_type_raises_loader_error(tmp_path: Path) -> None:
    payload = [{"id": "1", "host": "h1", "type": "cpu_load", "threshold": 90}]
    json_path = _write_json(tmp_path, "unknown_type.json", json.dumps(payload))
    with pytest.raises(LoaderError, match="unknown type 'cpu_load'"):
        load_rules(json_path)


@pytest.mark.parametrize(
    "bad_rule",
    [
        "not-an-object",
        {"host": "h1", "type": "inode_divergence", "min_gap_pct": 25},           # missing id
        {"id": "", "host": "h1", "type": "inode_divergence", "min_gap_pct": 25}, # empty id
        {"id": True, "host": "h1", "type": "inode_divergence", "min_gap_pct": 25},
        {"id": "1", "type": "inode_divergence", "min_gap_pct": 25},              # missing host
        {"id": "1", "host": "   ", "type": "inode_divergence", "min_gap_pct": 25},
        {"id": "1", "host": "h1"},                                               # missing type
        {"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": -1, "hysteresis_pct": 3},
        {"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": 101, "hysteresis_pct": 3},
        {"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": 85, "hysteresis_pct": -1},
        {"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": 10, "hysteresis_pct": 15},
        {"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": True, "hysteresis_pct": 3},
        {"id": "1", "host": "h1", "type": "daily_growth_gb", "min_delta_gb": -5, "streak_days": 2},
        {"id": "1", "host": "h1", "type": "daily_growth_gb", "min_delta_gb": 40, "streak_days": 0},
        {"id": "1", "host": "h1", "type": "daily_growth_gb", "min_delta_gb": 40, "streak_days": 2.5},
        {"id": "1", "host": "h1", "type": "daily_growth_gb", "min_delta_gb": 40, "streak_days": True},
        {"id": "1", "host": "h1", "type": "days_to_full", "lookback_days": 0, "max_days_left": 5},
        {"id": "1", "host": "h1", "type": "days_to_full", "lookback_days": 4, "max_days_left": -0.5},
        {"id": "1", "host": "h1", "type": "inode_divergence", "min_gap_pct": -1},
        {"id": "1", "host": "h1", "type": "inode_divergence", "min_gap_pct": 101},
        {"id": "1", "host": "h1", "type": "inode_divergence", "min_gap_pct": "25"},
    ],
)
def test_load_rules_invalid_rule_or_parameters_raises_loader_error(
    tmp_path: Path, bad_rule: object
) -> None:
    json_path = _write_json(tmp_path, "invalid_rule.json", json.dumps([bad_rule]))
    with pytest.raises(LoaderError):
        load_rules(json_path)


def test_load_rules_non_finite_json_number_raises_loader_error(tmp_path: Path) -> None:
    raw_json = '[{"id": "1", "host": "h1", "type": "inode_divergence", "min_gap_pct": NaN}]'
    json_path = _write_json(tmp_path, "nan_rule.json", raw_json)
    with pytest.raises(LoaderError, match="must be finite"):
        load_rules(json_path)


# ---------------------------------------------------------------------------
# 10. Empty rules array
# ---------------------------------------------------------------------------


def test_load_rules_empty_array_returns_empty_list(tmp_path: Path) -> None:
    json_path = _write_json(tmp_path, "empty_rules.json", "[]")
    assert load_rules(json_path) == []


def test_load_rules_allows_hysteresis_equal_to_threshold(tmp_path: Path) -> None:
    json_path = _write_json(
        tmp_path,
        "equal_hyst.json",
        json.dumps([{"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": 50, "hysteresis_pct": 50}]),
    )
    assert load_rules(json_path) == [
        UtilizationRule(id="1", host="h1", threshold_pct=50.0, hysteresis_pct=50.0)
    ]


def test_load_snapshots_boundary_values_and_whitespace_host_dedup(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "boundaries.csv",
        (
            f"{HEADER}\n"
            "2026-09-01, h1 ,0,500,0.0\n"
            "2026-09-01,h1,50,500,100.0\n"
        ),
    )
    warnings = io.StringIO()
    grouped = load_snapshots(csv_path, warn_stream=warnings)

    assert "duplicate record for host 'h1' on 2026-09-01" in warnings.getvalue()
    assert grouped == {
        "h1": [DiskSnapshot(datetime.date(2026, 9, 1), "h1", 50.0, 500.0, 100.0)]
    }
