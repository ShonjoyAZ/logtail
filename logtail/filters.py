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


