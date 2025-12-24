"""Log level normalisation, ordering and threshold filtering.

Log lines in the wild spell the same level in many ways: ``WARN``, ``WARNING``,
``wrn``, ``W``, ``SEVERE`` (Java), ``PANIC`` (Go), ``CRIT`` (syslog).  This
module folds every spelling onto a small canonical ladder::

    TRACE < DEBUG < INFO < WARN < ERROR < FATAL

Values that cannot be recognised become :data:`UNKNOWN`, which sits *below*
every canonical level so that ``--level warn`` does not flood the terminal with
lines that never carried a level at all.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

TRACE = "TRACE"
DEBUG = "DEBUG"
INFO = "INFO"
WARN = "WARN"
ERROR = "ERROR"
FATAL = "FATAL"
UNKNOWN = "UNKNOWN"

#: Canonical levels from quietest to loudest.
ORDER: tuple[str, ...] = (TRACE, DEBUG, INFO, WARN, ERROR, FATAL)

_SEVERITY: dict[str, int] = {
    UNKNOWN: 0,
    TRACE: 5,
    DEBUG: 10,
    INFO: 20,
    WARN: 30,
    ERROR: 40,
    FATAL: 50,
}

#: Every known spelling, lower-cased, mapped to its canonical level.
ALIASES: dict[str, str] = {
    # trace / most verbose
    "t": TRACE,
    "trc": TRACE,
    "trace": TRACE,
    "verbose": TRACE,
    "finest": TRACE,
    "all": TRACE,
    # debug
    "d": DEBUG,
    "dbg": DEBUG,
    "debug": DEBUG,
    "fine": DEBUG,
    "finer": DEBUG,
    "v": DEBUG,
    # info
    "i": INFO,
    "inf": INFO,
    "info": INFO,
    "information": INFO,
    "informational": INFO,
    "notice": INFO,
    "config": INFO,
    # warn
    "w": WARN,
    "wrn": WARN,
    "warn": WARN,
    "warning": WARN,
    "caution": WARN,
    # error
    "e": ERROR,
    "err": ERROR,
    "erro": ERROR,
    "error": ERROR,
    "severe": ERROR,
    "failure": ERROR,
    # fatal
    "f": FATAL,
    "ftl": FATAL,
    "fatal": FATAL,
    "crit": FATAL,
    "critical": FATAL,
    "panic": FATAL,
    "pnic": FATAL,
    "alert": FATAL,
    "emerg": FATAL,
    "emergency": FATAL,
}

#: Spellings used when a regex has to recognise a level inside free text,
#: longest first so ``WARNING`` wins over ``WARN``.
SPELLINGS: tuple[str, ...] = tuple(
    sorted({alias for alias in ALIASES if len(alias) > 1}, key=lambda s: (-len(s), s))
)


def normalize_level(raw: str | None) -> str:
    """Return the canonical level for ``raw``, or :data:`UNKNOWN`.

    >>> normalize_level("warning")
    'WARN'
    >>> normalize_level(" SEVERE ")
    'ERROR'
    >>> normalize_level("banana")
    'UNKNOWN'
    """
    if raw is None:
        return UNKNOWN
    key = raw.strip().strip("[]():.").lower()
    if not key:
        return UNKNOWN
    if key.upper() in _SEVERITY:
        return key.upper()
    return ALIASES.get(key, UNKNOWN)


def is_known(level: str) -> bool:
    """True when ``level`` is one of the canonical levels (not ``UNKNOWN``)."""
    return normalize_level(level) != UNKNOWN


def severity(level: str) -> int:
    """Numeric severity of ``level``; unknown input scores ``0``."""
    return _SEVERITY[normalize_level(level)]


def canonical(level: str) -> str:
    """Alias of :func:`normalize_level` that always returns a canonical name."""
    return normalize_level(level)


def at_least(level: str, minimum: str) -> bool:
    """True when ``level`` is at least as severe as ``minimum``.

    >>> at_least("ERROR", "warn")
    True
    >>> at_least("DEBUG", "warn")
    False
    """
    return severity(level) >= severity(minimum)


def at_most(level: str, maximum: str) -> bool:
    """True when ``level`` is no more severe than ``maximum``."""
    return severity(level) <= severity(maximum)


def parse_threshold(spec: str) -> str:
    """Parse a single threshold such as ``warn`` or ``WARNING``.

    Raises:
        ValueError: when the spelling is not a known level.
    """
    level = normalize_level(spec)
    if level == UNKNOWN:
        raise ValueError(f"unknown log level: {spec!r}")
    return level


def parse_level_set(spec: str) -> frozenset[str]:
    """Parse a comma separated level list into canonical levels.

    >>> sorted(parse_level_set("error, WARNING"))
    ['ERROR', 'WARN']
    """
    levels: set[str] = set()
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if chunk:
            levels.add(parse_threshold(chunk))
    if not levels:
        raise ValueError("no levels given")
    return frozenset(levels)


def parse_threshold_spec(spec: str) -> str:
    """Parse a threshold that may carry a ``+`` suffix (``warn+``)."""
    return parse_threshold(spec.rstrip("+"))


def levels_from(minimum: str) -> tuple[str, ...]:
    """All canonical levels at or above ``minimum``, quietest first.

    Raises:
        ValueError: when ``minimum`` is not a known level.
    """
    floor = severity(parse_threshold(minimum))
    return tuple(level for level in ORDER if _SEVERITY[level] >= floor)


def sorted_levels(levels: Iterable[str]) -> list[str]:
    """Sort level names by severity, quietest first, unknown names last."""
    unique = {normalize_level(level) for level in levels}
    return sorted(unique, key=lambda level: (_SEVERITY[level], level))


def share(count: int, total: int) -> float:
    """Percentage of ``total`` represented by ``count`` (0.0 when empty)."""
    if total <= 0:
        return 0.0
    return count / total * 100.0


def missing_levels(seen: Sequence[str]) -> list[str]:
    """Canonical levels that do not appear in ``seen``."""
    present = {normalize_level(level) for level in seen}
    return [level for level in ORDER if level not in present]
