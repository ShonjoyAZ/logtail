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


class LevelFilterTests(unittest.TestCase):
    def test_threshold_is_inclusive(self) -> None:
        flt = LevelFilter("warn")
        self.assertTrue(flt.matches(PLAIN_WARN))
        self.assertTrue(flt.matches(JSON_ERROR))
        self.assertFalse(flt.matches(PLAIN_INFO))

    def test_unknown_level_never_passes_a_threshold(self) -> None:
        self.assertFalse(LevelFilter("trace").matches(NO_TIME))
        self.assertTrue(LevelFilter("info").matches(NO_TIME) is False)

    def test_invalid_threshold(self) -> None:
        with self.assertRaises(ValueError):
            LevelFilter("chatty")

    def test_describe(self) -> None:
        self.assertEqual(LevelFilter("warning").describe(), "level>=WARN")

    def test_level_set(self) -> None:
        flt = LevelSetFilter(frozenset({"WARN", "ERROR"}))
        self.assertTrue(flt.matches(PLAIN_WARN))
        self.assertTrue(flt.matches(JSON_ERROR))
        self.assertFalse(flt.matches(PLAIN_INFO))
        self.assertEqual(flt.describe(), "level in {ERROR,WARN}")

    def test_level_set_rejects_empty_and_unknown(self) -> None:
        with self.assertRaises(FilterError):
            LevelSetFilter(frozenset())
        with self.assertRaises(FilterError):
            LevelSetFilter(frozenset({"banana"}))


class RegexFilterTests(unittest.TestCase):
    def test_include_searches_the_raw_line(self) -> None:
        flt = RegexFilter("timeout")
        self.assertTrue(flt.matches(JSON_ERROR))
        self.assertFalse(flt.matches(PLAIN_INFO))

    def test_exclude_inverts(self) -> None:
        flt = RegexFilter("health", include=False)
        self.assertTrue(flt.matches(PLAIN_WARN))
        self.assertFalse(flt.matches(PLAIN_INFO))

    def test_field_targeting(self) -> None:
        flt = RegexFilter("^api$", field="service")
        self.assertTrue(flt.matches(JSON_ERROR))
        self.assertFalse(flt.matches(PLAIN_WARN))
        self.assertFalse(flt.matches(record('{"service": 12}')))

    def test_case_insensitive_by_default(self) -> None:
        self.assertTrue(RegexFilter("SLOW").matches(PLAIN_WARN))

    def test_invalid_pattern(self) -> None:
        with self.assertRaises(FilterError):
            RegexFilter("([unclosed")

    def test_describe(self) -> None:
        self.assertEqual(RegexFilter("x").describe(), "grep(line, x)")
        self.assertEqual(RegexFilter("x", field="msg", include=False).describe(), "exclude(msg, x)")


class TimeWindowTests(unittest.TestCase):
    def test_since_and_until(self) -> None:
        flt = TimeWindowFilter(
            since=datetime(2026, 2, 11, 9, 0, tzinfo=UTC),
            until=datetime(2026, 2, 11, 9, 6, tzinfo=UTC),
        )
        self.assertTrue(flt.matches(PLAIN_WARN))
        self.assertTrue(flt.matches(PLAIN_INFO))
        self.assertFalse(flt.matches(JSON_ERROR))

    def test_naive_timestamps_compare_as_utc(self) -> None:
        naive = parse_line("Feb 11 09:00:03 host app: ERROR boom", 1, default_year=2026)
        self.assertIsNotNone(naive.timestamp)
        flt = TimeWindowFilter(since=datetime(2026, 2, 11, 8, 0, tzinfo=UTC))
        self.assertTrue(flt.matches(naive))

    def test_undated_records(self) -> None:
        flt = TimeWindowFilter(since=datetime(2026, 2, 11, 8, 0, tzinfo=UTC))
        self.assertFalse(flt.matches(NO_TIME))
        self.assertTrue(
            TimeWindowFilter(since=datetime(2026, 2, 11, 8, 0, tzinfo=UTC), keep_undated=True).matches(
                NO_TIME
            )
        )

    def test_contains_and_describe(self) -> None:
        flt = TimeWindowFilter(since=NOW)
        self.assertTrue(flt.contains(NOW + timedelta(minutes=1)))
        self.assertEqual(flt.describe(), f"since={NOW.isoformat()}")
        self.assertEqual(TimeWindowFilter().describe(), "window=all")

    def test_to_epoch_normalises_naive(self) -> None:
        self.assertEqual(to_epoch(datetime(2026, 2, 11, 12, 0)), NOW.timestamp())


class FieldFilterTests(unittest.TestCase):
    def test_string_and_numeric(self) -> None:
        self.assertTrue(FieldFilter("service", "api").matches(JSON_ERROR))
        self.assertFalse(FieldFilter("service", "worker").matches(JSON_ERROR))
        self.assertTrue(FieldFilter("service", "API").matches(JSON_ERROR))

    def test_missing_field(self) -> None:
        self.assertFalse(FieldFilter("missing", "x").matches(JSON_ERROR))
        self.assertFalse(FieldFilter("service", "api").matches(PLAIN_WARN))

    def test_numeric_comparison(self) -> None:
        rec = record('{"count": 42, "enabled": true}')
        self.assertTrue(FieldFilter("count", "42").matches(rec))
        self.assertTrue(FieldFilter("count", "42.0").matches(rec))
        self.assertTrue(FieldFilter("enabled", "True").matches(rec))
        self.assertFalse(FieldFilter("count", "43").matches(rec))

    def test_dotted_key(self) -> None:
        rec = record('{"log": {"level": "error"}}')
        self.assertTrue(FieldFilter("log.level", "error").matches(rec))


class ChainTests(unittest.TestCase):
    def test_all_of(self) -> None:
        chain = FilterChain((LevelFilter("warn"), RegexFilter("timeout")))
        self.assertTrue(chain.matches(JSON_ERROR))
        self.assertFalse(chain.matches(PLAIN_WARN))
        self.assertFalse(chain.matches(PLAIN_INFO))

    def test_empty_chain_matches_everything(self) -> None:
        chain = FilterChain()
        self.assertTrue(chain.matches(NO_TIME))
        self.assertFalse(bool(chain))
        self.assertEqual(chain.describe(), "no filters")

    def test_inversion(self) -> None:
        chain = FilterChain((LevelFilter("warn"),), inverted=True)
        self.assertFalse(chain.matches(JSON_ERROR))
        self.assertTrue(chain.matches(PLAIN_INFO))
        self.assertIn("not (", chain.describe())

    def test_add_and_and_operator(self) -> None:
        base = FilterChain()
        extended = base & LevelFilter("info")
        self.assertEqual(len(extended), 1)
        self.assertEqual(len(base), 0)
        self.assertTrue(extended.matches(PLAIN_INFO))

    def test_any_of(self) -> None:
        any_of = AnyOf((LevelFilter("error"), RegexFilter("health")))
        self.assertTrue(any_of.matches(JSON_ERROR))
        self.assertTrue(any_of.matches(PLAIN_INFO))
        self.assertFalse(any_of.matches(PLAIN_WARN))
        self.assertEqual(AnyOf().describe(), "any")

    def test_apply_filters_a_stream(self) -> None:
        records = [PLAIN_WARN, PLAIN_INFO, JSON_ERROR]
        kept = list(FilterChain((LevelFilter("error"),)).apply(records))
        self.assertEqual([rec.level for rec in kept], ["ERROR"])

    def test_iteration(self) -> None:
        chain = FilterChain((LevelFilter("info"), RegexFilter("x")))
        self.assertEqual(len(list(chain)), 2)


class BuildChainTests(unittest.TestCase):
    def test_combined_arguments(self) -> None:
        chain = build_chain(
            min_level="info",
            grep="request",
            exclude="health",
            since=datetime(2026, 2, 11, 8, 0, tzinfo=UTC),
            fields={"service": "api"},
        )
        self.assertEqual(len(chain), 5)
        rec = record('{"timestamp":"2026-02-11T09:00:00Z","level":"info","service":"api","msg":"request done"}')
        self.assertTrue(chain.matches(rec))
        self.assertFalse(chain.matches(record('{"timestamp":"2026-02-11T09:00:00Z","level":"info","service":"api","msg":"request health"}')))

    def test_string_window_is_parsed_relative_to_now(self) -> None:
        chain = build_chain(since="1h")
        self.assertEqual(len(chain), 1)
        recent = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertTrue(chain.matches(record(f"{recent} INFO recent")))
        self.assertFalse(chain.matches(record("2020-01-01T00:00:00Z INFO ancient")))

    def test_empty_arguments_make_an_empty_chain(self) -> None:
        self.assertEqual(len(build_chain()), 0)


class ParseSinceTests(unittest.TestCase):
    def test_durations(self) -> None:
        cases = {"15m": 900, "2h": 7200, "7d": 604800, "1w": 604800, "90s": 90}
        for spec, seconds in cases.items():
            with self.subTest(spec=spec):
                self.assertEqual(parse_since(spec, now=NOW), NOW - timedelta(seconds=seconds))

    def test_absolute_iso(self) -> None:
        self.assertEqual(parse_since("2026-02-11T09:00:00Z"), datetime(2026, 2, 11, 9, 0, tzinfo=UTC))

    def test_naive_absolute_is_utc(self) -> None:
        self.assertEqual(parse_since("2026-02-11 09:00"), datetime(2026, 2, 11, 9, 0, tzinfo=UTC))

    def test_invalid_and_empty(self) -> None:
        with self.assertRaises(FilterError):
            parse_since("yesterday")
        with self.assertRaises(FilterError):
            parse_since("  ")

    def test_field_filter_spec(self) -> None:
        self.assertEqual(parse_field_filter("service=api"), ("service", "api"))
        self.assertEqual(parse_field_filter("n = 3 "), ("n", "3"))
        with self.assertRaises(FilterError):
            parse_field_filter("service")
        with self.assertRaises(FilterError):
            parse_field_filter("=api")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
