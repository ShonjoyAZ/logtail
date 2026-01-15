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


class DetectFormatTests(unittest.TestCase):
    def test_json_object(self) -> None:
        self.assertEqual(detect_format('{"a": 1}'), "json")

    def test_plain_and_broken_json(self) -> None:
        self.assertEqual(detect_format("just text"), "plain")
        self.assertEqual(detect_format('{"a": '), "plain")
        self.assertEqual(detect_format("[1, 2, 3]"), "plain")
        self.assertEqual(detect_format("   "), "plain")

    def test_bom_is_ignored(self) -> None:
        self.assertEqual(detect_format('\ufeff{"a": 1}'), "json")


