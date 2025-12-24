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


class NormalizeTests(unittest.TestCase):
    def test_canonical_names_survive(self) -> None:
        for level in ORDER:
            self.assertEqual(normalize_level(level), level)
            self.assertEqual(normalize_level(level.lower()), level)

    def test_common_spellings(self) -> None:
        cases = {
            "WARNING": WARN,
            "wrn": WARN,
            "w": WARN,
            "err": ERROR,
            "SEVERE": ERROR,
            "CRITICAL": FATAL,
            "crit": FATAL,
            "panic": FATAL,
            "emerg": FATAL,
            "finest": TRACE,
            "verbose": TRACE,
            "notice": INFO,
            "config": INFO,
        }
        for spelling, expected in cases.items():
            with self.subTest(spelling=spelling):
                self.assertEqual(normalize_level(spelling), expected)

    def test_punctuation_and_whitespace_are_ignored(self) -> None:
        self.assertEqual(normalize_level("  [WARN] "), WARN)
        self.assertEqual(normalize_level("(ERROR)."), ERROR)
        self.assertEqual(normalize_level("level=debug"), UNKNOWN)

    def test_unknown_values(self) -> None:
        for value in ("", "   ", "banana", None, "loglevel"):
            with self.subTest(value=value):
                self.assertEqual(normalize_level(value), UNKNOWN)

    def test_every_alias_is_a_canonical_level(self) -> None:
        self.assertTrue(set(ALIASES.values()) <= set(ORDER))
        self.assertEqual([alias for alias, target in ALIASES.items() if target not in ORDER], [])

    def test_is_known(self) -> None:
        self.assertTrue(is_known("WARN"))
        self.assertFalse(is_known("UNKNOWN"))
        self.assertFalse(is_known("nope"))


