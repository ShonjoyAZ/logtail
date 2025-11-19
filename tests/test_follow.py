"""Tests for ``logtail.follow``: tailing, rotation detection and shutdown."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from logtail.follow import FollowError, Follower, identity, tail_lines


class FollowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.log"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, text: str) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(text)


