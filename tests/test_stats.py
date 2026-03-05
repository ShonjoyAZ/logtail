"""Tests for ``logtail.stats``: percentiles and the reservoir sampler."""

from __future__ import annotations

import unittest

from logtail.stats import (
    DEFAULT_SEED,
    NumericSummary,
    ReservoirSampler,
    percentile,
    percentiles,
)


class PercentileTests(unittest.TestCase):
    def test_interpolation(self) -> None:
        values = [1, 2, 3, 4]
        self.assertEqual(percentile(values, 0), 1.0)
        self.assertEqual(percentile(values, 50), 2.5)
        self.assertEqual(percentile(values, 100), 4.0)
        self.assertEqual(percentile(values, 25), 1.75)

    def test_single_value(self) -> None:
        self.assertEqual(percentile([7], 99), 7.0)

    def test_unsorted_input(self) -> None:
        self.assertEqual(percentile([4, 1, 3, 2], 50), 2.5)

    def test_rejects_empty_and_out_of_range(self) -> None:
        with self.assertRaises(ValueError):
            percentile([], 50)
        with self.assertRaises(ValueError):
            percentile([1, 2], 101)
        with self.assertRaises(ValueError):
            percentile([1, 2], -1)

    def test_many_points(self) -> None:
        result = percentiles([1, 2, 3, 4], [50, 90])
        self.assertEqual(result, {50.0: 2.5, 90.0: 3.7})


