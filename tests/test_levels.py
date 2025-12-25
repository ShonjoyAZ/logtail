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


class SeverityTests(unittest.TestCase):
    def test_ordering_is_strictly_increasing(self) -> None:
        scores = [severity(level) for level in ORDER]
        self.assertEqual(scores, sorted(scores))
        self.assertEqual(len(set(scores)), len(ORDER))

    def test_unknown_is_below_everything(self) -> None:
        self.assertLess(severity(UNKNOWN), severity(TRACE))
        self.assertEqual(severity(UNKNOWN), 0)

    def test_at_least(self) -> None:
        self.assertTrue(at_least(ERROR, WARN))
        self.assertTrue(at_least(WARN, "warning"))
        self.assertFalse(at_least(INFO, WARN))
        self.assertFalse(at_least(UNKNOWN, TRACE))

    def test_at_most(self) -> None:
        self.assertTrue(at_most(DEBUG, INFO))
        self.assertFalse(at_most(ERROR, INFO))

    def test_threshold_parsing(self) -> None:
        self.assertEqual(parse_threshold("WARNING"), WARN)
        self.assertEqual(parse_threshold_spec("warn+"), WARN)
        with self.assertRaises(ValueError):
            parse_threshold("chatty")

    def test_level_set_parsing(self) -> None:
        self.assertEqual(parse_level_set("error, WARNING"), frozenset({ERROR, WARN}))
        self.assertEqual(parse_level_set("fatal"), frozenset({FATAL}))
        with self.assertRaises(ValueError):
            parse_level_set("error,nonsense")
        with self.assertRaises(ValueError):
            parse_level_set(" , ")

    def test_levels_from(self) -> None:
        self.assertEqual(levels_from(WARN), (WARN, ERROR, FATAL))
        with self.assertRaises(ValueError):
            levels_from("banana")
        self.assertEqual(len(levels_from(TRACE)), len(ORDER))

    def test_sorted_and_missing(self) -> None:
        self.assertEqual(sorted_levels(["ERROR", "info", "warn"]), [INFO, WARN, ERROR])
        self.assertEqual(missing_levels([INFO, WARN]), [TRACE, "DEBUG", ERROR, FATAL])

    def test_share(self) -> None:
        self.assertEqual(share(1, 4), 25.0)
        self.assertEqual(share(0, 0), 0.0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
