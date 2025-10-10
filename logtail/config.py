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


def parse_config(data: Mapping[str, Any], *, source: str = "<config>") -> Config:
    """Validate a parsed TOML mapping into a :class:`Config`."""
    filters = data.get("filters") or {}
    display = data.get("display") or {}
    follow = data.get("follow") or {}
    for name, section in (("filters", filters), ("display", display), ("follow", follow)):
        if not isinstance(section, Mapping):
            raise ConfigError(f"[{name}] in {source} must be a table")

    level = _as_str(filters.get("level", data.get("level")), "filters.level")
    if level is not None:
        normalized = normalize_level(level)
        if normalized == UNKNOWN:
            raise ConfigError(f"filters.level: unknown log level {level!r}")

    top = data.get("top")
    width = display.get("width", data.get("width"))
    count = follow.get("count", data.get("count"))
    poll = _as_float(follow.get("poll", DEFAULT_POLL), "follow.poll")
    interval = _as_float(follow.get("interval", DEFAULT_INTERVAL), "follow.interval")
    if poll < 0:
        raise ConfigError("follow.poll must not be negative")
    if interval <= 0:
        raise ConfigError("follow.interval must be positive")

    return Config(
        level=level,
        since=_as_str(filters.get("since", data.get("since")), "filters.since"),
        until=_as_str(filters.get("until", data.get("until")), "filters.until"),
        grep=_as_str(filters.get("grep", data.get("grep")), "filters.grep"),
        exclude=_as_str(filters.get("exclude", data.get("exclude")), "filters.exclude"),
        fields=_as_fields(filters.get("fields"), "filters.fields"),
        top=_as_int(DEFAULT_TOP if top is None else top, "top"),
        width=None if width is None else _as_int(width, "display.width"),
        color=_as_bool(display.get("color", data.get("color", True)), "display.color"),
        poll=poll,
        interval=interval,
        from_start=_as_bool(follow.get("from_start", False), "follow.from_start"),
        keep_undated=_as_bool(filters.get("keep_undated", False), "filters.keep_undated"),
        count=None if count is None else _as_int(count, "follow.count"),
    )


def load_config(
    path: str | os.PathLike[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> Config:
    """Read and validate the config file; a missing file means defaults."""
    target = Path(path).expanduser() if path is not None else config_path(env)
    try:
        raw = target.read_bytes()
    except FileNotFoundError:
        return Config()
    except OSError as exc:
        raise ConfigError(f"cannot read {target}: {exc}") from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"invalid TOML in {target}: {exc}") from exc
    return parse_config(data, source=str(target))


def merge(base: Config, overrides: Mapping[str, Any]) -> Config:
    """Apply CLI overrides; ``None`` means "not given on the command line"."""
    known = {entry.name for entry in fields(Config)}
    accepted = {key: value for key, value in overrides.items() if value is not None and key in known}
    if "level" in accepted:
        normalized = normalize_level(str(accepted["level"]))
        if normalized == UNKNOWN:
            raise ConfigError(f"unknown log level: {accepted['level']!r}")
    return replace(base, **accepted) if accepted else base


def sample_config() -> str:
    """The documented starter config, shipped for ``--print-config``."""
    return """# ~/.config/logtail/config.toml
[filters]
level = "info"
grep = ""
exclude = "healthcheck"
keep_undated = false

[display]
width = 100
color = true

[follow]
poll = 0.25
interval = 1.0
from_start = false
"""
