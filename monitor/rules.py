"""Rule evaluation engine for daily disk and inode usage snapshots."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Callable, Dict, List, Mapping, Sequence, Type

from monitor.models import (
    Alert,
    DailyGrowthRule,
    DaysToFullRule,
    DiskSnapshot,
    InodeDivergenceRule,
    Rule,
    UtilizationRule,
)


def _evaluate_utilization(
    rule: UtilizationRule,
    snapshots: Sequence[DiskSnapshot],
) -> List[Alert]:
    """Evaluate utilization_pct rule with hysteresis suppression."""
    alerts: List[Alert] = []
    active = False
    rearm_below = float(Decimal(str(rule.threshold_pct)) - Decimal(str(rule.hysteresis_pct)))

    for snap in snapshots:
        util = snap.disk_util_pct
        if not active:
            if util >= rule.threshold_pct:
                alerts.append(
                    Alert(
                        date=snap.date,
                        rule_id=rule.id,
                        host=rule.host,
                        rule_type=rule.type,
                        threshold=rule.threshold_pct,
                    )
                )
                active = True
        elif util < rearm_below:
            # Re-arm only after utilization drops strictly below threshold - hysteresis.
            active = False

    return alerts


def _evaluate_daily_growth(
    rule: DailyGrowthRule,
    snapshots: Sequence[DiskSnapshot],
) -> List[Alert]:
    """Evaluate daily_growth_gb rule requiring consecutive calendar days."""
    if len(snapshots) < 2:
        return []

    alerts: List[Alert] = []
    streak = 0
    active = False

    for idx in range(1, len(snapshots)):
        prev = snapshots[idx - 1]
        curr = snapshots[idx]
        elapsed_days = (curr.date - prev.date).days
        daily_delta = curr.used_gb - prev.used_gb

        # Require an actual 1-day calendar step; gaps or low growth reset the streak.
        if elapsed_days == 1 and daily_delta >= rule.min_delta_gb:
            streak += 1
        else:
            streak = 0
            active = False

        if not active and streak >= rule.streak_days:
            alerts.append(
                Alert(
                    date=curr.date,
                    rule_id=rule.id,
                    host=rule.host,
                    rule_type=rule.type,
                    threshold=rule.min_delta_gb,
                    context_days=rule.streak_days,
                )
            )
            active = True

    return alerts


def _evaluate_days_to_full(
    rule: DaysToFullRule,
    snapshots: Sequence[DiskSnapshot],
) -> List[Alert]:
    """Evaluate days_to_full rule using net growth over full lookback_days transitions."""
    if len(snapshots) <= rule.lookback_days:
        return []

    alerts: List[Alert] = []
    was_active = False

    for idx in range(rule.lookback_days, len(snapshots)):
        window_start = snapshots[idx - rule.lookback_days]
        curr = snapshots[idx]
        elapsed_days = (curr.date - window_start.date).days

        condition_met = False
        displayed_days = 0

        if elapsed_days > 0:
            avg_daily_growth = (curr.used_gb - window_start.used_gb) / elapsed_days
            if avg_daily_growth > 0:
                days_left = curr.remaining_gb / avg_daily_growth
                if days_left <= rule.max_days_left:
                    condition_met = True
                    # Clamp at 0 so already-overfilled disks (used_gb > total_gb) display 0d.
                    displayed_days = max(0, math.floor(days_left))

        # Episode-based: fire when entering danger zone, re-arm after recovery.
        if condition_met and not was_active:
            alerts.append(
                Alert(
                    date=curr.date,
                    rule_id=rule.id,
                    host=rule.host,
                    rule_type=rule.type,
                    threshold=rule.max_days_left,
                    context_days=displayed_days,
                )
            )
        was_active = condition_met

    return alerts


def _evaluate_inode_divergence(
    rule: InodeDivergenceRule,
    snapshots: Sequence[DiskSnapshot],
) -> List[Alert]:
    """Evaluate inode_divergence rule across consecutive observed snapshots."""
    if len(snapshots) < 2:
        return []

    alerts: List[Alert] = []
    for idx in range(1, len(snapshots)):
        prev_gap = snapshots[idx - 1].inode_gap_pct
        curr = snapshots[idx]
        curr_gap = curr.inode_gap_pct

        if prev_gap < rule.min_gap_pct <= curr_gap:
            alerts.append(
                Alert(
                    date=curr.date,
                    rule_id=rule.id,
                    host=rule.host,
                    rule_type=rule.type,
                    threshold=rule.min_gap_pct,
                )
            )

    return alerts


_Evaluator = Callable[[Rule, Sequence[DiskSnapshot]], List[Alert]]

_EVALUATORS: Dict[Type[Rule], _Evaluator] = {
    UtilizationRule: _evaluate_utilization,       # type: ignore[dict-item]
    DailyGrowthRule: _evaluate_daily_growth,       # type: ignore[dict-item]
    DaysToFullRule: _evaluate_days_to_full,        # type: ignore[dict-item]
    InodeDivergenceRule: _evaluate_inode_divergence,  # type: ignore[dict-item]
}


def evaluate_rules(
    snapshots_by_host: Mapping[str, Sequence[DiskSnapshot]],
    rules: Sequence[Rule],
) -> List[Alert]:
    """Evaluate all configured rules against chronologically ordered host snapshots."""
    sorted_by_host: Dict[str, List[DiskSnapshot]] = {
        host: sorted(snaps, key=lambda snap: snap.date)
        for host, snaps in snapshots_by_host.items()
    }

    alerts: List[Alert] = []
    for rule in rules:
        host_snapshots = sorted_by_host.get(rule.host)
        if not host_snapshots:
            continue

        evaluator = _EVALUATORS.get(type(rule))
        if evaluator is None:
            raise TypeError(f"Unsupported rule type: {type(rule).__name__}")

        alerts.extend(evaluator(rule, host_snapshots))

    return alerts
