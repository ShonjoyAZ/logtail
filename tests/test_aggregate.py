"""Tests for ``logtail.aggregate``: counters, buckets, rates, top messages."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime, timedelta, timezone

from logtail.aggregate import (
    Aggregator,
    EwmaRate,
    MinuteBucket,
    format_duration,
    minute_label,
    minute_of,
    top_messages,
)
from logtail.parsing import parse_line

T0 = datetime(2026, 2, 11, 9, 0, 0, tzinfo=UTC)


def at(seconds: float, level: str = "info", message: str = "request completed") -> str:
    moment = T0 + timedelta(seconds=seconds)
    return f"{moment.isoformat().replace('+00:00', 'Z')} {level.upper()} {message}"


def build(*lines: str) -> Aggregator:
    aggregator = Aggregator(top=3)
    aggregator.add_all(parse_line(line, index) for index, line in enumerate(lines, start=1))
    return aggregator


