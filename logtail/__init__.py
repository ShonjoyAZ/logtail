"""logtail - stream, filter and summarise logs in the terminal.

The package is deliberately split into small, independently testable modules:

``parsing``   detector for JSON and plain-text log lines
``levels``    level spellings, ordering and threshold filtering
``filters``   composable record filters and the filter chain
``aggregate`` rolling counters, minute buckets, top messages, EWMA rate
``stats``     bounded reservoir sampling and percentile estimation
``render``    terminal tables, bars and colour handling
``follow``    ``tail -f`` style follower with rotation detection
``config``    ``~/.config/logtail/config.toml`` parsing and merging
``cli``       the ``logtail`` command line
"""

from __future__ import annotations

__version__ = "1.3.0"
__all__ = ["__version__", "PROG"]

PROG = "logtail"
