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


class FollowerTests(FollowTestCase):
    def test_reads_from_start(self) -> None:
        self.write("one\ntwo\nthree\n")
        with Follower(self.path, from_start=True) as follower:
            self.assertEqual(follower.poll_once(), ["one", "two", "three"])
            self.assertEqual(follower.poll_once(), [])
            self.assertEqual(follower.lines_read, 3)

    def test_skips_history_by_default(self) -> None:
        self.write("old line\n")
        with Follower(self.path) as follower:
            self.assertEqual(follower.poll_once(), [])
            self.write("new line\n")
            self.assertEqual(follower.poll_once(), ["new line"])

    def test_partial_line_is_buffered(self) -> None:
        with Follower(self.path, from_start=True) as follower:
            self.write("abc")
            self.assertEqual(follower.poll_once(), [])
            self.write("def\n")
            self.assertEqual(follower.poll_once(), ["abcdef"])

    def test_windows_line_endings_and_blank_lines(self) -> None:
        self.write("a\r\n\r\nb\r\n")
        with Follower(self.path, from_start=True) as follower:
            self.assertEqual(follower.poll_once(), ["a", "", "b"])

    def test_rotation_by_replace(self) -> None:
        self.write("one\n")
        with Follower(self.path, from_start=True) as follower:
            self.assertEqual(follower.poll_once(), ["one"])
            replacement = self.dir / "replacement.log"
            replacement.write_text("two\n", encoding="utf-8")
            os.replace(replacement, self.path)
            self.assertEqual(follower.poll_once(), ["two"])
            self.assertEqual(follower.rotations, 1)

    def test_rotation_by_truncation(self) -> None:
        self.write("one\ntwo\n")
        with Follower(self.path, from_start=True) as follower:
            self.assertEqual(follower.poll_once(), ["one", "two"])
            self.path.write_text("three\n", encoding="utf-8")
            self.assertEqual(follower.poll_once(), ["three"])
            self.assertEqual(follower.rotations, 1)

    def test_waits_for_a_file_that_does_not_exist_yet(self) -> None:
        with Follower(self.path, from_start=True) as follower:
            self.assertEqual(follower.poll_once(), [])
            self.write("born\n")
            self.assertEqual(follower.poll_once(), ["born"])

    def test_bounded_partial_flush(self) -> None:
        with Follower(self.path, from_start=True, max_partial=8) as follower:
            self.write("0123456789abcdef")
            self.assertEqual(follower.poll_once(), ["01234567"])
            self.write("\n")
            self.assertEqual("".join(follower.poll_once()), "89abcdef")

    def test_replacement_characters_for_binary_garbage(self) -> None:
        self.path.write_bytes(b"\xff\xfe bad bytes\n")
        with Follower(self.path, from_start=True) as follower:
            lines = follower.poll_once()
        self.assertEqual(len(lines), 1)
        self.assertIn("bad bytes", lines[0])

    def test_tail_option_reads_the_end(self) -> None:
        self.write("one\ntwo\nthree\n")
        with Follower(self.path, tail=8) as follower:
            self.assertEqual(follower.poll_once(), ["three"])

    def test_follow_with_max_lines_and_stop(self) -> None:
        self.write("one\ntwo\nthree\n")
        with Follower(self.path, from_start=True) as follower:
            self.assertEqual(list(follower.follow(poll=0, max_lines=2)), ["one", "two"])
            follower.stop()
            self.assertEqual(list(follower.follow(poll=0)), [])

    def test_stop_hook_ends_the_loop(self) -> None:
        self.write("one\n")
        state = {"stop": False}
        with Follower(self.path, from_start=True, stop=lambda: state["stop"]) as follower:
            state["stop"] = True
            self.assertEqual(list(follower.follow(poll=0)), [])

    def test_closed_follower_raises(self) -> None:
        follower = Follower(self.path, from_start=True)
        follower.close()
        with self.assertRaises(FollowError):
            follower.poll_once()

    def test_invalid_chunk(self) -> None:
        with self.assertRaises(ValueError):
            Follower(self.path, chunk=0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
