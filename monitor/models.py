"""Core data models for the server disk capacity monitor."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Union


@dataclass(frozen=True)
class DiskSnapshot:
    """Single daily disk and inode usage snapshot for a host."""

    date: datetime.date
    host: str
    used_gb: float
    total_gb: float
    inode_pct: float

    def _disk_util_decimal(self) -> Decimal:
        return (Decimal(str(self.used_gb)) * 100) / Decimal(str(self.total_gb))

    @property
    def disk_util_pct(self) -> float:
        """Return disk space utilization as a percentage."""
        return float(self._disk_util_decimal())

    @property
    def remaining_gb(self) -> float:
        """Return remaining disk capacity in GB."""
        return self.total_gb - self.used_gb

    @property
    def inode_gap_pct(self) -> float:
        """Return inode usage percentage minus disk utilization percentage."""
        return float(Decimal(str(self.inode_pct)) - self._disk_util_decimal())


@dataclass(frozen=True)
class UtilizationRule:
    """Alert rule for disk space utilization percentage with hysteresis."""

    id: str
    host: str
    threshold_pct: float
    hysteresis_pct: float
    type: str = "utilization_pct"


@dataclass(frozen=True)
class DailyGrowthRule:
    """Alert rule for consecutive days of high daily disk growth."""

    id: str
    host: str
    min_delta_gb: float
    streak_days: int
    type: str = "daily_growth_gb"


@dataclass(frozen=True)
class DaysToFullRule:
    """Alert rule for estimated remaining days until disk exhaustion."""

    id: str
    host: str
    lookback_days: int
    max_days_left: float
    type: str = "days_to_full"


@dataclass(frozen=True)
class InodeDivergenceRule:
    """Alert rule for divergence between inode and disk space utilization."""

    id: str
    host: str
    min_gap_pct: float
    type: str = "inode_divergence"


Rule = Union[
    UtilizationRule,
    DailyGrowthRule,
    DaysToFullRule,
    InodeDivergenceRule,
]


@dataclass(frozen=True)
class Alert:
    """Alert fired by a rule on a specific date for a host."""

    date: datetime.date
    rule_id: str
    host: str
    rule_type: str
    threshold: float
    context_days: Optional[int] = None
