"""Rolling counters over a log stream.

The aggregator is the only stateful piece of logtail.  It keeps:

* a count per level,
* a bucket per minute (total plus per level),
* the most frequent messages, capped so memory stays bounded,
* an exponentially weighted moving average of the event rate,
* sampled message sizes and inter-arrival gaps for percentiles.

Nothing here reads files or prints: feed it records, ask for a
:class:`Snapshot`, hand that to ``render``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .levels import ORDER, UNKNOWN, normalize_level, severity
from .parsing import LogRecord
from .stats import DEFAULT_CAPACITY, DEFAULT_SEED, NumericSummary, ReservoirSampler

DEFAULT_TOP_MESSAGES = 10
DEFAULT_MAX_MESSAGES = 10_000
DEFAULT_ALPHA = 0.2


def minute_of(moment: datetime) -> datetime:
    """Truncate to the containing minute, normalising to UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).replace(second=0, microsecond=0)


def minute_label(moment: datetime) -> str:
    """``2026-02-11 09:04`` bucket label as ``09:04``."""
    return minute_of(moment).strftime("%H:%M")


@dataclass(frozen=True)
class MinuteBucket:
    """Totals for one minute."""

    minute: datetime
    total: int
    levels: Mapping[str, int] = field(default_factory=dict)

    @property
    def label(self) -> str:
        """``HH:MM`` in UTC."""
        return self.minute.strftime("%H:%M")

    def to_dict(self) -> dict[str, object]:
        """JSON-ready view."""
        return {
            "minute": self.minute.isoformat(),
            "total": self.total,
            "levels": dict(self.levels),
        }


