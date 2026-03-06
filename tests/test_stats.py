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


class ReservoirTests(unittest.TestCase):
    def test_capacity_is_respected(self) -> None:
        sampler = ReservoirSampler(capacity=10)
        sampler.extend(range(100))
        self.assertEqual(sampler.count, 100)
        self.assertEqual(len(sampler), 10)
        self.assertEqual(len(sampler.samples), 10)

    def test_same_seed_same_sample(self) -> None:
        first = ReservoirSampler(capacity=25, seed=7)
        second = ReservoirSampler(capacity=25, seed=7)
        first.extend(range(500))
        second.extend(range(500))
        self.assertEqual(first.samples, second.samples)

    def test_different_seed_differs(self) -> None:
        first = ReservoirSampler(capacity=25, seed=1)
        second = ReservoirSampler(capacity=25, seed=2)
        first.extend(range(500))
        second.extend(range(500))
        self.assertNotEqual(first.samples, second.samples)

    def test_running_mean_and_variance(self) -> None:
        sampler = ReservoirSampler(seed=DEFAULT_SEED)
        sampler.extend([2, 4, 4, 4, 5, 5, 7, 9])
        self.assertAlmostEqual(sampler.mean, 5.0)
        self.assertAlmostEqual(sampler.variance, 4.571428571428571)
        self.assertAlmostEqual(sampler.stdev, 2.138089935299395)

    def test_summary(self) -> None:
        sampler = ReservoirSampler()
        sampler.extend([1, 2, 3])
        summary = sampler.summary()
        self.assertIsInstance(summary, NumericSummary)
        self.assertEqual(summary.count, 3)
        self.assertEqual(summary.minimum, 1.0)
        self.assertEqual(summary.maximum, 3.0)
        self.assertAlmostEqual(summary.p50, 2.0)
        self.assertAlmostEqual(summary.mean, 2.0)

    def test_summary_of_empty(self) -> None:
        summary = ReservoirSampler().summary()
        self.assertEqual(summary.count, 0)
        self.assertEqual(summary.maximum, 0.0)

    def test_summary_to_dict(self) -> None:
        sampler = ReservoirSampler()
        sampler.extend([1.23456, 2.34567])
        payload = sampler.summary().to_dict()
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["min"], 1.235)

    def test_percentile_of_sample(self) -> None:
        sampler = ReservoirSampler()
        sampler.extend(range(1, 101))
        self.assertAlmostEqual(sampler.percentile(50), 50.5)
        self.assertAlmostEqual(sampler.percentile(99), 99.01)

    def test_invalid_capacity(self) -> None:
        with self.assertRaises(ValueError):
            ReservoirSampler(capacity=0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
