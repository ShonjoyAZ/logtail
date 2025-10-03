"""End-to-end tests for the ``logtail`` command line."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from logtail import __version__

from .support import data_path, read_lines, run_cli

SOURCE = "tests/data/"


def fixture(name: str) -> str:
    return str(data_path(name))


class StatsCommandTests(unittest.TestCase):
    def test_plain_report(self) -> None:
        code, out, err = run_cli(["stats", "--width", "90", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("logtail 24 records", out)
        for heading in ("summary", "levels", "per minute", "top 10 messages"):
            self.assertIn(heading, out)
        self.assertIn("INFO", out)
        self.assertNotIn("\x1b[", out)

    def test_json_output(self) -> None:
        code, out, _ = run_cli(["stats", "--json-out", fixture("clean.log")])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["total"], 24)
        self.assertEqual(payload["scanned"], 24)
        self.assertEqual(payload["levels"], {"DEBUG": 4, "INFO": 14, "WARN": 4, "ERROR": 2})
        self.assertEqual(payload["filters"], "no filters")
        self.assertEqual(payload["minutes"][0]["total"], 24)
        self.assertEqual(payload["json_lines"], 0)

    def test_json_lines_fixture(self) -> None:
        code, out, _ = run_cli(["stats", "--json-out", fixture("app.jsonl")])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["total"], 18)
        self.assertEqual(payload["json_lines"], 18)
        self.assertEqual(payload["levels"], {"DEBUG": 2, "INFO": 9, "WARN": 4, "ERROR": 3})
        self.assertEqual(payload["top"][0], {"message": "request completed", "count": 8})

    def test_level_filter(self) -> None:
        code, out, _ = run_cli(["stats", "--json-out", "--level", "warn", fixture("clean.log")])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["total"], 6)
        self.assertEqual(set(payload["levels"]), {"WARN", "ERROR"})
        self.assertEqual(payload["scanned"], 24)
        self.assertIn("level>=WARN", payload["filters"])

    def test_grep_and_exclude(self) -> None:
        lines = read_lines("clean.log")
        expected = sum("orders" in line for line in lines)
        code, out, _ = run_cli(["stats", "--json-out", "--grep", "orders", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["total"], expected)

        code, out, _ = run_cli(
            ["stats", "--json-out", "--grep", "health", "--exclude", "200", fixture("clean.log")]
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["total"], 0)

    def test_since_window(self) -> None:
        lines = read_lines("clean.log")
        since = "2026-02-11T09:00:20Z"
        expected = sum(line[:20] >= since[:19] for line in lines)
        code, out, _ = run_cli(["stats", "--json-out", "--since", since, fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["total"], expected)

    def test_field_filter(self) -> None:
        code, out, _ = run_cli(
            ["stats", "--json-out", "--field", "service=api", fixture("app.jsonl")]
        )
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["total"], 9)
        self.assertIn("field[service]=api", payload["filters"])

    def test_narrow_width_never_overflows(self) -> None:
        code, out, _ = run_cli(["stats", "--width", "40", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertLessEqual(max(len(line) for line in out.splitlines()), 40)

    def test_stdin(self) -> None:
        code, out, _ = run_cli(
            ["stats", "--json-out", "-"],
            stdin="2026-02-11T09:00:00Z ERROR boom\n2026-02-11T09:00:01Z INFO ok\n",
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["total"], 2)

    def test_missing_file(self) -> None:
        code, out, err = run_cli(["stats", "/nope/missing.log"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot read", err)

    def test_bad_level(self) -> None:
        code, _, err = run_cli(["stats", "--level", "chatty", fixture("clean.log")])
        self.assertEqual(code, 2)
        self.assertIn("unknown log level", err)

    def test_bad_regex(self) -> None:
        code, _, err = run_cli(["stats", "--grep", "([", fixture("clean.log")])
        self.assertEqual(code, 2)
        self.assertIn("invalid regex", err)

    def test_bad_since(self) -> None:
        code, _, err = run_cli(["stats", "--since", "yesterday", fixture("clean.log")])
        self.assertEqual(code, 2)
        self.assertIn("cannot parse time", err)

    def test_print_config(self) -> None:
        code, out, _ = run_cli(["stats", "--print-config", "--level", "debug", "--width", "80"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["level"], "debug")
        self.assertEqual(payload["width"], 80)


class TopCommandTests(unittest.TestCase):
    def test_plain(self) -> None:
        code, out, _ = run_cli(["top", "--top", "2", "--width", "90", fixture("app.jsonl")])
        self.assertEqual(code, 0)
        rows = [line for line in out.splitlines() if "request completed" in line]
        self.assertEqual(len(rows), 1)
        self.assertIn("request completed", out)
        self.assertNotIn("job claimed", out)

    def test_json(self) -> None:
        code, out, _ = run_cli(["top", "--top", "1", "--json-out", fixture("app.jsonl")])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["top"], [{"message": "request completed", "count": 8}])

    def test_no_match_exit_code(self) -> None:
        code, out, _ = run_cli(["top", "--grep", "zzz", fixture("app.jsonl")])
        self.assertEqual(code, 1)
        self.assertIn("no messages recorded", out)


class LevelsCommandTests(unittest.TestCase):
    def test_counts(self) -> None:
        code, out, _ = run_cli(["levels", "--width", "80", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertIn("DEBUG", out)
        self.assertIn("levels: debug=4 info=14 warn=4 error=2", out)

    def test_json(self) -> None:
        code, out, _ = run_cli(["levels", "--json-out", fixture("mixed.log")])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["total"], 11)
        self.assertEqual(payload["levels"]["FATAL"], 1)
        self.assertEqual(payload["levels"]["UNKNOWN"], 1)

    def test_list(self) -> None:
        code, out, _ = run_cli(["levels", "--list"])
        self.assertEqual(code, 0)
        self.assertIn("SPELLINGS", out)
        self.assertIn("warning", out)
        self.assertIn("FATAL", out)


class FilterCommandTests(unittest.TestCase):
    def test_prints_matching_lines(self) -> None:
        code, out, _ = run_cli(["filter", "--level", "error", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn("payment gateway", out)

    def test_count_matches_grep(self) -> None:
        lines = read_lines("clean.log")
        expected = sum("slow query" in line for line in lines)
        code, out, _ = run_cli(["filter", "--grep", "slow query", "--count", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(expected))

    def test_no_match(self) -> None:
        code, out, _ = run_cli(["filter", "--grep", "definitely-not-here", fixture("clean.log")])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")

    def test_json_records(self) -> None:
        code, out, _ = run_cli(
            ["filter", "--level", "error", "--json-out", fixture("app.jsonl")]
        )
        self.assertEqual(code, 0)
        records = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(len(records), 3)
        self.assertTrue(all(record["level"] == "ERROR" for record in records))
        self.assertEqual(records[0]["fields"]["service"], "mailer")

    def test_exclude(self) -> None:
        code, out, _ = run_cli(["filter", "--grep", "GET", "--exclude", "health", fixture("clean.log")])
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines())
        self.assertNotIn("health", out)


class FollowCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_count_stops_after_n_lines(self) -> None:
        log = self.dir / "app.log"
        log.write_text(
            "2026-02-11T09:00:00Z INFO one\n"
            "2026-02-11T09:00:01Z INFO two\n"
            "2026-02-11T09:00:02Z INFO three\n",
            encoding="utf-8",
        )
        code, out, _ = run_cli(
            ["follow", "--from-start", "--count", "2", "--no-stats", "--no-color", str(log)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn("INFO one", out)

    def test_filters_apply_in_follow(self) -> None:
        log = self.dir / "app.log"
        log.write_text(
            "2026-02-11T09:00:00Z INFO skip me\n"
            "2026-02-11T09:00:01Z ERROR keep me\n",
            encoding="utf-8",
        )
        code, out, _ = run_cli(
            ["follow", "--from-start", "--count", "1", "--no-stats", "--level", "error", str(log)]
        )
        self.assertEqual(code, 0)
        self.assertIn("ERROR keep me", out)
        self.assertNotIn("skip me", out)

    def test_stdin_is_rejected(self) -> None:
        code, _, err = run_cli(["follow", "-"])
        self.assertEqual(code, 2)
        self.assertIn("real files", err)


class EntryPointTests(unittest.TestCase):
    def test_version(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            run_cli(["--version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(__version__, "1.3.0")

    def test_no_subcommand_prints_help(self) -> None:
        code, out, _ = run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("usage: logtail", out)

    def test_csv_like_text_is_tolerated(self) -> None:
        code, out, _ = run_cli(
            ["stats", "--json-out", "-"],
            stdin="a,b,c\n1,2,3\n",
        )
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["malformed"], 2)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
