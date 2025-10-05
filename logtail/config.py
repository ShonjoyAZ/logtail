"""Configuration from ``~/.config/logtail/config.toml`` plus CLI overrides.

The file mirrors the flags, so anything you type often can be made permanent::

    [filters]
    level = "warn"
    exclude = "healthcheck"
    since = "1h"

    [display]
    width = 100
    color = true

    [follow]
    poll = 0.5
    interval = 2.0
    from_start = false

``$LOGTAIL_CONFIG`` can point at another file, and
``$XDG_CONFIG_HOME`` is honoured.  An unreadable or invalid file is an error,
never a silent fallback: a config you did not intend is worse than none.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from .levels import UNKNOWN, normalize_level

CONFIG_ENV = "LOGTAIL_CONFIG"
APP_DIR = "logtail"
CONFIG_FILENAME = "config.toml"
DEFAULT_TOP = 10
DEFAULT_POLL = 0.25
DEFAULT_INTERVAL = 1.0


class ConfigError(ValueError):
    """Raised when the config file cannot be read or does not validate."""


