"""End-to-end CLI tests for alerts.py using subprocess."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALERTS_SCRIPT = PROJECT_ROOT / "alerts.py"
EXAMPLES_CSV = PROJECT_ROOT / "examples" / "disk_usage.csv"
EXAMPLES_RULES = PROJECT_ROOT / "examples" / "rules.json"


def _run_cli(
    *args: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ALERTS_SCRIPT), *args],
        cwd=str(cwd or PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_examples_outputs_expected_alerts_cleanly(tmp_path: Path) -> None:
    # Run from tmp_path to verify paths work regardless of current working directory.
    result = _run_cli(str(EXAMPLES_CSV), str(EXAMPLES_RULES), cwd=tmp_path)

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "2026-09-03 1 db-prod-01 utilization_pct >= 85%",
        "2026-09-05 2 app-node-02 daily_growth_gb >= 40GB (2d)",
        "2026-09-06 3 db-prod-01 days_to_full <= 5d (4d)",
        "2026-09-08 4 app-node-02 inode_divergence >= 25%",
    ]


def test_cli_valid_inputs_no_alerts_prints_nothing_and_exits_zero(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "healthy.csv"
    csv_path.write_text(
        "date,host,used_gb,total_gb,inode_pct\n"
        "2026-09-01,db-prod-01,200,1000,25.0\n"
        "2026-09-02,db-prod-01,210,1000,26.0\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "host": "db-prod-01",
                    "type": "utilization_pct",
                    "threshold_pct": 85,
                    "hysteresis_pct": 3,
                }
            ]
        ),
        encoding="utf-8",
    )

    result = _run_cli(str(csv_path), str(rules_path), cwd=tmp_path)

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_cli_missing_csv_file_fails_with_stderr(tmp_path: Path) -> None:
    rules_path = tmp_path / "rules.json"
    rules_path.write_text("[]", encoding="utf-8")

    result = _run_cli(str(tmp_path / "missing.csv"), str(rules_path), cwd=tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "Unable to read CSV file" in result.stderr


def test_cli_missing_json_file_fails_with_stderr(tmp_path: Path) -> None:
    csv_path = tmp_path / "usage.csv"
    csv_path.write_text("date,host,used_gb,total_gb,inode_pct\n", encoding="utf-8")

    result = _run_cli(str(csv_path), str(tmp_path / "missing.json"), cwd=tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "Unable to read rules file" in result.stderr


def test_cli_invalid_csv_structure_fails_with_stderr(tmp_path: Path) -> None:
    csv_path = tmp_path / "bad_header.csv"
    csv_path.write_text(
        "date,host,used_gb,total_gb\n2026-09-01,h1,100,500\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text("[]", encoding="utf-8")

    result = _run_cli(str(csv_path), str(rules_path), cwd=tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "missing required column(s): inode_pct" in result.stderr


def test_cli_invalid_json_fails_with_stderr(tmp_path: Path) -> None:
    csv_path = tmp_path / "usage.csv"
    csv_path.write_text("date,host,used_gb,total_gb,inode_pct\n", encoding="utf-8")
    rules_path = tmp_path / "bad.json"
    rules_path.write_text("[{bad json}]", encoding="utf-8")

    result = _run_cli(str(csv_path), str(rules_path), cwd=tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "Invalid JSON" in result.stderr


@pytest.mark.parametrize(
    "args",
    [
        (),
        (str(EXAMPLES_CSV),),
        (str(EXAMPLES_CSV), str(EXAMPLES_RULES), "extra_arg"),
    ],
)
def test_cli_wrong_positional_arguments_rejected_by_argparse(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    result = _run_cli(*args, cwd=tmp_path)

    assert result.returncode == 2
    assert result.stdout == ""
    assert "usage:" in result.stderr


def test_cli_separates_row_warnings_on_stderr_from_alerts_on_stdout(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "mixed.csv"
    csv_path.write_text(
        "date,host,used_gb,total_gb,inode_pct\n"
        "2026-09-01,h1,100,0,50.0\n"
        "2026-09-02,h1,900,1000,60.0\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "host": "h1",
                    "type": "utilization_pct",
                    "threshold_pct": 85,
                    "hysteresis_pct": 3,
                }
            ]
        ),
        encoding="utf-8",
    )

    result = _run_cli(str(csv_path), str(rules_path), cwd=tmp_path)

    assert result.returncode == 0
    assert result.stdout.splitlines() == ["2026-09-02 1 h1 utilization_pct >= 85%"]
    assert "Warning: line 2:" in result.stderr


def test_cli_invalid_rule_schema_fails_with_stderr(tmp_path: Path) -> None:
    csv_path = tmp_path / "usage.csv"
    csv_path.write_text("date,host,used_gb,total_gb,inode_pct\n", encoding="utf-8")
    rules_path = tmp_path / "bad_rule.json"
    rules_path.write_text(
        json.dumps([{"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": 10, "hysteresis_pct": 20}]),
        encoding="utf-8",
    )

    result = _run_cli(str(csv_path), str(rules_path), cwd=tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "hysteresis_pct" in result.stderr


def test_cli_unsorted_and_duplicate_csv_warns_and_outputs_deduped_alerts(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "dup_unsorted.csv"
    csv_path.write_text(
        "date,host,used_gb,total_gb,inode_pct\n"
        "2026-09-02,h1,900,1000,60.0\n"
        "2026-09-01,h1,900,1000,60.0\n"
        "2026-09-01,h1,500,1000,50.0\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps([{"id": "1", "host": "h1", "type": "utilization_pct", "threshold_pct": 85, "hysteresis_pct": 3}]),
        encoding="utf-8",
    )

    result = _run_cli(str(csv_path), str(rules_path), cwd=tmp_path)

    assert result.returncode == 0
    assert "duplicate record for host 'h1' on 2026-09-01" in result.stderr
    assert result.stdout.splitlines() == ["2026-09-02 1 h1 utilization_pct >= 85%"]
