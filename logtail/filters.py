"""Composable filters and the chain that runs them.

Every filter is a tiny object with a :meth:`Filter.matches` method, which keeps
them testable in isolation.  :class:`FilterChain` ANDs its filters together,
:class:`AnyOf` ORs them, and ``~chain`` flips the result::

    chain = FilterChain([LevelFilter("WARN"), RegexFilter("timeout", include=False)])
    chain.matches(record)   # WARN or worse, and no "timeout" anywhere

Time windows accept both absolute stamps and relative durations (``15m``,
``2h``, ``7d``, ``1w``) through :func:`parse_since`.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from .levels import UNKNOWN, normalize_level, parse_threshold, severity
from .parsing import LogRecord

DURATION_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(s|sec|secs|m|min|mins|h|hr|hrs|d|day|days|w|wk|weeks?)$")
_UNIT_SECONDS: dict[str, float] = {
    "s": 1.0,
    "m": 60.0,
    "h": 3600.0,
    "d": 86400.0,
    "w": 604800.0,
}


def to_epoch(moment: datetime) -> float:
    """POSIX timestamp for a datetime, treating naive values as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp()


class FilterError(ValueError):
    """Raised for an unusable filter specification."""


def parse_since(text: str, *, now: datetime | None = None) -> datetime:
    """Parse a window start: a duration (``15m``) or an absolute stamp.

    >>> parse_since("2h", now=datetime(2026, 2, 11, 12, 0, tzinfo=UTC))
    datetime.datetime(2026, 2, 11, 10, 0, tzinfo=datetime.timezone.utc)
    """
    spec = text.strip()
    if not spec:
        raise FilterError("empty --since value")
    match = DURATION_RE.match(spec.lower())
    if match:
        amount = float(match.group(1))
        unit = match.group(2)[0]
        reference = now or datetime.now(UTC)
        return reference - timedelta(seconds=amount * _UNIT_SECONDS[unit])
    absolute = spec.replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(absolute)
    except ValueError as exc:
        raise FilterError(
            f"cannot parse time {text!r}: use 15m, 2h, 7d or 2026-02-11T09:00:00Z"
        ) from exc
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class Filter(ABC):
    """A predicate over a :class:`~logtail.parsing.LogRecord`."""

    @abstractmethod
    def matches(self, record: LogRecord) -> bool:
        """True when the record passes this filter."""

    @abstractmethod
    def describe(self) -> str:
        """Short human readable form, used in headers and JSON output."""

    def __call__(self, record: LogRecord) -> bool:
        return self.matches(record)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"{type(self).__name__}({self.describe()})"


@dataclass(frozen=True)
class LevelFilter(Filter):
    """Keep records at or above ``minimum``."""

    minimum: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "minimum", parse_threshold(self.minimum))

    def matches(self, record: LogRecord) -> bool:
        return severity(record.level) >= severity(self.minimum)

    def describe(self) -> str:
        return f"level>={self.minimum}"


@dataclass(frozen=True)
class LevelSetFilter(Filter):
    """Keep only records whose level is in ``levels``."""

    levels: frozenset[str]

    def __post_init__(self) -> None:
        normalized = frozenset(normalize_level(level) for level in self.levels)
        if not normalized or normalized == frozenset({UNKNOWN}):
            raise FilterError("level set needs at least one known level")
        object.__setattr__(self, "levels", normalized)

    def matches(self, record: LogRecord) -> bool:
        return normalize_level(record.level) in self.levels

    def describe(self) -> str:
        return "level in {" + ",".join(sorted(self.levels)) + "}"


class RegexFilter(Filter):
    """Include or exclude records matching ``pattern``.

    By default the search runs over the raw line, which behaves like ``grep``.
    Pass ``field`` to search a single JSON field instead (dotted paths work).
    """

    def __init__(
        self,
        pattern: str,
        *,
        field: str | None = None,
        include: bool = True,
        flags: int = re.IGNORECASE,
    ) -> None:
        try:
            self.regex = re.compile(pattern, flags)
        except re.error as exc:
            raise FilterError(f"invalid regex {pattern!r}: {exc}") from exc
        self.pattern = pattern
        self.field = field
        self.include = include

    def _haystack(self, record: LogRecord) -> str:
        if self.field is None:
            return record.raw
        value = record.field(self.field)
        if value is None:
            return ""
        return value if isinstance(value, str) else str(value)

    def matches(self, record: LogRecord) -> bool:
        found = self.regex.search(self._haystack(record)) is not None
        return found if self.include else not found

    def describe(self) -> str:
        verb = "grep" if self.include else "exclude"
        target = self.field or "line"
        return f"{verb}({target}, {self.pattern})"

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"RegexFilter({self.describe()})"


@dataclass(frozen=True)
class TimeWindowFilter(Filter):
    """Keep records inside ``[since, until]``.

    Records without a timestamp are dropped unless ``keep_undated`` is set:
    a window is a claim about time, and an undated line cannot support it.
    """

    since: datetime | None = None
    until: datetime | None = None
    keep_undated: bool = False

    def contains(self, moment: datetime) -> bool:
        stamp = to_epoch(moment)
        if self.since is not None and stamp < to_epoch(self.since):
            return False
        if self.until is not None and stamp > to_epoch(self.until):
            return False
        return True

    def matches(self, record: LogRecord) -> bool:
        if record.timestamp is None:
            return self.keep_undated
        return self.contains(record.timestamp)

    def describe(self) -> str:
        parts = []
        if self.since is not None:
            parts.append(f"since={self.since.isoformat()}")
        if self.until is not None:
            parts.append(f"until={self.until.isoformat()}")
        return " ".join(parts) or "window=all"


def _same_value(actual: object, wanted: str) -> bool:
    """Compare a field value with a CLI string, numerically when possible."""
    text = actual if isinstance(actual, str) else str(actual)
    if text == wanted:
        return True
    try:
        return float(text) == float(wanted)
    except (TypeError, ValueError):
        return text.lower() == wanted.lower()


@dataclass(frozen=True)
class FieldFilter(Filter):
    """Keep records where JSON field ``key`` equals ``value``."""

    key: str
    value: str

    def matches(self, record: LogRecord) -> bool:
        actual = record.field(self.key)
        if actual is None:
            return False
        if isinstance(actual, bool):
            return str(actual).lower() == self.value.lower()
        return _same_value(actual, self.value)

    def describe(self) -> str:
        return f"field[{self.key}]={self.value}"


@dataclass(frozen=True)
class AnyOf(Filter):
    """OR composition: matches when any inner filter matches."""

    filters: tuple[Filter, ...] = ()

    def matches(self, record: LogRecord) -> bool:
        return any(inner.matches(record) for inner in self.filters)

    def describe(self) -> str:
        return " or ".join(inner.describe() for inner in self.filters) or "any"


@dataclass(frozen=True)
class FilterChain:
    """AND of every filter in the chain, optionally inverted."""

    filters: tuple[Filter, ...] = ()
    inverted: bool = False

    def matches(self, record: LogRecord) -> bool:
        """True when the record survives the whole chain."""
        verdict = all(inner.matches(record) for inner in self.filters)
        return not verdict if self.inverted else verdict

    def add(self, *filters: Filter) -> FilterChain:
        """Return a new chain with ``filters`` appended."""
        return FilterChain(self.filters + filters, self.inverted)

    def describe(self) -> str:
        if not self.filters:
            body = "no filters"
        else:
            body = " and ".join(inner.describe() for inner in self.filters)
        return f"not ({body})" if self.inverted else body

    def __len__(self) -> int:
        return len(self.filters)

    def __bool__(self) -> bool:
        return bool(self.filters) or self.inverted

    def __iter__(self) -> Iterator[Filter]:
        return iter(self.filters)

    def __and__(self, other: Filter) -> FilterChain:
        return self.add(other)

    def __invert__(self) -> FilterChain:
        return FilterChain(self.filters, not self.inverted)

    def apply(self, records: Iterable[LogRecord]) -> Iterator[LogRecord]:
        """Yield only the records that match."""
        for record in records:
            if self.matches(record):
                yield record


def build_chain(
    *,
    min_level: str | None = None,
    levels: Sequence[str] | None = None,
    grep: str | None = None,
    exclude: str | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    fields: Mapping[str, str] | None = None,
    keep_undated: bool = False,
) -> FilterChain:
    """Assemble a :class:`FilterChain` from CLI-shaped arguments."""
    chain: list[Filter] = []
    if min_level:
        chain.append(LevelFilter(min_level))
    if levels:
        chain.append(LevelSetFilter(frozenset(levels)))
    if grep:
        chain.append(RegexFilter(grep))
    if exclude:
        chain.append(RegexFilter(exclude, include=False))
    start = parse_since(since) if isinstance(since, str) else since
    end = parse_since(until) if isinstance(until, str) else until
    if start is not None or end is not None:
        chain.append(TimeWindowFilter(since=start, until=end, keep_undated=keep_undated))
    for key, value in (fields or {}).items():
        chain.append(FieldFilter(key=key, value=value))
    return FilterChain(tuple(chain))


def parse_field_filter(spec: str) -> tuple[str, str]:
    """Split ``key=value`` into a pair, rejecting malformed specs.

    >>> parse_field_filter("service=api")
    ('service', 'api')
    """
    if "=" not in spec:
        raise FilterError(f"expected key=value, got {spec!r}")
    key, _, value = spec.partition("=")
    key = key.strip()
    if not key:
        raise FilterError(f"empty field name in {spec!r}")
    return key, value.strip()


@dataclass(frozen=True)
class FilterSummary:
    """Rendered description of a chain, for headers and JSON output."""

    description: str
    filters: tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def of(cls, chain: FilterChain) -> FilterSummary:
        """Build the summary for ``chain``."""
        return cls(chain.describe(), tuple(inner.describe() for inner in chain))
