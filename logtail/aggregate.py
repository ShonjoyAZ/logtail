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


class EwmaRate:
    """Exponentially weighted moving average of events per second."""

    def __init__(self, alpha: float = DEFAULT_ALPHA) -> None:
        if not 0.0 < alpha <= 1.0:
            raise ValueError("alpha must be in (0, 1]")
        self.alpha = alpha
        self._value = 0.0
        self._last: float | None = None

    @property
    def value(self) -> float:
        """Current EWMA, events per second."""
        return self._value

    def observe(self, moment: datetime) -> float:
        """Fold one event into the average.

        The instantaneous rate of an event is ``1 / gap`` since the previous
        event; out-of-order or duplicated timestamps are ignored.
        """
        stamp = moment.timestamp() if moment.tzinfo else moment.replace(tzinfo=UTC).timestamp()
        if self._last is not None:
            gap = stamp - self._last
            if gap > 0:
                instant = 1.0 / gap
                self._value = (
                    instant if self._value == 0.0 else self.alpha * instant + (1 - self.alpha) * self._value
                )
        self._last = stamp
        return self._value

    def reset(self) -> None:
        """Forget the history."""
        self._value = 0.0
        self._last = None


def top_messages(counter: Counter[str], limit: int = DEFAULT_TOP_MESSAGES) -> tuple[tuple[str, int], ...]:
    """Most frequent messages, ties broken alphabetically for stable output."""
    if limit <= 0:
        return ()
    ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    return tuple(ranked[:limit])


@dataclass(frozen=True)
class Snapshot:
    """Immutable view of the aggregator at one moment."""

    total: int
    matched: int
    malformed: int
    json_lines: int
    plain_lines: int
    levels: Mapping[str, int]
    minutes: tuple[MinuteBucket, ...]
    top: tuple[tuple[str, int], ...]
    rate: float
    first: datetime | None
    last: datetime | None
    span_seconds: float | None
    message_bytes: NumericSummary
    gaps: NumericSummary
    messages_truncated: bool = False

    @property
    def unknown(self) -> int:
        """Records that never carried a recognisable level."""
        return self.levels.get(UNKNOWN, 0)

    @property
    def error_count(self) -> int:
        """Records at ERROR or FATAL."""
        return sum(count for level, count in self.levels.items() if severity(level) >= severity("ERROR"))

    @property
    def span_label(self) -> str:
        """Human readable span such as ``1m 05s`` or ``—``."""
        if self.span_seconds is None:
            return "—"
        return format_duration(self.span_seconds)

    def level_share(self, level: str) -> float:
        """Percentage of records at ``level``."""
        return (self.levels.get(level, 0) / self.total * 100.0) if self.total else 0.0

    def ratio(self, level: str) -> float:
        """Fraction in 0..1 for bar charts."""
        return (self.levels.get(level, 0) / self.total) if self.total else 0.0

    def to_dict(self) -> dict[str, object]:
        """JSON-ready view of the snapshot."""
        return {
            "total": self.total,
            "matched": self.matched,
            "malformed": self.malformed,
            "json_lines": self.json_lines,
            "plain_lines": self.plain_lines,
            "levels": dict(self.levels),
            "rate_per_second": round(self.rate, 3),
            "first": self.first.isoformat() if self.first else None,
            "last": self.last.isoformat() if self.last else None,
            "span_seconds": None if self.span_seconds is None else round(self.span_seconds, 3),
            "messages_truncated": self.messages_truncated,
            "minutes": [bucket.to_dict() for bucket in self.minutes],
            "top": [{"message": message, "count": count} for message, count in self.top],
            "message_bytes": self.message_bytes.to_dict(),
            "gaps": self.gaps.to_dict(),
        }


def format_duration(seconds: float) -> str:
    """``95`` → ``1m 35s``; sub-second values stay in milliseconds."""
    seconds = max(0.0, seconds)
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.0f}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m {int(seconds % 60):02d}s"
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    return f"{hours}h {minutes:02d}m"


