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


