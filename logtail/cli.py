"""The ``logtail`` command line.

``logtail`` has five subcommands that share one set of filters::

    logtail stats  app.log      # volume, levels, per-minute chart, top messages
    logtail top    app.log      # most frequent messages
    logtail levels app.log      # distribution per level (and the alias table)
    logtail filter app.log      # matching lines, like a smart grep
    logtail follow app.log      # tail -f with rotation detection

Exit codes: ``0`` success, ``1`` no matching records, ``2`` usage or runtime
error.  Errors go to stderr, data goes to stdout, so everything composes with
pipes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from . import PROG, __version__
from .aggregate import Aggregator, Snapshot
from .config import Config, ConfigError, load_config, merge
from .filters import FilterChain, FilterError, build_chain, parse_field_filter
from .follow import Follower, FollowError
from .levels import ALIASES, ORDER, UNKNOWN, severity
from .parsing import LogRecord, parse_line
from .render import (
    Palette,
    level_breakdown,
    render_facts,
    render_header,
    render_json,
    render_levels,
    render_report,
    render_timeline,
    render_top,
    resolve_width,
    table,
)

EXIT_OK = 0
EXIT_NO_MATCH = 1
EXIT_USAGE = 2
EXIT_ERROR = 2

DEFAULT_WIDTH = 100


class CliError(RuntimeError):
    """A user-facing command line problem."""


