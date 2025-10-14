"""Tests for ``logtail.config``: discovery, TOML parsing and CLI merging."""

from __future__ import annotations

import tomllib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from logtail.config import (
    Config,
    ConfigError,
    config_path,
    load_config,
    merge,
    parse_config,
    sample_config,
)


class ConfigPathTests(unittest.TestCase):
    def test_explicit_env_wins(self) -> None:
        path = config_path({"LOGTAIL_CONFIG": "~/custom.toml", "XDG_CONFIG_HOME": "/tmp/xdg"})
        self.assertEqual(path, Path.home() / "custom.toml")

    def test_xdg_config_home(self) -> None:
        self.assertEqual(
            config_path({"XDG_CONFIG_HOME": "/tmp/xdg"}), Path("/tmp/xdg/logtail/config.toml")
        )

    def test_default_home(self) -> None:
        self.assertEqual(config_path({}), Path.home() / ".config/logtail/config.toml")


class LoadConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_missing_file_means_defaults(self) -> None:
        self.assertEqual(load_config(self.dir / "absent.toml"), Config())

    def test_full_file(self) -> None:
        path = self.dir / "config.toml"
        path.write_text(
            """
            [filters]
            level = "warn"
            since = "1h"
            grep = "timeout"
            exclude = "healthcheck"
            keep_undated = true

            [filters.fields]
            service = "api"
            attempts = 3

            [display]
            width = 96
            color = false

            [follow]
            poll = 0.5
            interval = 2
            from_start = true
            count = 5
            """,
            encoding="utf-8",
        )
        config = load_config(path)
        self.assertEqual(config.level, "warn")
        self.assertEqual(config.since, "1h")
        self.assertEqual(config.grep, "timeout")
        self.assertEqual(config.exclude, "healthcheck")
        self.assertTrue(config.keep_undated)
        self.assertEqual(dict(config.fields), {"service": "api", "attempts": "3"})
        self.assertEqual(config.width, 96)
        self.assertFalse(config.color)
        self.assertEqual(config.poll, 0.5)
        self.assertEqual(config.interval, 2.0)
        self.assertTrue(config.from_start)
        self.assertEqual(config.count, 5)

    def test_flat_keys_are_accepted(self) -> None:
        path = self.dir / "flat.toml"
        path.write_text('level = "error"\ntop = 3\nwidth = 80\n', encoding="utf-8")
        config = load_config(path)
        self.assertEqual((config.level, config.top, config.width), ("error", 3, 80))

    def test_invalid_toml(self) -> None:
        path = self.dir / "bad.toml"
        path.write_text("[filters\nlevel=", encoding="utf-8")
        with self.assertRaises(ConfigError):
            load_config(path)

    def test_non_utf8_file(self) -> None:
        path = self.dir / "binary.toml"
        path.write_bytes(b"\xff\xfe\x00")
        with self.assertRaises(ConfigError):
            load_config(path)


class ParseConfigTests(unittest.TestCase):
    def test_unknown_keys_are_ignored(self) -> None:
        config = parse_config({"nonsense": 1, "display": {"theme": "dark"}})
        self.assertEqual(config, Config())

    def test_invalid_level(self) -> None:
        with self.assertRaises(ConfigError):
            parse_config({"filters": {"level": "chatty"}})

    def test_invalid_types(self) -> None:
        cases = [
            {"top": "many"},
            {"top": True},
            {"display": {"width": "wide"}},
            {"display": {"color": "yes"}},
            {"filters": {"level": 3}},
            {"filters": {"fields": ["a"]}},
            {"filters": ["level"]},
            {"follow": {"poll": -1}},
            {"follow": {"interval": 0}},
        ]
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(ConfigError):
                    parse_config(data)

    def test_fields_scalars_are_stringified(self) -> None:
        config = parse_config({"filters": {"fields": {"ok": True, "n": 2.5}}})
        self.assertEqual(dict(config.fields), {"ok": "true", "n": "2.5"})

    def test_defaults(self) -> None:
        config = parse_config({})
        self.assertIsNone(config.level)
        self.assertEqual(config.top, 10)
        self.assertEqual(config.poll, 0.25)
        self.assertEqual(config.interval, 1.0)
        self.assertTrue(config.color)
        self.assertIsNone(config.width)


class MergeTests(unittest.TestCase):
    def test_none_overrides_are_ignored(self) -> None:
        base = Config(level="info", top=7)
        merged = merge(base, {"level": None, "width": None})
        self.assertEqual(merged, base)

    def test_values_win(self) -> None:
        merged = merge(Config(), {"level": "WARNING", "top": 3, "color": False, "fields": {"a": "b"}})
        self.assertEqual(merged.level, "WARNING")
        self.assertEqual(merged.top, 3)
        self.assertFalse(merged.color)
        self.assertEqual(dict(merged.fields), {"a": "b"})

    def test_unknown_override_keys_are_dropped(self) -> None:
        merged = merge(Config(), {"bogus": 1, "top": 2})
        self.assertEqual(merged.top, 2)

    def test_invalid_level(self) -> None:
        with self.assertRaises(ConfigError):
            merge(Config(), {"level": "chatty"})

    def test_sample_config_is_valid(self) -> None:
        data = tomllib.loads(sample_config())
        config = parse_config(data)
        self.assertEqual(config.level, "info")
        self.assertFalse(config.keep_undated)

    def test_to_dict_round_trip(self) -> None:
        config = Config(level="warn", fields={"service": "api"}, width=80)
        payload = config.to_dict()
        self.assertEqual(payload["level"], "warn")
        self.assertEqual(payload["fields"], {"service": "api"})
        self.assertEqual(payload["width"], 80)
        self.assertEqual(Config(**payload), config)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
