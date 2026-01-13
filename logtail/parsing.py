"""Turn a raw log line into a :class:`LogRecord`.

A line is either a JSON object (``{"level": "warn", ...}``) or free text
(``2026-02-11T09:00:02Z WARN disk almost full``).  Everything here is
best-effort: a line that cannot be understood is still returned, with
``malformed=True``, so a single bad line never kills a stream.

Timestamp extraction tries, in order:

1. a JSON value under ``timestamp``/``time``/``ts``/``@timestamp``/... ,
2. an ISO-8601 prefix (``2026-02-11T09:00:02.123Z``),
3. an Apache access-log stamp (``11/Feb/2026:09:00:02 +0000``),
4. a syslog stamp without a year (``Feb 11 09:00:02``),
5. a bare ``YYYY-MM-DD`` date,
6. a numeric epoch in seconds, milliseconds, microseconds or nanoseconds.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from .levels import SPELLINGS, UNKNOWN, normalize_level

NO_MESSAGE = "(no message)"

#: JSON keys that commonly carry the level, in priority order.
LEVEL_KEYS: tuple[str, ...] = (
    "level",
    "lvl",
    "severity",
    "levelname",
    "log.level",
    "loglevel",
    "log_level",
)

#: JSON keys that commonly carry the timestamp, in priority order.
TIME_KEYS: tuple[str, ...] = (
    "timestamp",
    "time",
    "ts",
    "@timestamp",
    "datetime",
    "date",
    "eventTime",
    "event_time",
    "created_at",
    "logged_at",
)

#: JSON keys that commonly carry the human readable message.
MESSAGE_KEYS: tuple[str, ...] = (
    "message",
    "msg",
    "event",
    "text",
    "body",
    "log",
    "short_message",
)

#: Python ``logging`` numeric levels and their canonical counterparts.
NUMERIC_LEVELS: dict[int, str] = {
    0: "FATAL",
    5: "TRACE",
    10: "DEBUG",
    20: "INFO",
    30: "WARN",
    40: "ERROR",
    50: "FATAL",
    60: "FATAL",
}

LEVEL_RE = re.compile(
    r"(?<![A-Za-z0-9])(" + "|".join(SPELLINGS) + r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)
UPPER_LEVEL_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]{1,11}(?![A-Za-z0-9])")

ISO_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,9})?(?:Z|[+-]\d{2}:?\d{2})?"
)
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
APACHE_RE = re.compile(
    r"(\d{2})/([A-Za-z]{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2})(?:\s*([+-]\d{4}))?"
)
SYSLOG_RE = re.compile(r"^([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{2}):(\d{2}):(\d{2})")
EPOCH_RE = re.compile(r"^-?\d{9,19}(?:\.\d{1,9})?$")
WORD_RE = re.compile(r"\S+")

_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

_PLAIN_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S,%f",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%a %b %d %H:%M:%S %Y",
    "%Y-%m-%d %H:%M",
)

_SPAN_START = 1_000_000_000  # 2001-09-09, below this an epoch is probably not a time
_SPAN_END = 4_102_444_800  # 2100-01-01


@dataclass(frozen=True, slots=True)
class LogRecord:
    """One parsed log line."""

    line_no: int
    raw: str
    message: str = NO_MESSAGE
    level: str = UNKNOWN
    timestamp: datetime | None = None
    fields: Mapping[str, Any] = field(default_factory=dict)
    is_json: bool = False
    malformed: bool = False

    def field(self, key: str) -> Any:
        """Look up a (possibly dotted) field, returning ``None`` when absent."""
        value = _lookup(self.fields, key)
        return None if value is _MISSING else value

    def has_field(self, key: str) -> bool:
        """True when the dotted field exists in the JSON payload."""
        return _lookup(self.fields, key) is not _MISSING

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view of the record."""
        return {
            "line": self.line_no,
            "level": self.level,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "message": self.message,
            "json": self.is_json,
            "malformed": self.malformed,
            "fields": dict(self.fields),
        }


_MISSING = object()


def _lookup(fields: Mapping[str, Any], key: str) -> Any:
    """Walk a dotted ``key`` through nested mappings; ``_MISSING`` when absent."""
    current: Any = fields
    for part in key.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return _MISSING
        current = current[part]
    return current


def pick(fields: Mapping[str, Any], keys: Iterable[str]) -> Any:
    """First non-``None`` value among ``keys`` in ``fields`` (dotted keys work)."""
    for key in keys:
        value = _lookup(fields, key)
        if value is not _MISSING and value is not None:
            return value
    return None


def to_utc(value: datetime) -> datetime:
    """Normalise a datetime: naive values are assumed UTC, aware ones converted."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _from_epoch(number: float) -> datetime | None:
    """Interpret ``number`` as an epoch in s, ms, µs or ns."""
    magnitude = abs(number)
    if magnitude > 1e17:
        seconds = number / 1e9
    elif magnitude > 1e14:
        seconds = number / 1e6
    elif magnitude > 1e11:
        seconds = number / 1e3
    else:
        seconds = number
    if not (_SPAN_START <= seconds < _SPAN_END):
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=UTC)
    except (OverflowError, OSError, ValueError):  # pragma: no cover - platform edges
        return None


def _iso(text: str) -> datetime | None:
    """Parse an ISO-like timestamp, tolerating ``Z`` and comma fractions."""
    candidate = text.strip().strip("[](),;\"'")
    if not candidate:
        return None
    candidate = candidate.replace(",", ".")
    if candidate.endswith(("Z", "z")):
        candidate = candidate[:-1] + "+00:00"
    candidate = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", candidate)
    try:
        return to_utc(datetime.fromisoformat(candidate))
    except ValueError:
        return None


def _apache(match: re.Match[str]) -> datetime | None:
    """``11/Feb/2026:09:00:02 +0000`` / ``11/Feb/2026:09:00:02``."""
    day, month, year, hour, minute, second, offset = match.groups()
    month_number = _MONTHS.get(month.lower())
    if month_number is None:
        return None
    try:
        moment = datetime(
            int(year), month_number, int(day), int(hour), int(minute), int(second)
        )
    except ValueError:
        return None
    if not offset:
        return to_utc(moment)
    sign = 1 if offset[0] == "+" else -1
    zone = timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5])))
    return to_utc(moment.replace(tzinfo=zone))


def _syslog(match: re.Match[str], default_year: int | None) -> datetime | None:
    month, day, hour, minute, second = match.groups()
    month_number = _MONTHS.get(month.lower())
    if month_number is None or default_year is None:
        return None
    try:
        return datetime(
            default_year,
            month_number,
            int(day),
            int(hour),
            int(minute),
            int(second),
        )
    except ValueError:
        return None


def _from_value(value: Any, default_year: int | None) -> datetime | None:
    """Best-effort conversion of a JSON timestamp value."""
    if isinstance(value, datetime):
        return to_utc(value)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _from_epoch(float(value))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if EPOCH_RE.match(text):
            return _from_epoch(float(text))
        parsed = _iso(text)
        if parsed is not None:
            return parsed
        apache = APACHE_RE.search(text)
        if apache:
            return _apache(apache)
        return _parse_with_formats(text)
    return None


def _parse_with_formats(text: str) -> datetime | None:
    """Try the hand-written formats, then syslog and bare dates."""
    for fmt in _PLAIN_FORMATS:
        try:
            return datetime.strptime(text.strip("[]"), fmt)
        except ValueError:
            continue
    syslog = SYSLOG_RE.match(text)
    if syslog and syslog.start() == 0:
        return _syslog(syslog, None)
    date_only = DATE_RE.search(text)
    if date_only:
        parsed = _iso(date_only.group())
        if parsed is not None:
            return parsed
    return None


def extract_timestamp(
    text: str,
    fields: Mapping[str, Any] | None = None,
    *,
    default_year: int | None = None,
) -> datetime | None:
    """Find a timestamp in JSON fields or in the raw text.

    ``default_year`` fills the missing year of syslog stamps; pass it
    explicitly when determinism matters.
    """
    if fields:
        value = pick(fields, TIME_KEYS)
        parsed = _from_value(value, default_year) if value is not None else None
        if parsed is not None:
            return parsed

    iso_match = ISO_RE.search(text)
    if iso_match:
        parsed = _iso(iso_match.group())
        if parsed is not None:
            return parsed

    apache_match = APACHE_RE.search(text)
    if apache_match:
        parsed = _apache(apache_match)
        if parsed is not None:
            return parsed

    syslog_match = SYSLOG_RE.match(text.lstrip("["))
    if syslog_match:
        parsed = _syslog(syslog_match, default_year)
        if parsed is not None:
            return parsed

    date_only = DATE_RE.search(text)
    if date_only:
        return _iso(date_only.group())
    return None


def _level_token(text: str) -> tuple[str, tuple[int, int]] | None:
    """First level-looking token in ``text`` and the span it occupies."""
    for match in list(WORD_RE.finditer(text))[:4]:
        token = match.group()
        candidate = normalize_level(token.rsplit("=", 1)[-1])
        if candidate != UNKNOWN:
            return candidate, match.span()
    for match in UPPER_LEVEL_RE.finditer(text):
        candidate = normalize_level(match.group())
        if candidate != UNKNOWN:
            return candidate, match.span()
    return None


def extract_level(
    text: str,
    fields: Mapping[str, Any] | None = None,
) -> str:
    """Find a canonical level in JSON fields or in the raw text."""
    if fields:
        value = pick(fields, LEVEL_KEYS)
        if isinstance(value, bool):
            level = UNKNOWN
        elif isinstance(value, (int, float)):
            level = NUMERIC_LEVELS.get(int(value), UNKNOWN)
        else:
            level = normalize_level(str(value)) if value is not None else UNKNOWN
        if level != UNKNOWN:
            return level

    token = _level_token(text)
    return token[0] if token else UNKNOWN


def _level_span(text: str) -> tuple[int, int] | None:
    """Span of the level token reported by :func:`extract_level`, if any."""
    token = _level_token(text)
    return token[1] if token else None


def _clean_message(text: str) -> str:
    """Remove timestamps and level tokens, then tidy separators."""
    cleaned = ISO_RE.sub(" ", text)
    apache = APACHE_RE.search(cleaned)
    if apache:
        cleaned = cleaned[: apache.start()] + " " + cleaned[apache.end() :]
    syslog = SYSLOG_RE.match(cleaned.lstrip("["))
    if syslog:
        cleaned = cleaned.replace(syslog.group(0), " ", 1)
    cleaned = re.sub(r"\[\s*\]", " ", cleaned)
    cleaned = re.sub(r"^\s*[-|:;\s]*", "", cleaned)
    return " ".join(cleaned.split()).strip(" -|:;")


def extract_message(
    text: str,
    fields: Mapping[str, Any] | None = None,
    *,
    is_json: bool = False,
) -> str:
    """Human readable message for the line."""
    if fields:
        value = pick(fields, MESSAGE_KEYS)
        if value is not None and not isinstance(value, (dict, list)):
            message = str(value).strip()
            if message:
                return message
        elif isinstance(value, (dict, list)):
            return json.dumps(value, sort_keys=True, separators=(",", ":"))
        return NO_MESSAGE

    span = _level_span(text)
    working = text
    if span is not None:
        start, end = span
        working = working[:start] + " " + working[end:]
    message = _clean_message(working)
    if message:
        return message
    return NO_MESSAGE if is_json else (text.strip() or NO_MESSAGE)


def detect_format(line: str) -> str:
    """Return ``"json"`` when the line is a JSON object, else ``"plain"``."""
    stripped = line.strip().lstrip("\ufeff")
    if not stripped.startswith("{"):
        return "plain"
    try:
        value = json.loads(stripped)
    except (json.JSONDecodeError, ValueError):
        return "plain"
    return "json" if isinstance(value, dict) else "plain"


def parse_line(
    line: str,
    line_no: int = 0,
    *,
    default_year: int | None = None,
) -> LogRecord:
    """Parse one line; never raises for malformed input."""
    raw = line.rstrip("\r\n").lstrip("\ufeff")
    if not raw.strip():
        return LogRecord(
            line_no=line_no,
            raw=raw,
            message=NO_MESSAGE,
            level=UNKNOWN,
            timestamp=None,
            is_json=False,
            malformed=True,
        )

    payload: Mapping[str, Any] | None = None
    if detect_format(raw) == "json":
        try:
            loaded = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            loaded = None
        if isinstance(loaded, dict):
            payload = loaded

    timestamp = extract_timestamp(raw, payload, default_year=default_year)
    level = extract_level(raw, payload)
    message = extract_message(raw, payload, is_json=payload is not None)
    malformed = payload is None and timestamp is None and level == UNKNOWN
    return LogRecord(
        line_no=line_no,
        raw=raw,
        message=message,
        level=level,
        timestamp=timestamp,
        fields=dict(payload) if payload is not None else {},
        is_json=payload is not None,
        malformed=malformed,
    )


def parse_lines(
    lines: Iterable[str],
    *,
    default_year: int | None = None,
    start: int = 1,
) -> Iterator[LogRecord]:
    """Parse every line in ``lines``, numbering from ``start``."""
    for offset, line in enumerate(lines):
        yield parse_line(line, start + offset, default_year=default_year)
