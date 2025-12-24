"""Tests for ``logtail.levels``: spellings, ordering and thresholds."""

from __future__ import annotations

import unittest

from logtail.levels import (
    ALIASES,
    DEBUG,
    ERROR,
    FATAL,
    INFO,
    ORDER,
    TRACE,
    UNKNOWN,
    WARN,
    at_least,
    at_most,
    is_known,
    levels_from,
    missing_levels,
    normalize_level,
    parse_level_set,
    parse_threshold,
    parse_threshold_spec,
    severity,
    share,
    sorted_levels,
)


