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


