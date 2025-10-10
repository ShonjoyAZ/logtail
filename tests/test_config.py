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


