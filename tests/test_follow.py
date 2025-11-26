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


class TailLinesTests(FollowTestCase):
    def test_last_lines(self) -> None:
        self.write("one\ntwo\nthree\n")
        self.assertEqual(tail_lines(self.path, 2), ["two", "three"])
        self.assertEqual(tail_lines(self.path, 10), ["one", "two", "three"])
        self.assertEqual(tail_lines(self.path, 0), [])

    def test_small_block_reads_multiple_chunks(self) -> None:
        self.write("".join(f"line {index}\n" for index in range(50)))
        self.assertEqual(tail_lines(self.path, 3, block=16), ["line 47", "line 48", "line 49"])

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            tail_lines(self.dir / "nope.log", 1)


class IdentityTests(FollowTestCase):
    def test_identity(self) -> None:
        self.assertIsNone(identity(self.path))
        self.write("x\n")
        first = identity(self.path)
        self.assertIsNotNone(first)
        self.assertEqual(first.size, 2)
        self.write("y\n")
        self.assertEqual(identity(self.path).inode, first.inode)


