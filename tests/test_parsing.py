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


class TimestampTests(unittest.TestCase):
    def test_iso_with_z(self) -> None:
        self.assertEqual(extract_timestamp("2026-02-11T09:00:01Z INFO x"), iso("2026-02-11T09:00:01Z"))

    def test_iso_with_offset(self) -> None:
        moment = extract_timestamp("2026-02-11T09:00:01+02:00 WARN x")
        self.assertIsNotNone(moment)
        self.assertEqual(moment.tzinfo, UTC)
        self.assertEqual(moment.hour, 7)

    def test_comma_fraction_and_space_separator(self) -> None:
        self.assertEqual(
            extract_timestamp("2026-02-11 09:00:06,123 CRITICAL boom"),
            datetime(2026, 2, 11, 9, 0, 6, 123_000, tzinfo=UTC),
        )

    def test_json_timestamp_keys(self) -> None:
        for key in ("timestamp", "time", "ts", "@timestamp", "eventTime"):
            with self.subTest(key=key):
                fields = {key: "2026-02-11T09:00:01Z", "msg": "x"}
                self.assertEqual(extract_timestamp("{}", fields), iso("2026-02-11T09:00:01Z"))

    def test_json_epoch_seconds_millis_and_float(self) -> None:
        seconds = 1_770_800_408
        expected = datetime.fromtimestamp(seconds, tz=UTC)
        self.assertEqual(extract_timestamp("", {"ts": seconds}), expected)
        self.assertEqual(extract_timestamp("", {"ts": seconds * 1000}), expected)
        self.assertEqual(extract_timestamp("", {"ts": float(seconds) + 0.5}).second, 8)
        self.assertEqual(extract_timestamp("", {"ts": seconds * 1_000_000}), expected)

    def test_epoch_rejects_implausible_numbers(self) -> None:
        self.assertIsNone(extract_timestamp("", {"ts": 12}))
        self.assertIsNone(extract_timestamp("", {"ts": 99_999_999_999_999_999}))

    def test_epoch_ignores_booleans(self) -> None:
        self.assertIsNone(extract_timestamp("", {"ts": True}))

    def test_apache_access_log(self) -> None:
        moment = extract_timestamp('127.0.0.1 - - [11/Feb/2026:09:00:04 +0000] "GET / HTTP/1.1"')
        self.assertEqual(moment, datetime(2026, 2, 11, 9, 0, 4, tzinfo=UTC))

    def test_syslog_needs_a_year(self) -> None:
        text = "Feb 11 09:00:03 host app: boom"
        self.assertEqual(extract_timestamp(text, default_year=YEAR), datetime(2026, 2, 11, 9, 0, 3))
        self.assertIsNone(extract_timestamp(text))

    def test_date_only(self) -> None:
        self.assertEqual(extract_timestamp("2026-02-11 INFO start"), iso("2026-02-11T00:00:00Z"))

    def test_no_timestamp(self) -> None:
        self.assertIsNone(extract_timestamp("nothing to see here"))


class LevelTests(unittest.TestCase):
    def test_text_levels(self) -> None:
        self.assertEqual(extract_level("2026-02-11T09:00:01Z WARN disk"), WARN)
        self.assertEqual(extract_level("[2026-02-11 09:00:07] [INFO] warm"), INFO)
        self.assertEqual(extract_level("level=error msg=x"), ERROR)

    def test_java_and_go_spellings(self) -> None:
        self.assertEqual(extract_level("2026-02-11 09:00:00 SEVERE broken"), ERROR)
        self.assertEqual(extract_level("2026-02-11 09:00:00 panic recovered"), FATAL)

    def test_json_level_keys(self) -> None:
        self.assertEqual(extract_level("{}", {"level": "warning"}), WARN)
        self.assertEqual(extract_level("{}", {"severity": "ERR"}), ERROR)
        self.assertEqual(extract_level("{}", {"levelname": "DEBUG"}), DEBUG)

    def test_numeric_python_levels(self) -> None:
        self.assertEqual(extract_level("{}", {"level": 10}), DEBUG)
        self.assertEqual(extract_level("{}", {"level": 40}), ERROR)
        self.assertEqual(extract_level("{}", {"level": 25}), UNKNOWN)

    def test_dotted_json_level(self) -> None:
        self.assertEqual(extract_level("{}", {"log": {"level": "error"}}), ERROR)

    def test_unknown_when_absent(self) -> None:
        self.assertEqual(extract_level("nothing here"), UNKNOWN)
        self.assertEqual(extract_level("{}", {}), UNKNOWN)


class MessageTests(unittest.TestCase):
    def test_plain_message_drops_time_and_level(self) -> None:
        self.assertEqual(
            extract_message("2026-02-11T09:00:01Z INFO  service started pid=1"),
            "service started pid=1",
        )
        self.assertEqual(extract_message("2026-02-11T09:00:05Z WARN - retrying"), "retrying")

    def test_json_message_keys(self) -> None:
        self.assertEqual(extract_message("", {"msg": "hello"}), "hello")
        self.assertEqual(extract_message("", {"message": "hello"}), "hello")

    def test_json_structured_message_is_serialised(self) -> None:
        self.assertEqual(extract_message("", {"message": {"a": 1}}), '{"a":1}')

    def test_json_without_message_uses_fallback(self) -> None:
        self.assertEqual(extract_message("{}", {"a": 1}, is_json=True), NO_MESSAGE)

    def test_syslog_message(self) -> None:
        self.assertEqual(
            extract_message("Feb 11 09:00:03 host app[123]: ERROR failed"),
            "host app[123]: failed",
        )


class ParseLineTests(unittest.TestCase):
    def test_plain_record(self) -> None:
        record = parse_line("2026-02-11T09:00:01Z INFO started", 7, default_year=YEAR)
        self.assertEqual(record.line_no, 7)
        self.assertEqual(record.level, INFO)
        self.assertEqual(record.message, "started")
        self.assertEqual(record.timestamp, iso("2026-02-11T09:00:01Z"))
        self.assertFalse(record.is_json)
        self.assertFalse(record.malformed)

    def test_json_record(self) -> None:
        line = json.dumps(
            {
                "timestamp": "2026-02-11T09:00:02.250Z",
                "level": "warning",
                "message": "disk almost full",
                "disk": "/dev/sda1",
            }
        )
        record = parse_line(line, 1)
        self.assertTrue(record.is_json)
        self.assertEqual(record.level, WARN)
        self.assertEqual(record.message, "disk almost full")
        self.assertEqual(record.field("disk"), "/dev/sda1")
        self.assertTrue(record.has_field("disk"))
        self.assertFalse(record.has_field("nope"))

    def test_nested_field_lookup(self) -> None:
        record = parse_line('{"log": {"level": "error"}, "msg": "down"}')
        self.assertEqual(record.level, ERROR)
        self.assertEqual(record.field("log.level"), "error")
        self.assertIsNone(record.field("log.missing"))

    def test_malformed_lines_are_tolerated(self) -> None:
        for line in ('{"broken": ', "total garbage", "", "   "):
            with self.subTest(line=line):
                record = parse_line(line)
                self.assertTrue(record.malformed)
                self.assertEqual(record.level, UNKNOWN)
                self.assertIsNone(record.timestamp)

    def test_json_without_level_or_time_is_not_malformed(self) -> None:
        record = parse_line('{"msg": "hello", "x": 1}')
        self.assertFalse(record.malformed)
        self.assertTrue(record.is_json)
        self.assertEqual(record.level, UNKNOWN)

    def test_bom_is_stripped(self) -> None:
        record = parse_line('\ufeff{"level":"info","msg":"x"}')
        self.assertTrue(record.is_json)

    def test_to_dict_is_json_serialisable(self) -> None:
        record = parse_line('{"timestamp":"2026-02-11T09:00:02Z","level":"info","msg":"x","n":1}')
        payload = json.loads(json.dumps(record.to_dict()))
        self.assertEqual(payload["level"], INFO)
        self.assertEqual(payload["timestamp"], "2026-02-11T09:00:02+00:00")
        self.assertEqual(payload["fields"]["n"], 1)

    def test_parse_lines_numbers_from_start(self) -> None:
        records = list(parse_lines(["a", "b", "c"], start=10))
        self.assertEqual([record.line_no for record in records], [10, 11, 12])

    def test_record_is_immutable(self) -> None:
        record = LogRecord(line_no=1, raw="x")
        with self.assertRaises(Exception):
            record.level = INFO  # type: ignore[misc]


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
