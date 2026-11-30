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


class ViewTests(unittest.TestCase):
    def test_header(self) -> None:
        text = render_header(["app.log"], snapshot(), palette=Palette(False))
        self.assertIn("6 records", text)
        self.assertIn("app.log", text)
        self.assertIn("stdin", render_header([], snapshot(), palette=Palette(False)))

    def test_levels_table(self) -> None:
        text = render_levels(snapshot(), width=80, palette=Palette(False))
        self.assertIn("INFO", text)
        self.assertIn("66.7%", text)  # 4 of the 6 fixture records are INFO
        self.assertIn(BAR_FULL, text)
        narrow = render_levels(snapshot(), width=40, palette=Palette(False))
        self.assertNotIn("Bar", narrow)

    def test_top_table_respects_limit(self) -> None:
        text = render_top(snapshot(), width=80, palette=Palette(False), limit=1)
        self.assertIn("GET /api/orders 200 41ms", text)
        self.assertNotIn("payment gateway", text)

    def test_timeline_hides_old_buckets(self) -> None:
        text = render_timeline(snapshot(), width=80, palette=Palette(False), limit=2)
        self.assertIn("09:02", text)
        self.assertIn("earlier minute(s) not shown", text)

    def test_timeline_without_timestamps(self) -> None:
        aggregator = Aggregator()
        aggregator.add(parse_line("no time here"))
        self.assertIn("no timestamps", render_timeline(aggregator.snapshot()))

    def test_facts_two_columns_and_narrow(self) -> None:
        wide = render_facts(snapshot(), width=100, palette=Palette(False))
        self.assertIn("records", wide)
        self.assertIn("first (UTC)", wide)
        self.assertIn("2026-02-11 09:00:01", wide)
        narrow = render_facts(snapshot(), width=40, palette=Palette(False))
        self.assertIn("event gap", narrow)
        self.assertNotIn("matched      6    ", narrow)

    def test_facts_without_samples(self) -> None:
        aggregator = Aggregator()
        text = render_facts(aggregator.snapshot(), width=100, palette=Palette(False))
        self.assertIn("-", text)

    def test_report_sections(self) -> None:
        text = render_report(snapshot(), sources=["app.log"], width=90, palette=Palette(False), top=2)
        for heading in ("summary", "levels", "per minute", "top 2 messages"):
            self.assertIn(heading, text)

    def test_report_notes_truncated_messages(self) -> None:
        aggregator = Aggregator(max_messages=1)
        aggregator.add_all(parse_line(line, n) for n, line in enumerate(LINES, 1))
        text = render_report(aggregator.snapshot(), width=90, palette=Palette(False))
        self.assertIn("distinct-message cap", text)

    def test_json_output(self) -> None:
        payload = json.loads(render_json(snapshot(), scanned=6))
        self.assertEqual(payload["total"], 6)
        self.assertEqual(payload["scanned"], 6)
        self.assertEqual(payload["levels"]["INFO"], 4)

    def test_lines_block(self) -> None:
        self.assertIn("short", render_lines_block(["short line"])[:20])
        self.assertIn("no matching lines", render_lines_block([]))

    def test_section_and_breakdown(self) -> None:
        self.assertIn("levels", section("levels"))
        self.assertEqual(level_breakdown({"INFO": 3, "WARN": 1}), "info=3 warn=1")

    def test_format_timestamp(self) -> None:
        moment = Aggregator()
        moment.add(parse_line("2026-02-11T09:00:01.123Z INFO x"))
        self.assertEqual(format_timestamp(moment.snapshot().first), "2026-02-11 09:00:01.123")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
