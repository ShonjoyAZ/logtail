"""Bounded statistics: reservoir sampling and percentile estimation.

Live tails can run for days, so nothing here keeps every observation.  A
:class:`ReservoirSampler` keeps at most ``capacity`` values using Algorithm R,
which means the retained sample is uniform over the stream.  The random source
is seeded, so a run over the same input always produces the same percentiles.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

DEFAULT_CAPACITY = 512
DEFAULT_SEED = 0


def percentile(values: Sequence[float], p: float) -> float:
    """Linear-interpolated percentile (``p`` in 0..100).

    >>> percentile([1, 2, 3, 4], 50)
    2.5
    """
    if not values:
        raise ValueError("cannot take a percentile of no values")
    if not 0.0 <= p <= 100.0:
        raise ValueError(f"percentile out of range: {p}")
    ordered = sorted(float(value) for value in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * p / 100.0
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def percentiles(values: Sequence[float], points: Iterable[float]) -> dict[float, float]:
    """Percentiles for several ``points`` at once."""
    return {float(point): percentile(values, float(point)) for point in points}


@dataclass(frozen=True)
class NumericSummary:
    """Compact description of a sampled distribution."""

    count: int
    minimum: float
    maximum: float
    mean: float
    stdev: float
    p50: float
    p90: float
    p99: float

    def to_dict(self) -> dict[str, float | int]:
        """JSON-ready view."""
        return {
            "count": self.count,
            "min": round(self.minimum, 3),
            "max": round(self.maximum, 3),
            "mean": round(self.mean, 3),
            "stdev": round(self.stdev, 3),
            "p50": round(self.p50, 3),
            "p90": round(self.p90, 3),
            "p99": round(self.p99, 3),
        }


class ReservoirSampler:
    """Uniform bounded sample of a numeric stream, with running mean/variance."""

    def __init__(self, capacity: int = DEFAULT_CAPACITY, seed: int = DEFAULT_SEED) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self.seed = seed
        self._random = random.Random(seed)
        self._items: list[float] = []
        self.count = 0
        self._mean = 0.0
        self._m2 = 0.0

    def add(self, value: float) -> None:
        """Observe one value; keeps at most ``capacity`` of them."""
        number = float(value)
        self.count += 1
        delta = number - self._mean
        self._mean += delta / self.count
        self._m2 += delta * (number - self._mean)
        if len(self._items) < self.capacity:
            self._items.append(number)
            return
        index = self._random.randrange(self.count)
        if index < self.capacity:
            self._items[index] = number

    def extend(self, values: Iterable[float]) -> None:
        """Observe many values."""
        for value in values:
            self.add(value)

    @property
    def samples(self) -> tuple[float, ...]:
        """The retained values (insertion/sample order)."""
        return tuple(self._items)

    @property
    def mean(self) -> float:
        """Running mean over every observation, not just the sample."""
        return self._mean if self.count else 0.0

    @property
    def variance(self) -> float:
        """Unbiased sample variance, ``0.0`` for fewer than two values."""
        return self._m2 / (self.count - 1) if self.count > 1 else 0.0

    @property
    def stdev(self) -> float:
        """Square root of :attr:`variance`."""
        return self.variance**0.5

    def percentile(self, p: float) -> float:
        """Percentile of the retained sample."""
        return percentile(self._items, p)

    def summary(self) -> NumericSummary:
        """Summarise the retained sample (``count`` reflects the whole stream)."""
        if not self._items:
            return NumericSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        return NumericSummary(
            count=self.count,
            minimum=min(self._items),
            maximum=max(self._items),
            mean=self.mean,
            stdev=self.stdev,
            p50=self.percentile(50),
            p90=self.percentile(90),
            p99=self.percentile(99),
        )

    def __len__(self) -> int:
        return len(self._items)
