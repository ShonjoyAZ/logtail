"""End-to-end tests for the ``logtail`` command line."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from logtail import __version__

from .support import data_path, read_lines, run_cli

SOURCE = "tests/data/"


def fixture(name: str) -> str:
    return str(data_path(name))


