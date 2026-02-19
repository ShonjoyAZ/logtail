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


