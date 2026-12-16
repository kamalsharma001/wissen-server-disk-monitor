"""Tests for rule evaluation logic in monitor.rules."""

from __future__ import annotations

import datetime
from typing import List

from monitor.models import (
    Alert,
    DailyGrowthRule,
    DaysToFullRule,
    DiskSnapshot,
    InodeDivergenceRule,
    UtilizationRule,
)
from monitor.rules import evaluate_rules


def _snap(
    day: int,
    used_gb: float,
    total_gb: float = 1000.0,
    inode_pct: float = 50.0,
    host: str = "h1",
) -> DiskSnapshot:
    return DiskSnapshot(
        date=datetime.date(2026, 9, day),
        host=host,
        used_gb=used_gb,
        total_gb=total_gb,
        inode_pct=inode_pct,
    )


# ---------------------------------------------------------------------------
# 1. utilization_pct
# ---------------------------------------------------------------------------


def test_utilization_initial_trigger_hysteresis_and_rearm_boundaries() -> None:
    rule = UtilizationRule(id="1", host="h1", threshold_pct=85.0, hysteresis_pct=3.0)
    # Re-arm requires strictly below 85 - 3 = 82.0%.
    snapshots: List[DiskSnapshot] = [
        _snap(1, 849.0),  # 84.9% -> below threshold
        _snap(2, 850.0),  # 85.0% -> exact trigger boundary (FIRES)
        _snap(3, 910.0),  # 91.0% -> remains active
        _snap(4, 830.0),  # 83.0% -> inside hysteresis band, stays active
        _snap(5, 820.0),  # 82.0% -> exact re-arm boundary (NOT strictly below, stays active)
        _snap(6, 860.0),  # 86.0% -> still active from day 2, does not re-fire
        _snap(7, 819.0),  # 81.9% -> strictly below 82.0%, re-arms
        _snap(8, 855.0),  # 85.5% -> subsequent trigger (FIRES)
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(
            date=datetime.date(2026, 9, 2),
            rule_id="1",
            host="h1",
            rule_type="utilization_pct",
            threshold=85.0,
        ),
        Alert(
            date=datetime.date(2026, 9, 8),
            rule_id="1",
            host="h1",
            rule_type="utilization_pct",
            threshold=85.0,
        ),
    ]


def test_utilization_can_fire_on_first_day_and_with_zero_hysteresis() -> None:
    rule = UtilizationRule(id="u0", host="h1", threshold_pct=80.0, hysteresis_pct=0.0)
    snapshots = [
        _snap(1, 800.0),  # 80.0% -> fires on Day 1
        _snap(2, 799.0),  # 79.9% -> strictly below 80.0%, re-arms
        _snap(3, 1050.0), # 105.0% (used_gb > total_gb) -> re-fires
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(datetime.date(2026, 9, 1), "u0", "h1", "utilization_pct", 80.0),
        Alert(datetime.date(2026, 9, 3), "u0", "h1", "utilization_pct", 80.0),
    ]


# ---------------------------------------------------------------------------
# 2. daily_growth_gb
# ---------------------------------------------------------------------------


def test_daily_growth_threshold_streak_and_retrigger() -> None:
    rule = DailyGrowthRule(id="2", host="h1", min_delta_gb=40.0, streak_days=2)
    snapshots = [
        _snap(1, 100.0),
        _snap(2, 139.9),  # +39.9 -> below threshold (streak=0)
        _snap(3, 179.9),  # +40.0 -> exact boundary (streak=1, insufficient)
        _snap(4, 219.9),  # +40.0 -> streak=2 (FIRES)
        _snap(5, 270.0),  # +50.1 -> streak=3 (already active, no re-fire)
        _snap(6, 300.0),  # +30.0 -> below threshold (breaks streak)
        _snap(7, 345.0),  # +45.0 -> streak=1
        _snap(8, 385.0),  # +40.0 -> streak=2 (RE-FIRES)
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(
            date=datetime.date(2026, 9, 4),
            rule_id="2",
            host="h1",
            rule_type="daily_growth_gb",
            threshold=40.0,
            context_days=2,
        ),
        Alert(
            date=datetime.date(2026, 9, 8),
            rule_id="2",
            host="h1",
            rule_type="daily_growth_gb",
            threshold=40.0,
            context_days=2,
        ),
    ]


def test_daily_growth_calendar_gap_breaks_streak_and_insufficient_history() -> None:
    rule = DailyGrowthRule(id="2", host="h1", min_delta_gb=40.0, streak_days=2)

    # Single snapshot cannot trigger
    assert evaluate_rules({"h1": [_snap(1, 100.0)]}, [rule]) == []

    snapshots = [
        _snap(1, 100.0),
        _snap(2, 150.0),  # +50 in 1 day -> streak=1
        # Day 3 missing -> 2-day calendar jump breaks streak even though delta is +100
        _snap(4, 250.0),  # delta_days=2 -> streak resets to 0
        _snap(5, 295.0),  # +45 in 1 day -> streak=1 (must not combine with day 2)
        _snap(6, 340.0),  # +45 in 1 day -> streak=2 (FIRES)
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(
            date=datetime.date(2026, 9, 6),
            rule_id="2",
            host="h1",
            rule_type="daily_growth_gb",
            threshold=40.0,
            context_days=2,
        )
    ]


# ---------------------------------------------------------------------------
# 3. days_to_full
# ---------------------------------------------------------------------------


def test_days_to_full_requires_full_lookback_window() -> None:
    rule = DaysToFullRule(id="3", host="h1", lookback_days=4, max_days_left=5.0)
    # 4 snapshots = only 3 transitions (< lookback_days=4), even though remaining=100, rate=100 -> 1d
    snapshots = [
        _snap(1, 600.0),
        _snap(2, 700.0),
        _snap(3, 800.0),
        _snap(4, 900.0),
    ]

    assert evaluate_rules({"h1": snapshots}, [rule]) == []


def test_days_to_full_fractional_floor_exact_boundary_and_recovery() -> None:
    rule = DaysToFullRule(id="3", host="h1", lookback_days=2, max_days_left=5.0)
    snapshots = [
        _snap(1, 700.0),
        _snap(2, 720.0),
        # Day 3: window [1..3], +50/2 = 25 GB/day; remaining=250 -> 10.0d (> 5.0)
        _snap(3, 750.0),
        # Day 4: window [2..4], +100/2 = 50 GB/day; remaining=180 -> 3.6d -> displays 3d (FIRES)
        _snap(4, 820.0),
        # Day 5: window [3..5], +100/2 = 50 GB/day; remaining=150 -> 3.0d (still active)
        _snap(5, 850.0),
        # Day 6: cleanup! window [4..6], -220/2 = -110 GB/day (negative growth -> recovers)
        _snap(6, 600.0),
        # Day 7: window [5..7], -250/2 = -125 GB/day (still negative)
        _snap(7, 600.0),
        # Day 8: window [6..8], +100/2 = 50 GB/day; remaining=300 -> 6.0d (> 5.0)
        _snap(8, 700.0),
        # Day 9: window [7..9], +160/2 = 80 GB/day; remaining=240 -> 3.0d (RE-FIRES)
        # Check exact boundary separately below; here let's test 240/80=3.0 and exact 5.0 next
        _snap(9, 760.0),
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(
            date=datetime.date(2026, 9, 4),
            rule_id="3",
            host="h1",
            rule_type="days_to_full",
            threshold=5.0,
            context_days=3,
        ),
        Alert(
            date=datetime.date(2026, 9, 9),
            rule_id="3",
            host="h1",
            rule_type="days_to_full",
            threshold=5.0,
            context_days=3,
        ),
    ]


def test_days_to_full_zero_growth_exact_boundary_and_fractional_display() -> None:
    rule = DaysToFullRule(id="3", host="h1", lookback_days=2, max_days_left=5.0)
    snapshots = [
        _snap(1, 500.0),
        _snap(2, 500.0),
        _snap(3, 500.0),  # avg growth = 0.0 -> ignored
        _snap(4, 650.0),  # window [2..4]: +150/2=75, rem=350 -> 4.666d <= 5.0 -> floor 4d (FIRES)
        _snap(5, 650.0),  # window [3..5]: +150/2=75, rem=350 -> 4.666d (still active)
        _snap(6, 650.0),  # window [4..6]: +0/2=0 -> recovers (inactive)
        _snap(7, 700.0),  # window [5..7]: +50/2=25, rem=300 -> 12.0d
        _snap(8, 750.0),  # window [6..8]: +100/2=50, rem=250 -> exact 5.0d <= 5.0 -> 5d (RE-FIRES)
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(datetime.date(2026, 9, 4), "3", "h1", "days_to_full", 5.0, context_days=4),
        Alert(datetime.date(2026, 9, 8), "3", "h1", "days_to_full", 5.0, context_days=5),
    ]


def test_days_to_full_missing_dates_uses_net_growth_over_elapsed_days() -> None:
    rule = DaysToFullRule(id="3", host="h1", lookback_days=3, max_days_left=10.0)
    # Using our earlier math check:
    # Sept 1: 700, Sept 2: 760 (1d, +60), Sept 7: 780 (5d, +20), Sept 8: 790 (1d, +10)
    # Net growth = 90 GB over 7 elapsed calendar days => 12.857 GB/day
    # Remaining = 210 GB => 16.33 days (> 10.0, so must NOT fire; naive rate avg would give 8.51d!)
    snapshots = [
        _snap(1, 700.0),
        _snap(2, 760.0),
        _snap(7, 780.0),
        _snap(8, 790.0),
    ]

    assert evaluate_rules({"h1": snapshots}, [rule]) == []


def test_days_to_full_clamps_displayed_days_to_zero_when_overfilled() -> None:
    rule = DaysToFullRule(id="3", host="h1", lookback_days=1, max_days_left=5.0)
    snapshots = [
        _snap(1, 950.0, total_gb=1000.0),
        _snap(2, 1020.0, total_gb=1000.0),  # remaining=-20, growth=70 -> days_left=-0.28 -> 0d
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(datetime.date(2026, 9, 2), "3", "h1", "days_to_full", 5.0, context_days=0)
    ]


# ---------------------------------------------------------------------------
# 4. inode_divergence
# ---------------------------------------------------------------------------


def test_inode_divergence_baseline_crossing_exact_boundary_and_retrigger() -> None:
    rule = InodeDivergenceRule(id="4", host="h1", min_gap_pct=25.0)
    # disk_util_pct = used_gb / 1000 * 100
    snapshots = [
        _snap(1, 200.0, inode_pct=44.9),  # gap = 24.9% (< 25) -> baseline
        _snap(2, 200.0, inode_pct=45.0),  # gap = 25.0% (exact boundary -> FIRES)
        _snap(3, 200.0, inode_pct=50.0),  # gap = 30.0% (remains above, no re-fire)
        _snap(4, 200.0, inode_pct=45.0),  # gap = 25.0% (not strictly below, still active)
        _snap(5, 200.0, inode_pct=52.0),  # gap = 32.0% (prev was 25.0, no re-fire)
        _snap(6, 300.0, inode_pct=54.9),  # gap = 24.9% (strictly below 25 -> re-arms)
        _snap(7, 300.0, inode_pct=56.0),  # gap = 26.0% (RE-FIRES)
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(datetime.date(2026, 9, 2), "4", "h1", "inode_divergence", 25.0),
        Alert(datetime.date(2026, 9, 7), "4", "h1", "inode_divergence", 25.0),
    ]


def test_inode_divergence_does_not_fire_on_first_snapshot_if_already_above() -> None:
    rule = InodeDivergenceRule(id="4", host="h1", min_gap_pct=25.0)
    snapshots = [
        _snap(1, 200.0, inode_pct=60.0),  # gap = 40% on Day 1 -> no prior day below, cannot fire
        _snap(2, 200.0, inode_pct=65.0),  # gap = 45% on Day 2 -> prev was 40%, cannot fire
        _snap(3, 500.0, inode_pct=65.0),  # gap = 15% on Day 3 -> drops below 25%
        _snap(4, 400.0, inode_pct=65.0),  # gap = 25% on Day 4 -> FIRES
    ]

    alerts = evaluate_rules({"h1": snapshots}, [rule])

    assert alerts == [
        Alert(datetime.date(2026, 9, 4), "4", "h1", "inode_divergence", 25.0)
    ]


# ---------------------------------------------------------------------------
# 5. Integration: multi-host, multi-rule, unsorted snapshots, missing hosts
# ---------------------------------------------------------------------------


def test_evaluate_rules_integration_unsorted_multihost_and_missing_hosts() -> None:
    # Unsorted snapshots across two monitored hosts + one unmonitored host
    snapshots_by_host = {
        "db-prod-01": [
            _snap(3, 865.0, 1000.0, 66.5, host="db-prod-01"),
            _snap(1, 740.0, 1000.0, 62.0, host="db-prod-01"),
            _snap(2, 790.0, 1000.0, 64.0, host="db-prod-01"),
        ],
        "app-node-02": [
            _snap(5, 395.0, 500.0, 90.0, host="app-node-02"),  # 79% disk, 90% inode -> gap=11
            _snap(4, 355.0, 500.0, 88.0, host="app-node-02"),  # +40 GB
            _snap(3, 315.0, 500.0, 86.0, host="app-node-02"),  # +5 GB
            _snap(1, 310.0, 500.0, 78.5, host="app-node-02"),
        ],
        "unmonitored-host": [
            _snap(1, 490.0, 500.0, 99.0, host="unmonitored-host"),
        ],
    }

    rules = [
        UtilizationRule(id="1", host="db-prod-01", threshold_pct=85.0, hysteresis_pct=3.0),
        DailyGrowthRule(id="2", host="app-node-02", min_delta_gb=40.0, streak_days=2),
        UtilizationRule(id="9", host="missing-host", threshold_pct=50.0, hysteresis_pct=5.0),
    ]

    alerts = evaluate_rules(snapshots_by_host, rules)

    assert alerts == [
        Alert(datetime.date(2026, 9, 3), "1", "db-prod-01", "utilization_pct", 85.0),
        Alert(
            datetime.date(2026, 9, 5),
            "2",
            "app-node-02",
            "daily_growth_gb",
            40.0,
            context_days=2,
        ),
    ]


def test_utilization_and_inode_exact_float_precision_boundaries() -> None:
    # 57/100 and 0.57/1.0 suffer IEEE-754 drift under (used / total) * 100.
    util_rule = UtilizationRule(id="1", host="h1", threshold_pct=57.0, hysteresis_pct=3.0)
    util_snaps = [
        _snap(1, 57.0, total_gb=100.0),
        _snap(2, 0.54, total_gb=1.0),   # exact 54.0% re-arm boundary (must NOT re-arm)
        _snap(3, 0.57, total_gb=1.0),   # still active from day 1
        _snap(4, 0.539, total_gb=1.0),  # strictly below 54.0% -> re-arms
        _snap(5, 0.57, total_gb=1.0),   # exact 57.0% re-triggers
    ]
    assert evaluate_rules({"h1": util_snaps}, [util_rule]) == [
        Alert(datetime.date(2026, 9, 1), "1", "h1", "utilization_pct", 57.0),
        Alert(datetime.date(2026, 9, 5), "1", "h1", "utilization_pct", 57.0),
    ]

    # 85.2 - 3.1 drifts to 82.10000000000001 in float; exact 82.1% must not re-arm.
    decimal_hyst_rule = UtilizationRule(id="1b", host="h1", threshold_pct=85.2, hysteresis_pct=3.1)
    hyst_snaps = [
        _snap(1, 852.0, total_gb=1000.0),
        _snap(2, 821.0, total_gb=1000.0),
        _snap(3, 860.0, total_gb=1000.0),
    ]
    assert evaluate_rules({"h1": hyst_snaps}, [decimal_hyst_rule]) == [
        Alert(datetime.date(2026, 9, 1), "1b", "h1", "utilization_pct", 85.2),
    ]

    # 53.0 - (28/100*100) and 53.1 - 28.1 both suffer IEEE-754 drift below 25.0.
    inode_rule = InodeDivergenceRule(id="4", host="h1", min_gap_pct=25.0)
    inode_snaps = [
        _snap(1, 20.0, total_gb=100.0, inode_pct=40.0),  # gap=20%
        _snap(2, 28.0, total_gb=100.0, inode_pct=53.0),  # exact 25.0% -> FIRES
        _snap(3, 28.1, total_gb=100.0, inode_pct=53.0),  # gap=24.9% -> re-arms
        _snap(4, 28.1, total_gb=100.0, inode_pct=53.1),  # exact 25.0% -> RE-FIRES
    ]
    assert evaluate_rules({"h1": inode_snaps}, [inode_rule]) == [
        Alert(datetime.date(2026, 9, 2), "4", "h1", "inode_divergence", 25.0),
        Alert(datetime.date(2026, 9, 4), "4", "h1", "inode_divergence", 25.0),
    ]


def test_daily_growth_single_day_streak_one() -> None:
    rule = DailyGrowthRule(id="2", host="h1", min_delta_gb=40.0, streak_days=1)
    snapshots = [
        _snap(1, 100.0),
        _snap(2, 145.0),  # +45 -> FIRES (streak=1)
        _snap(3, 190.0),  # +45 -> suppressed (streak=2)
        _snap(4, 200.0),  # +10 -> resets
        _snap(5, 240.0),  # +40 -> RE-FIRES
    ]

    assert evaluate_rules({"h1": snapshots}, [rule]) == [
        Alert(datetime.date(2026, 9, 2), "2", "h1", "daily_growth_gb", 40.0, context_days=1),
        Alert(datetime.date(2026, 9, 5), "2", "h1", "daily_growth_gb", 40.0, context_days=1),
    ]


def test_multiple_rules_same_host_independent_states_and_same_day_fires() -> None:
    snapshots = [
        _snap(1, 700.0, 1000.0, 50.0),
        _snap(2, 760.0, 1000.0, 52.0),  # +60
        _snap(3, 820.0, 1000.0, 54.0),  # +60 -> daily_growth fires
        _snap(4, 880.0, 1000.0, 56.0),  # +60 -> utilization (>=85%) & days_to_full (rem=120, avg=60 -> 2d <= 5d) fire
    ]
    rules = [
        UtilizationRule(id="1", host="h1", threshold_pct=85.0, hysteresis_pct=3.0),
        DailyGrowthRule(id="2", host="h1", min_delta_gb=50.0, streak_days=2),
        DaysToFullRule(id="3", host="h1", lookback_days=3, max_days_left=5.0),
    ]

    assert evaluate_rules({"h1": snapshots}, rules) == [
        Alert(datetime.date(2026, 9, 4), "1", "h1", "utilization_pct", 85.0),
        Alert(datetime.date(2026, 9, 3), "2", "h1", "daily_growth_gb", 50.0, context_days=2),
        Alert(datetime.date(2026, 9, 4), "3", "h1", "days_to_full", 5.0, context_days=2),
    ]
