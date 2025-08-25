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


class MinuteTests(unittest.TestCase):
    def test_truncates_to_the_minute_in_utc(self) -> None:
        moment = datetime(2026, 2, 11, 11, 4, 59, 123_456, tzinfo=timezone(timedelta(hours=2)))
        self.assertEqual(minute_of(moment), datetime(2026, 2, 11, 9, 4, tzinfo=UTC))

    def test_naive_values_are_utc(self) -> None:
        self.assertEqual(
            minute_of(datetime(2026, 2, 11, 9, 4, 59)), datetime(2026, 2, 11, 9, 4, tzinfo=UTC)
        )

    def test_label_and_bucket_dict(self) -> None:
        bucket = MinuteBucket(minute=T0, total=3, levels={"INFO": 3})
        self.assertEqual(bucket.label, "09:00")
        self.assertEqual(minute_label(T0 + timedelta(minutes=65)), "10:05")
        self.assertEqual(bucket.to_dict()["total"], 3)


class EwmaTests(unittest.TestCase):
    def test_alpha_one_tracks_the_instant_rate(self) -> None:
        rate = EwmaRate(alpha=1.0)
        self.assertEqual(rate.observe(T0), 0.0)
        self.assertEqual(rate.observe(T0 + timedelta(seconds=1)), 1.0)
        self.assertAlmostEqual(rate.observe(T0 + timedelta(seconds=3)), 0.5)

    def test_alpha_smooths(self) -> None:
        rate = EwmaRate(alpha=0.5)
        rate.observe(T0)
        self.assertAlmostEqual(rate.observe(T0 + timedelta(seconds=1)), 1.0)
        self.assertAlmostEqual(rate.observe(T0 + timedelta(seconds=3)), 0.75)

    def test_out_of_order_and_duplicate_timestamps_are_ignored(self) -> None:
        rate = EwmaRate(alpha=1.0)
        rate.observe(T0 + timedelta(seconds=5))
        rate.observe(T0 + timedelta(seconds=5))
        self.assertEqual(rate.value, 0.0)
        rate.observe(T0)
        self.assertEqual(rate.value, 0.0)

    def test_reset_and_validation(self) -> None:
        rate = EwmaRate(alpha=1.0)
        rate.observe(T0)
        rate.observe(T0 + timedelta(seconds=1))
        rate.reset()
        self.assertEqual(rate.value, 0.0)
        with self.assertRaises(ValueError):
            EwmaRate(alpha=0.0)


class TopMessageTests(unittest.TestCase):
    def test_ordering_and_tie_break(self) -> None:
        from collections import Counter

        counter = Counter({"beta": 2, "alpha": 2, "gamma": 5, "delta": 1})
        self.assertEqual(
            top_messages(counter, 3),
            (("gamma", 5), ("alpha", 2), ("beta", 2)),
        )
        self.assertEqual(top_messages(counter, 0), ())


class AggregatorTests(unittest.TestCase):
    def test_counts_and_level_order(self) -> None:
        aggregator = build(
            at(0, "info"),
            at(1, "warning"),
            at(2, "error"),
            at(3, "debug"),
            at(4, "info"),
        )
        snapshot = aggregator.snapshot()
        self.assertEqual(snapshot.total, 5)
        self.assertEqual(snapshot.levels, {"DEBUG": 1, "INFO": 2, "WARN": 1, "ERROR": 1})
        self.assertEqual(snapshot.error_count, 1)

    def test_minute_buckets(self) -> None:
        aggregator = build(at(0), at(30), at(61, "error"), at(62))
        buckets = aggregator.snapshot().minutes
        self.assertEqual([bucket.label for bucket in buckets], ["09:00", "09:01"])
        self.assertEqual([bucket.total for bucket in buckets], [2, 2])
        self.assertEqual(buckets[1].levels, {"INFO": 1, "ERROR": 1})

    def test_malformed_and_json_counts(self) -> None:
        aggregator = build(
            "total garbage",
            '{"timestamp":"2026-02-11T09:00:00Z","level":"info","msg":"hello"}',
            at(1),
        )
        snapshot = aggregator.snapshot()
        self.assertEqual(snapshot.malformed, 1)
        self.assertEqual(snapshot.json_lines, 1)
        self.assertEqual(snapshot.plain_lines, 2)
        self.assertEqual(snapshot.unknown, 1)

    def test_span_and_rate(self) -> None:
        snapshot = build(at(0), at(10)).snapshot()
        self.assertEqual(snapshot.span_seconds, 10.0)
        self.assertEqual(snapshot.span_label, "10s")
        self.assertGreater(snapshot.rate, 0.0)
        self.assertEqual(snapshot.gaps.count, 1)
        self.assertAlmostEqual(snapshot.gaps.p50, 10.0)

    def test_undated_records_are_counted_but_not_bucketed(self) -> None:
        aggregator = Aggregator()
        aggregator.add(parse_line("no structure"))
        snapshot = aggregator.snapshot()
        self.assertEqual(snapshot.total, 1)
        self.assertEqual(snapshot.minutes, ())
        self.assertIsNone(snapshot.first)
        self.assertEqual(snapshot.span_label, "—")

    def test_first_and_last_are_chronological(self) -> None:
        snapshot = build(at(30), at(0), at(15)).snapshot()
        self.assertEqual(snapshot.first, T0)
        self.assertEqual(snapshot.last, T0 + timedelta(seconds=30))

    def test_top_is_limited_and_ties_are_stable(self) -> None:
        snapshot = build(
            at(0, "info", "beta"),
            at(1, "info", "alpha"),
            at(2, "info", "beta"),
            at(3, "info", "alpha"),
            at(4, "info", "gamma"),
        ).snapshot()
        self.assertEqual(snapshot.top, (("alpha", 2), ("beta", 2), ("gamma", 1)))

    def test_top_limit_argument(self) -> None:
        snapshot = build(at(0, "info", "a"), at(1, "info", "b")).snapshot(top=1)
        self.assertEqual(len(snapshot.top), 1)

    def test_message_table_is_bounded(self) -> None:
        aggregator = Aggregator(max_messages=2)
        aggregator.add_all(parse_line(at(index, "info", f"message {index}"), index) for index in range(5))
        snapshot = aggregator.snapshot()
        self.assertTrue(snapshot.messages_truncated)
        self.assertEqual(len(snapshot.top), 2)
        self.assertEqual(snapshot.total, 5)

    def test_reset(self) -> None:
        aggregator = build(at(0), at(1))
        aggregator.reset()
        snapshot = aggregator.snapshot()
        self.assertEqual(snapshot.total, 0)
        self.assertEqual(snapshot.minutes, ())
        self.assertEqual(snapshot.top, ())

    def test_message_bytes_and_share(self) -> None:
        snapshot = build(at(0, "info", "abcd"), at(1, "error", "abcdefgh")).snapshot()
        self.assertEqual(snapshot.message_bytes.count, 2)
        self.assertEqual(snapshot.message_bytes.maximum, 8.0)
        self.assertEqual(snapshot.message_bytes.p50, 6.0)
        self.assertAlmostEqual(snapshot.level_share("ERROR"), 50.0)
        self.assertAlmostEqual(snapshot.ratio("ERROR"), 0.5)

    def test_to_dict_is_json_serialisable(self) -> None:
        snapshot = build(at(0), at(1, "error", "boom")).snapshot()
        payload = json.loads(json.dumps(snapshot.to_dict()))
        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["levels"]["ERROR"], 1)
        self.assertEqual(payload["top"][0]["message"], "boom")
        self.assertEqual(payload["first"], "2026-02-11T09:00:00+00:00")
        self.assertEqual(payload["minutes"][0]["total"], 2)

    def test_invalid_configuration(self) -> None:
        with self.assertRaises(ValueError):
            Aggregator(max_messages=0)


class DurationTests(unittest.TestCase):
    def test_format_duration(self) -> None:
        cases = {0.5: "500ms", 9: "9s", 95: "1m 35s", 3700: "1h 01m", 0: "0ms"}
        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertEqual(format_duration(seconds), expected)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
