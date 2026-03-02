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


