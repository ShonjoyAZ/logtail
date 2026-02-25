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


