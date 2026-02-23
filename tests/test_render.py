"""Tests for ``logtail.render``: colour, tables, bars and every view."""

from __future__ import annotations

import json
import unittest

from logtail.aggregate import Aggregator
from logtail.parsing import parse_line
from logtail.render import (
    BAR_EMPTY,
    BAR_FULL,
    Palette,
    bar,
    format_timestamp,
    level_breakdown,
    pad,
    render_facts,
    render_header,
    render_json,
    render_level_legend,
    render_levels,
    render_lines_block,
    render_report,
    render_timeline,
    render_top,
    resolve_width,
    section,
    strip_ansi,
    table,
    truncate,
    visible_width,
)

LINES = [
    "2026-02-11T09:00:01Z INFO  service started",
    "2026-02-11T09:00:02Z INFO  GET /api/orders 200 41ms",
    "2026-02-11T09:00:03Z WARN  slow query elapsed=1200ms",
    "2026-02-11T09:01:01Z ERROR payment gateway 502",
    "2026-02-11T09:02:01Z INFO  GET /api/orders 200 41ms",
    "2026-02-11T09:02:02Z INFO  GET /api/orders 200 41ms",
]


def snapshot(top: int = 5):
    aggregator = Aggregator(top=top)
    aggregator.add_all(parse_line(line, index) for index, line in enumerate(LINES, start=1))
    return aggregator.snapshot()


class ColourTests(unittest.TestCase):
    def test_palette_disabled_is_plain(self) -> None:
        palette = Palette(False)
        self.assertEqual(palette.level("ERROR", "ERROR"), "ERROR")
        self.assertEqual(palette.bold("x"), "x")
        self.assertEqual(palette.dim("x"), "x")

    def test_palette_enabled_wraps_and_strips(self) -> None:
        palette = Palette(True)
        painted = palette.level("ERROR")
        self.assertTrue(painted.startswith("\x1b["))
        self.assertEqual(strip_ansi(painted), "ERROR")
        self.assertEqual(visible_width(painted), 5)
        self.assertEqual(palette.good("ok"), "\x1b[32mok\x1b[0m")

    def test_unknown_level_has_a_colour(self) -> None:
        self.assertEqual(strip_ansi(Palette(True).level("UNKNOWN")), "UNKNOWN")

    def test_legend(self) -> None:
        self.assertIn("WARN", render_level_legend(Palette(False)))


class TextHelperTests(unittest.TestCase):
    def test_truncate(self) -> None:
        self.assertEqual(truncate("abcdef", 4), "abc…")
        self.assertEqual(truncate("abc", 10), "abc")
        self.assertEqual(truncate("abc", 0), "")
        self.assertEqual(truncate("abc", 1), "…")

    def test_truncate_with_ansi(self) -> None:
        self.assertEqual(truncate("\x1b[31mabcdef\x1b[0m", 4), "abc…")

    def test_pad(self) -> None:
        self.assertEqual(pad("ab", 5), "ab   ")
        self.assertEqual(pad("ab", 5, right=True), "   ab")
        self.assertEqual(pad("abcdef", 3), "ab…")

    def test_bar(self) -> None:
        self.assertEqual(bar(0, 10, 4), BAR_EMPTY * 4)
        self.assertEqual(bar(10, 10, 4), BAR_FULL * 4)
        self.assertEqual(bar(1, 100, 4), BAR_FULL + BAR_EMPTY * 3)
        self.assertEqual(bar(5, 0, 4), BAR_EMPTY * 4)
        self.assertEqual(bar(5, 10, 0), "")

    def test_resolve_width_clamps(self) -> None:
        self.assertEqual(resolve_width(50), 50)
        self.assertEqual(resolve_width(1), 24)
        self.assertEqual(resolve_width(10_000), 200)
        self.assertGreaterEqual(resolve_width(None, default=90), 24)


class TableTests(unittest.TestCase):
    def test_columns_align_and_fit(self) -> None:
        rendered = table(["Name", "Count"], [["alpha", "1"], ["b", "22"]], width=40)
        lines = rendered.splitlines()
        self.assertEqual(lines[0].rstrip(), "Name   Count")
        self.assertTrue(lines[1].startswith("─────"))
        self.assertEqual(lines[2], "alpha  1")
        self.assertLessEqual(max(len(line) for line in lines), 40)

    def test_narrow_width_truncates_cells(self) -> None:
        rendered = table(["A", "B"], [["x" * 40, "y" * 40]], width=30)
        for line in rendered.splitlines():
            self.assertLessEqual(len(line), 30)

    def test_right_alignment_and_no_trailing_space(self) -> None:
        rendered = table(["n", "label"], [["7", "x"], ["12", "y"]], width=20, align_right={0})
        lines = rendered.splitlines()
        self.assertEqual(lines[0], " n  label")
        self.assertEqual(lines[2], " 7  x")
        self.assertEqual(lines[3], "12  y")
        self.assertEqual(lines[-1][-1], "y")


