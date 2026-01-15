"""Tests for ``logtail.parsing``: detection, timestamps, levels, messages."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime

from logtail.levels import DEBUG, ERROR, FATAL, INFO, UNKNOWN, WARN
from logtail.parsing import (
    NO_MESSAGE,
    LogRecord,
    detect_format,
    extract_level,
    extract_message,
    extract_timestamp,
    parse_line,
    parse_lines,
)

YEAR = 2026


def iso(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


