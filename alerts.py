"""CLI entry point for the Server Disk Capacity Monitor."""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from monitor.formatter import format_alerts
from monitor.loader import LoaderError, load_rules, load_snapshots
from monitor.rules import evaluate_rules


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evaluate daily server disk and inode capacity rules.",
    )
    parser.add_argument("disk_usage_csv", help="Path to the daily disk usage CSV file.")
    parser.add_argument("rules_json", help="Path to the JSON alert rules configuration file.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the capacity monitor CLI and return a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        snapshots = load_snapshots(args.disk_usage_csv)
        rules = load_rules(args.rules_json)
        alerts = evaluate_rules(snapshots, rules)
        lines = format_alerts(alerts)
    except (LoaderError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
