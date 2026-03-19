"""Shared helpers for the logtail test suite."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

from logtail.cli import main

DATA = Path(__file__).parent / "data"
SUBCOMMANDS = {"stats", "top", "levels", "filter", "follow"}


