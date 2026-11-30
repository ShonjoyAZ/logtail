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
        """Human readable span such as ``1m 05s`` or ``-``."""
        if self.span_seconds is None:
            return "-"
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


class Aggregator:
    """Accumulate records into rolling counters."""

    def __init__(
        self,
        *,
        capacity: int = DEFAULT_CAPACITY,
        seed: int = DEFAULT_SEED,
        alpha: float = DEFAULT_ALPHA,
        max_messages: int = DEFAULT_MAX_MESSAGES,
        top: int = DEFAULT_TOP_MESSAGES,
    ) -> None:
        if max_messages <= 0:
            raise ValueError("max_messages must be positive")
        self.top_limit = top
        self.max_messages = max_messages
        self.total = 0
        self.malformed = 0
        self.json_lines = 0
        self.plain_lines = 0
        self.first: datetime | None = None
        self.last: datetime | None = None
        self._levels: Counter[str] = Counter()
        self._minutes: dict[datetime, list] = {}
        self._messages: Counter[str] = Counter()
        self.messages_truncated = False
        self.rate = EwmaRate(alpha)
        self._lengths = ReservoirSampler(capacity, seed)
        self._gaps = ReservoirSampler(capacity, seed)
        self._previous: float | None = None

    # -- ingestion ---------------------------------------------------------
    def add(self, record: LogRecord) -> None:
        """Fold one parsed record into every counter."""
        self.total += 1
        if record.malformed:
            self.malformed += 1
        if record.is_json:
            self.json_lines += 1
        else:
            self.plain_lines += 1

        level = normalize_level(record.level)
        self._levels[level] += 1

        self._observe_message(record.message)
        self._lengths.add(len(record.message.encode("utf-8")))

        moment = record.timestamp
        if moment is None:
            return
        stamp = _epoch(moment)
        if self.first is None or stamp < _epoch(self.first):
            self.first = moment
        if self.last is None or stamp > _epoch(self.last):
            self.last = moment
        if self._previous is not None:
            gap = stamp - self._previous
            if gap > 0:
                self._gaps.add(gap)
        self._previous = stamp
        self.rate.observe(moment)

        bucket = minute_of(moment)
        entry = self._minutes.get(bucket)
        if entry is None:
            entry = [0, Counter()]
            self._minutes[bucket] = entry
        entry[0] += 1
        entry[1][level] += 1

    def add_all(self, records: Iterable[LogRecord]) -> None:
        """Fold many records in."""
        for record in records:
            self.add(record)

    def _observe_message(self, message: str) -> None:
        if message in self._messages:
            self._messages[message] += 1
            return
        if len(self._messages) >= self.max_messages:
            self.messages_truncated = True
            return
        self._messages[message] = 1

    def reset(self) -> None:
        """Drop all collected state, keeping configuration."""
        self.total = 0
        self.malformed = 0
        self.json_lines = 0
        self.plain_lines = 0
        self.first = None
        self.last = None
        self._levels.clear()
        self._minutes.clear()
        self._messages.clear()
        self.messages_truncated = False
        self._previous = None
        self.rate.reset()
        self._lengths = ReservoirSampler(self._lengths.capacity, self._lengths.seed)
        self._gaps = ReservoirSampler(self._gaps.capacity, self._gaps.seed)

    # -- reporting ---------------------------------------------------------
    def levels(self) -> dict[str, int]:
        """Level counts ordered by severity, quietest first."""
        ordered = {level: self._levels[level] for level in ORDER if self._levels[level]}
        for level, count in self._levels.items():
            if level not in ordered and count:
                ordered[level] = count
        return ordered

    def minutes(self) -> tuple[MinuteBucket, ...]:
        """Minute buckets, oldest first."""
        buckets = [
            MinuteBucket(minute=moment, total=entry[0], levels=dict(entry[1]))
            for moment, entry in self._minutes.items()
        ]
        buckets.sort(key=lambda bucket: bucket.minute)
        return tuple(buckets)

    @property
    def span_seconds(self) -> float | None:
        """Seconds between the earliest and latest timestamp seen."""
        if self.first is None or self.last is None:
            return None
        return max(0.0, _epoch(self.last) - _epoch(self.first))

    def snapshot(self, *, top: int | None = None, matched: int | None = None) -> Snapshot:
        """Freeze the counters into a :class:`Snapshot`."""
        limit = self.top_limit if top is None else top
        return Snapshot(
            total=self.total,
            matched=self.total if matched is None else matched,
            malformed=self.malformed,
            json_lines=self.json_lines,
            plain_lines=self.plain_lines,
            levels=self.levels(),
            minutes=self.minutes(),
            top=top_messages(self._messages, limit),
            rate=self.rate.value,
            first=self.first,
            last=self.last,
            span_seconds=self.span_seconds,
            message_bytes=self._lengths.summary(),
            gaps=self._gaps.summary(),
            messages_truncated=self.messages_truncated,
        )


def _epoch(moment: datetime) -> float:
    """Timestamp helper that treats naive datetimes as UTC."""
    return moment.timestamp() if moment.tzinfo else moment.replace(tzinfo=UTC).timestamp()
