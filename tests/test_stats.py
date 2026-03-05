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


