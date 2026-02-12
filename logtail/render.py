"""Terminal rendering: tables, bars, colour and narrow-width fallbacks.

Everything returns ``str`` so it can be printed, logged or captured by tests.
Colour is opt-in through :class:`Palette`; when it is disabled the output is
byte-for-byte plain ASCII/Unicode with no escape codes.  Every renderer takes a
``width`` and degrades gracefully: bars shrink, then columns disappear, and the
table still fits an 80-column terminal.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Iterable, Mapping, Sequence

from .aggregate import Snapshot
from .levels import ERROR, FATAL, INFO, TRACE, UNKNOWN, WARN
from datetime import datetime

RESET = "\x1b[0m"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

LEVEL_CODES: dict[str, str] = {
    TRACE: "90",
    "DEBUG": "36",
    INFO: "32",
    WARN: "33",
    ERROR: "31",
    FATAL: "1;31",
    UNKNOWN: "90",
}

BAR_FULL = "█"
BAR_EMPTY = "░"
MIN_WIDTH = 24
MAX_WIDTH = 200
MAX_TIMELINE_BARS = 20


class Palette:
    """ANSI colour helper that can be switched off entirely."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def paint(self, code: str, text: str) -> str:
        """Wrap ``text`` in an ANSI code when colour is enabled."""
        if not self.enabled or not code:
            return text
        return f"\x1b[{code}m{text}{RESET}"

    def level(self, level: str, text: str | None = None) -> str:
        """Colour a level name (or any text) with that level's colour."""
        return self.paint(LEVEL_CODES.get(level, "0"), text if text is not None else level)

    def bold(self, text: str) -> str:
        """Bold text."""
        return self.paint("1", text)

    def dim(self, text: str) -> str:
        """Dim text, used for headers and hints."""
        return self.paint("2", text)

    def good(self, text: str) -> str:
        """Green text."""
        return self.paint("32", text)

    def warn(self, text: str) -> str:
        """Yellow text."""
        return self.paint("33", text)

    def bad(self, text: str) -> str:
        """Red text."""
        return self.paint("31", text)


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences."""
    return ANSI_RE.sub("", text)


def visible_width(text: str) -> int:
    """Length of ``text`` ignoring colour codes."""
    return len(strip_ansi(text))


def truncate(text: str, width: int) -> str:
    """Hard-truncate to ``width`` visible characters with an ellipsis."""
    if width <= 0:
        return ""
    if visible_width(text) <= width:
        return text
    plain = strip_ansi(text)
    if width == 1:
        return "…"
    return plain[: width - 1] + "…"


def pad(text: str, width: int, *, right: bool = False) -> str:
    """Pad ``text`` to ``width`` visible characters."""
    gap = max(0, width - visible_width(text))
    if right:
        return " " * gap + truncate(text, width)
    return truncate(text, width) + " " * gap


def resolve_width(
    explicit: int | None,
    *,
    default: int = 100,
    minimum: int = MIN_WIDTH,
    maximum: int = MAX_WIDTH,
) -> int:
    """Width to render at: explicit value, else the terminal, clamped."""
    width = explicit if explicit else shutil.get_terminal_size((default, 24)).columns
    return max(minimum, min(maximum, int(width)))


def bar(value: float, maximum: float, width: int = 20) -> str:
    """A proportional bar, empty when ``value`` is zero."""
    if width <= 0:
        return ""
    if maximum <= 0 or value <= 0:
        return BAR_EMPTY * width
    filled = max(1, round(value / maximum * width))
    filled = min(width, filled)
    return BAR_FULL * filled + BAR_EMPTY * (width - filled)


def _column_widths(headers: Sequence[str], rows: Sequence[Sequence[str]], limit: int) -> list[int]:
    widths = [visible_width(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], visible_width(cell))
    while sum(widths) + 2 * (len(widths) - 1) > limit:
        widest = max(range(len(widths)), key=lambda index: widths[index])
        if widths[widest] <= 4:
            break
        widths[widest] -= 1
    return widths


def table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    width: int = 100,
    align_right: Iterable[int] = (),
    palette: Palette | None = None,
    separator: bool = True,
) -> str:
    """Left-aligned table with an underline header, shrunk to fit ``width``."""
    palette = palette or Palette(False)
    right = set(align_right)
    widths = _column_widths(headers, rows, width)
    last = len(widths) - 1

    def cell(text: str, index: int) -> str:
        if index == last:
            return truncate(text, widths[index])
        return pad(text, widths[index], right=index in right)

    header = "  ".join(cell(name, index) for index, name in enumerate(headers))
    lines = [palette.bold(header)]
    if separator:
        lines.append(palette.dim("  ".join("─" * widths[index] for index in range(len(widths)))))
    for row in rows:
        lines.append("  ".join(cell(text, index) for index, text in enumerate(row)))
    return "\n".join(lines)


def section(title: str, palette: Palette | None = None, *, width: int = 44) -> str:
    """A dim section heading, padded to ``width``."""
    palette = palette or Palette(False)
    prefix = f"── {title} "
    return palette.dim(prefix + "─" * max(2, width - len(prefix)))


def render_header(
    sources: Sequence[str],
    snapshot: Snapshot,
    *,
    width: int = 100,
    palette: Palette | None = None,
) -> str:
    """One-line banner naming the inputs and the record count."""
    palette = palette or Palette(False)
    origin = ", ".join(sources) if sources else "stdin"
    prefix = f" {snapshot.total} records from "
    room = max(8, width - visible_width(prefix) - len("logtail"))
    return palette.bold("logtail") + prefix + truncate(origin, room)


def format_timestamp(moment: datetime) -> str:
    """``2026-02-11 09:00:01`` (milliseconds when present, no offset)."""
    text = moment.strftime("%Y-%m-%d %H:%M:%S")
    if moment.microsecond:
        text += f".{moment.microsecond // 1000:03d}"
    return text


def render_facts(snapshot: Snapshot, *, width: int = 100, palette: Palette | None = None) -> str:
    """Key/value summary: volumes, span, rate and sampled percentiles."""
    palette = palette or Palette(False)
    first = format_timestamp(snapshot.first) if snapshot.first else "—"
    last = format_timestamp(snapshot.last) if snapshot.last else "—"
    gaps = snapshot.gaps
    sizes = snapshot.message_bytes
    gap_text = f"p50 {gaps.p50:.2f}s  p99 {gaps.p99:.2f}s" if gaps.count else "—"
    size_text = f"p50 {sizes.p50:.0f}B  p99 {sizes.p99:.0f}B" if sizes.count else "—"
    facts = [
        ("records", f"{snapshot.total:,}"),
        ("matched", f"{snapshot.matched:,}"),
        ("malformed", f"{snapshot.malformed:,}"),
        ("json/plain", f"{snapshot.json_lines:,}/{snapshot.plain_lines:,}"),
        ("span", snapshot.span_label),
        ("rate", f"{snapshot.rate:.2f}/s"),
        ("first (UTC)", first),
        ("last (UTC)", last),
        ("message size", size_text),
        ("event gap", gap_text),
    ]
    label_width = 13
    value_width = 24
    if width < 2 * (label_width + value_width) + 2:
        return "\n".join(
            palette.dim(pad(label, label_width)) + value for label, value in facts
        )
    lines = []
    for index in range(0, len(facts), 2):
        left_label, left_value = facts[index]
        right_label, right_value = facts[index + 1] if index + 1 < len(facts) else ("", "")
        lines.append(
            palette.dim(pad(left_label, label_width))
            + pad(left_value, value_width)
            + palette.dim(pad(right_label, label_width))
            + right_value
        )
    return "\n".join(lines)


def render_levels(
    snapshot: Snapshot,
    *,
    width: int = 100,
    palette: Palette | None = None,
    show_bar: bool | None = None,
) -> str:
    """Level table with counts, share and a proportional bar."""
    palette = palette or Palette(False)
    if not snapshot.levels:
        return palette.dim("no levels recorded")
    draw_bar = (width >= 60) if show_bar is None else show_bar
    bar_width = max(6, min(24, width - 34))
    maximum = max(snapshot.levels.values())
    headers = ["Level", "Count", "Share"]
    if draw_bar:
        headers.append("Bar")
    rows: list[list[str]] = []
    for level, count in snapshot.levels.items():
        row = [
            palette.level(level, pad(level, 7)),
            f"{count:,}",
            f"{snapshot.level_share(level):5.1f}%",
        ]
        if draw_bar:
            row.append(palette.level(level, bar(count, maximum, bar_width)))
        rows.append(row)
    align = {1, 2}
    return table(headers, rows, width=width, align_right=align, palette=palette)


def render_top(
    snapshot: Snapshot,
    *,
    width: int = 100,
    palette: Palette | None = None,
    limit: int | None = None,
) -> str:
    """Most frequent messages."""
    palette = palette or Palette(False)
    entries = snapshot.top if limit is None else snapshot.top[:limit]
    if not entries:
        return palette.dim("no messages recorded")
    maximum = max(count for _, count in entries)
    headers = ["Count", "Share"]
    if width >= 70:
        headers.append("Bar")
    headers.append("Message")
    bar_width = max(6, min(18, width - 60))
    rows: list[list[str]] = []
    for message, count in entries:
        share = f"{count / snapshot.total * 100:5.1f}%" if snapshot.total else "  0.0%"
        row = [f"{count:,}", share]
        if width >= 70:
            row.append(palette.dim(bar(count, maximum, bar_width)))
        row.append(message)
        rows.append(row)
    return table(headers, rows, width=width, align_right={0, 1}, palette=palette)


def render_timeline(
    snapshot: Snapshot,
    *,
    width: int = 100,
    palette: Palette | None = None,
    limit: int = MAX_TIMELINE_BARS,
) -> str:
    """Per-minute volume as a bar chart, newest minutes last."""
    palette = palette or Palette(False)
    buckets = snapshot.minutes
    if not buckets:
        return palette.dim("no timestamps to bucket")
    hidden = max(0, len(buckets) - limit)
    shown = buckets[-limit:] if hidden else buckets
    maximum = max(bucket.total for bucket in shown)
    bar_width = max(8, min(36, width - 18))
    rows = [
        [
            palette.dim(bucket.label),
            palette.dim(bar(bucket.total, maximum, bar_width)),
            f"{bucket.total:,}",
        ]
        for bucket in shown
    ]
    out = table(["minute", "volume", "n"], rows, width=width, align_right={2}, palette=palette, separator=False)
    if hidden:
        out += "\n" + palette.dim(f"({hidden} earlier minute(s) not shown)")
    return out


def render_report(
    snapshot: Snapshot,
    *,
    sources: Sequence[str] = (),
    width: int = 100,
    palette: Palette | None = None,
    top: int = 5,
) -> str:
    """Full stats view: header, facts, levels, timeline and top messages."""
    palette = palette or Palette(False)
    blocks = [
        render_header(sources, snapshot, width=width, palette=palette),
        "",
        section("summary", palette, width=width),
        render_facts(snapshot, width=width, palette=palette),
        "",
        section("levels", palette, width=width),
        render_levels(snapshot, width=width, palette=palette),
        "",
        section("per minute", palette, width=width),
        render_timeline(snapshot, width=width, palette=palette),
        "",
        section(f"top {top} messages", palette, width=width),
        render_top(snapshot, width=width, palette=palette, limit=top),
    ]
    if snapshot.messages_truncated:
        blocks.append(palette.dim("note: message table hit its distinct-message cap"))
    return "\n".join(blocks)


def render_json(snapshot: Snapshot, **extra: object) -> str:
    """Snapshot as indented JSON, with optional extra top-level keys."""
    payload = snapshot.to_dict()
    payload.update(extra)
    return json.dumps(payload, indent=2, sort_keys=False)


def render_lines_block(messages: Sequence[str], *, width: int = 100, palette: Palette | None = None) -> str:
    """Plain list of matching lines, truncated to the width."""
    palette = palette or Palette(False)
    if not messages:
        return palette.dim("no matching lines")
    return "\n".join(truncate(message, width) for message in messages)


def render_level_legend(palette: Palette | None = None) -> str:
    """Colour legend for the levels, quietest first."""
    palette = palette or Palette(False)
    return "  ".join(palette.level(level) for level in (TRACE, "DEBUG", INFO, WARN, ERROR, FATAL, UNKNOWN))


def level_breakdown(levels: Mapping[str, int]) -> str:
    """``info=12 warn=2`` style inline summary."""
    return " ".join(f"{level.lower()}={count}" for level, count in levels.items())
