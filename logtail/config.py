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


@dataclass(frozen=True)
class Config:
    """Every knob logtail accepts, after merging file and CLI."""

    level: str | None = None
    since: str | None = None
    until: str | None = None
    grep: str | None = None
    exclude: str | None = None
    fields: Mapping[str, str] = field(default_factory=dict)
    top: int = DEFAULT_TOP
    width: int | None = None
    color: bool = True
    poll: float = DEFAULT_POLL
    interval: float = DEFAULT_INTERVAL
    from_start: bool = False
    keep_undated: bool = False
    count: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view, used by ``--json-out``."""
        return {
            "level": self.level,
            "since": self.since,
            "until": self.until,
            "grep": self.grep,
            "exclude": self.exclude,
            "fields": dict(self.fields),
            "top": self.top,
            "width": self.width,
            "color": self.color,
            "poll": self.poll,
            "interval": self.interval,
            "from_start": self.from_start,
            "keep_undated": self.keep_undated,
            "count": self.count,
        }


def config_path(env: Mapping[str, str] | None = None) -> Path:
    """Location of the config file, honouring ``LOGTAIL_CONFIG`` and XDG."""
    environment = os.environ if env is None else env
    explicit = environment.get(CONFIG_ENV)
    if explicit:
        return Path(explicit).expanduser()
    base = environment.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / APP_DIR / CONFIG_FILENAME


def _as_str(value: Any, key: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(f"{key} must be a string, got {type(value).__name__}")
    return value


def _as_int(value: Any, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{key} must be an integer, got {type(value).__name__}")
    return value


def _as_float(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{key} must be a number, got {type(value).__name__}")
    return float(value)


def _as_bool(value: Any, key: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{key} must be true or false, got {type(value).__name__}")
    return value


def _as_fields(value: Any, key: str) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ConfigError(f"{key} must be a table of key/value pairs")
    fields: dict[str, str] = {}
    for name, expected in value.items():
        if not isinstance(name, str) or not isinstance(expected, (str, int, float, bool)):
            raise ConfigError(f"{key}.{name} must be a scalar value")
        fields[name] = str(expected).lower() if isinstance(expected, bool) else str(expected)
    return fields


