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


