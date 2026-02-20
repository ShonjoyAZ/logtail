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


