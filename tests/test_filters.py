"""Tests for ``logtail.filters``: each filter, the chain, and time parsing."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from logtail.filters import (
    AnyOf,
    FieldFilter,
    FilterChain,
    FilterError,
    LevelFilter,
    LevelSetFilter,
    RegexFilter,
    TimeWindowFilter,
    build_chain,
    parse_field_filter,
    parse_since,
    to_epoch,
)
from logtail.parsing import parse_line

NOW = datetime(2026, 2, 11, 12, 0, tzinfo=UTC)


def record(line: str, number: int = 1):
    return parse_line(line, number)


PLAIN_WARN = record("2026-02-11T09:00:05Z WARN slow query table=orders")
PLAIN_INFO = record("2026-02-11T09:05:00Z INFO GET /health 200 2ms")
JSON_ERROR = record('{"timestamp":"2026-02-11T09:10:00Z","level":"error","service":"api","msg":"timeout"}')
NO_TIME = record("just a line with no structure")


