"""Sorting and formatting for generated capacity alerts."""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Callable, Dict, Iterable, List, Tuple

from monitor.models import Alert


def _format_number(value: float) -> str:
    """Format a number cleanly without trailing .0 or scientific notation."""
    num = float(value)
    if num.is_integer():
        return str(int(num))
    return format(Decimal(str(num)).normalize(), "f")


def _alert_sort_key(alert: Alert) -> Tuple[datetime.date, int, int, str, str]:
    """Sort by date, numeric rule IDs first, non-numeric IDs lexicographically, then host."""
    rule_id = alert.rule_id
    if rule_id.isascii() and rule_id.isdigit():
        return (alert.date, 0, int(rule_id), rule_id, alert.host)
    return (alert.date, 1, 0, rule_id, alert.host)


def sort_alerts(alerts: Iterable[Alert]) -> List[Alert]:
    """Return alerts sorted by date ascending, rule ID, and host."""
    return sorted(alerts, key=_alert_sort_key)


def _format_utilization(alert: Alert, threshold: str) -> str:
    return f"utilization_pct >= {threshold}%"


def _format_daily_growth(alert: Alert, threshold: str) -> str:
    if alert.context_days is None:
        raise ValueError("daily_growth_gb alert requires context_days")
    return f"daily_growth_gb >= {threshold}GB ({alert.context_days}d)"


def _format_days_to_full(alert: Alert, threshold: str) -> str:
    if alert.context_days is None:
        raise ValueError("days_to_full alert requires context_days")
    return f"days_to_full <= {threshold}d ({alert.context_days}d)"


def _format_inode_divergence(alert: Alert, threshold: str) -> str:
    return f"inode_divergence >= {threshold}%"


_DetailFormatter = Callable[[Alert, str], str]

_DETAIL_FORMATTERS: Dict[str, _DetailFormatter] = {
    "utilization_pct": _format_utilization,
    "daily_growth_gb": _format_daily_growth,
    "days_to_full": _format_days_to_full,
    "inode_divergence": _format_inode_divergence,
}


def format_alert(alert: Alert) -> str:
    """Format a single Alert into its CLI output line."""
    detail_formatter = _DETAIL_FORMATTERS.get(alert.rule_type)
    if detail_formatter is None:
        raise ValueError(f"Unsupported alert rule_type: '{alert.rule_type}'")

    threshold = _format_number(alert.threshold)
    detail = detail_formatter(alert, threshold)
    return f"{alert.date.isoformat()} {alert.rule_id} {alert.host} {detail}"


def format_alerts(alerts: Iterable[Alert]) -> List[str]:
    """Sort alerts and format them into output lines."""
    ordered = sort_alerts(alerts)
    if not ordered:
        return []
    return [format_alert(alert) for alert in ordered]
