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


