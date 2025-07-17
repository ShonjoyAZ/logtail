# logtail

Stream logs in your terminal, filter them as they arrive, and see what is actually happening — standard library only.

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.3.0-informational)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-214%20passing-brightgreen)](tests/)

`logtail` reads JSON lines, syslog, Apache access logs and plain text in one
pass. It normalises the level spelling, pulls out a timestamp when one exists,
keeps counters per level and per minute, ranks the messages that repeat, and
survives a rotated file without losing lines. Everything is bounded: a million
line tail uses the same memory as a thousand line one.

## Features

- **Format detection per line** — a JSON object is parsed as JSON, everything
  else is treated as text. A truncated JSON line never breaks the stream.
- **Timestamp fallbacks** — JSON keys (`timestamp`, `ts`, `@timestamp`, …),
  ISO-8601 with `Z` or offsets, Apache `11/Feb/2026:09:00:04 +0000`, syslog
  `Feb 11 09:00:03` (year supplied), bare dates and epoch seconds,
  milliseconds, microseconds or nanoseconds.
- **Level normalisation** — `WARNING`, `wrn`, `W`, `SEVERE`, `CRIT`, `PANIC`,
  `finest`, Python numeric levels (`30`) and dotted JSON (`log.level`) all fold
  onto `TRACE < DEBUG < INFO < WARN < ERROR < FATAL`.
- **Composable filters** — level threshold, regex include/exclude (whole line or
  a single JSON field), time window (`--since 15m` or an ISO stamp) and JSON
  field equality. Chains are ANDed and testable in isolation.
- **Rolling statistics** — counts per level, minute buckets, top messages with
  a stable alphabetical tie-break, an EWMA event rate, sampled message sizes
  and inter-arrival gaps.
- **Bounded percentiles** — p50/p90/p99 from a seeded reservoir sampler, so a
  long run stays cheap and a test run stays deterministic.
- **Live follow** — `tail -f` semantics with rotation detection by inode *and*
  size shrink, partial-line buffering, graceful stop and a `--count` exit.
- **Readable output** — aligned tables, unicode bars, colour when stdout is a
  terminal, plain when piped, and a layout that still fits 40 columns.
- **Config file** — `~/.config/logtail/config.toml` via `tomllib`, with CLI
  flags always winning.

## Install

Requires Python 3.11+ (standard library only).

```bash
git clone https://github.com/ShonjoyAZ/logtail.git
cd logtail
python3 -m venv .venv && . .venv/bin/activate
pip install .
logtail --version
```

From a checkout, without installing:

```bash
PYTHONPATH=. python3 -m logtail.cli --version
```

