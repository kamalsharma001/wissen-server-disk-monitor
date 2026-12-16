"""Tests for alert sorting and formatting in monitor.formatter."""

from __future__ import annotations

import datetime

import pytest

from monitor.formatter import format_alert, format_alerts, sort_alerts
from monitor.models import Alert


def test_format_alerts_exact_output_for_all_four_types() -> None:
    alerts = [
        Alert(datetime.date(2026, 9, 3), "1", "db-prod-01", "utilization_pct", 85.0),
        Alert(
            datetime.date(2026, 9, 5),
            "2",
            "app-node-02",
            "daily_growth_gb",
            40.0,
            context_days=2,
        ),
        Alert(
            datetime.date(2026, 9, 6),
            "3",
            "db-prod-01",
            "days_to_full",
            5.0,
            context_days=4,
        ),
        Alert(datetime.date(2026, 9, 8), "4", "app-node-02", "inode_divergence", 25.0),
    ]

    assert format_alerts(alerts) == [
        "2026-09-03 1 db-prod-01 utilization_pct >= 85%",
        "2026-09-05 2 app-node-02 daily_growth_gb >= 40GB (2d)",
        "2026-09-06 3 db-prod-01 days_to_full <= 5d (4d)",
        "2026-09-08 4 app-node-02 inode_divergence >= 25%",
    ]


def test_format_alerts_sorts_by_date_ascending() -> None:
    alerts = [
        Alert(datetime.date(2026, 9, 8), "1", "h1", "utilization_pct", 85.0),
        Alert(datetime.date(2026, 9, 1), "4", "h1", "inode_divergence", 25.0),
        Alert(datetime.date(2026, 9, 3), "2", "h1", "daily_growth_gb", 40.0, context_days=2),
    ]

    assert format_alerts(alerts) == [
        "2026-09-01 4 h1 inode_divergence >= 25%",
        "2026-09-03 2 h1 daily_growth_gb >= 40GB (2d)",
        "2026-09-08 1 h1 utilization_pct >= 85%",
    ]


def test_format_alerts_numeric_rule_id_ordering_and_non_numeric_after() -> None:
    same_date = datetime.date(2026, 9, 5)
    alerts = [
        Alert(same_date, "z-rule", "h1", "utilization_pct", 80.0),
        Alert(same_date, "10", "h1", "utilization_pct", 80.0),
        Alert(same_date, "alpha", "h1", "utilization_pct", 80.0),
        Alert(same_date, "2", "h1", "utilization_pct", 80.0),
        Alert(same_date, "1", "h1", "utilization_pct", 80.0),
        Alert(same_date, "beta", "h1", "utilization_pct", 80.0),
    ]

    assert format_alerts(alerts) == [
        "2026-09-05 1 h1 utilization_pct >= 80%",
        "2026-09-05 2 h1 utilization_pct >= 80%",
        "2026-09-05 10 h1 utilization_pct >= 80%",
        "2026-09-05 alpha h1 utilization_pct >= 80%",
        "2026-09-05 beta h1 utilization_pct >= 80%",
        "2026-09-05 z-rule h1 utilization_pct >= 80%",
    ]


def test_sort_alerts_deterministic_tie_breakers_for_matching_dates_and_ids() -> None:
    same_date = datetime.date(2026, 9, 5)
    alerts = [
        Alert(same_date, "2", "web-02", "utilization_pct", 80.0),
        Alert(same_date, "2", "app-01", "utilization_pct", 80.0),
        Alert(same_date, "02", "zeta-01", "utilization_pct", 80.0),
    ]

    assert sort_alerts(alerts) == [
        Alert(same_date, "02", "zeta-01", "utilization_pct", 80.0),
        Alert(same_date, "2", "app-01", "utilization_pct", 80.0),
        Alert(same_date, "2", "web-02", "utilization_pct", 80.0),
    ]


@pytest.mark.parametrize(
    ("rule_type", "threshold", "context_days", "expected"),
    [
        ("utilization_pct", 85.0, None, "2026-09-01 1 h1 utilization_pct >= 85%"),
        ("utilization_pct", 85.5, None, "2026-09-01 1 h1 utilization_pct >= 85.5%"),
        ("daily_growth_gb", 1000000.0, 2, "2026-09-01 1 h1 daily_growth_gb >= 1000000GB (2d)"),
        ("daily_growth_gb", 1000000.25, 2, "2026-09-01 1 h1 daily_growth_gb >= 1000000.25GB (2d)"),
        ("daily_growth_gb", 1e-5, 2, "2026-09-01 1 h1 daily_growth_gb >= 0.00001GB (2d)"),
        ("days_to_full", 5.0, 4, "2026-09-01 1 h1 days_to_full <= 5d (4d)"),
        ("days_to_full", 0.5, 0, "2026-09-01 1 h1 days_to_full <= 0.5d (0d)"),
        ("inode_divergence", 25.0, None, "2026-09-01 1 h1 inode_divergence >= 25%"),
        ("inode_divergence", 12.75, None, "2026-09-01 1 h1 inode_divergence >= 12.75%"),
    ],
)
def test_format_alert_number_formatting_without_scientific_notation(
    rule_type: str,
    threshold: float,
    context_days: int | None,
    expected: str,
) -> None:
    alert = Alert(
        date=datetime.date(2026, 9, 1),
        rule_id="1",
        host="h1",
        rule_type=rule_type,
        threshold=threshold,
        context_days=context_days,
    )
    assert format_alert(alert) == expected


def test_format_alerts_empty_list() -> None:
    assert format_alerts([]) == []


@pytest.mark.parametrize("rule_type", ["daily_growth_gb", "days_to_full"])
def test_format_alert_missing_context_days_raises_value_error(rule_type: str) -> None:
    alert = Alert(
        date=datetime.date(2026, 9, 1),
        rule_id="1",
        host="h1",
        rule_type=rule_type,
        threshold=10.0,
        context_days=None,
    )
    with pytest.raises(ValueError, match="requires context_days"):
        format_alert(alert)


def test_format_alert_unsupported_rule_type_raises_value_error() -> None:
    alert = Alert(
        date=datetime.date(2026, 9, 1),
        rule_id="1",
        host="h1",
        rule_type="unknown_rule",
        threshold=10.0,
    )
    with pytest.raises(ValueError, match="Unsupported alert rule_type"):
        format_alert(alert)
