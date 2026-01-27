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


