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

## Usage

```bash
logtail stats app.log                        # volume, levels, minutes, top messages
logtail stats --level warn --since 15m app.log
logtail top --top 5 app.jsonl                # what repeats
logtail levels --list                        # level spellings logtail understands
logtail filter --level error app.log         # level-aware grep
logtail filter --grep 'timeout' --count app.log
logtail follow --tail 20 --level warn app.log
logtail stats --json-out app.log > report.json
```

### A real session

```
$ logtail stats --level info --since 2026-02-11T09:00:05Z --grep 'api|query' --width 92 tests/data/clean.log
logtail 10 records from tests/data/clean.log

── summary ─────────────────────────────────────────────────────────────────────────────────
records      10                      matched      10
malformed    0                       json/plain   0/10
span         23s                     rate         0.52/s
first (UTC)  2026-02-11 09:00:05     last (UTC)   2026-02-11 09:00:28
message size p50 24B  p99 42B        event gap    p50 2.00s  p99 5.84s

── levels ──────────────────────────────────────────────────────────────────────────────────
Level    Count   Share  Bar
───────  ─────  ──────  ────────────────────────
INFO         7   70.0%  ████████████████████████
WARN         3   30.0%  ██████████░░░░░░░░░░░░░░

── per minute ──────────────────────────────────────────────────────────────────────────────
minute  volume                                n
09:00   ████████████████████████████████████  10

── top 10 messages ─────────────────────────────────────────────────────────────────────────
Count   Share  Bar                 Message
─────  ──────  ──────────────────  ──────────────────────────────────────────
    1   10.0%  ██████████████████  GET /api/orders 200 38ms
    1   10.0%  ██████████████████  GET /api/orders 200 41ms
    1   10.0%  ██████████████████  GET /api/orders 200 42ms
    1   10.0%  ██████████████████  GET /api/orders 200 44ms
    1   10.0%  ██████████████████  GET /api/users 200 91ms
    1   10.0%  ██████████████████  POST /api/orders 201 55ms
    1   10.0%  ██████████████████  retry succeeded attempt=2 path=/api/users
    1   10.0%  ██████████████████  retrying request attempt=1 path=/api/users
    1   10.0%  ██████████████████  slow query elapsed=1240ms table=orders
    1   10.0%  ██████████████████  slow query elapsed=2100ms table=shipments
filter: level>=INFO and grep(line, api|query) and since=2026-02-11T09:00:05+00:00
```

JSON logs get the same treatment, with fields available to filters:

```
$ logtail top --top 5 --width 90 tests/data/app.jsonl
logtail 18 records from tests/data/app.jsonl
Count   Share  Bar                 Message
─────  ──────  ──────────────────  ─────────────────────────
    8   44.4%  ██████████████████  request completed
    3   16.7%  ███████░░░░░░░░░░░  slow query
    1    5.6%  ██░░░░░░░░░░░░░░░░  cache warm
    1    5.6%  ██░░░░░░░░░░░░░░░░  connection pool exhausted
    1    5.6%  ██░░░░░░░░░░░░░░░░  gateway returned 502
```

Filtering keeps the original lines, so it composes with everything else:

```
$ logtail filter --level error tests/data/clean.log
2026-02-11T09:00:13Z ERROR failed to send email to user=812 reason=timeout
2026-02-11T09:00:24Z ERROR payment gateway returned 502 order=9912

$ logtail filter --grep 'slow query' --count tests/data/clean.log
2
```

Levels are normalised even when the file mixes formats — this file contains
JSON, syslog, Apache and Python logging in a single stream:

```
$ logtail levels --width 84 tests/data/mixed.log
logtail 11 records from tests/data/mixed.log
Level    Count   Share  Bar
───────  ─────  ──────  ────────────────────────
DEBUG        1    9.1%  ██████░░░░░░░░░░░░░░░░░░
INFO         4   36.4%  ████████████████████████
WARN         2   18.2%  ████████████░░░░░░░░░░░░
ERROR        2   18.2%  ████████████░░░░░░░░░░░░
FATAL        1    9.1%  ██████░░░░░░░░░░░░░░░░░░
UNKNOWN      1    9.1%  ██████░░░░░░░░░░░░░░░░░░
levels: debug=1 info=4 warn=2 error=2 fatal=1 unknown=1
```

Following a file is `tail -f` with the filters attached:

```
$ logtail follow --from-start --count 3 --no-stats /tmp/app.log
2026-02-11T09:00:01Z INFO  service started pid=4192 version=1.3.0
2026-02-11T09:00:01Z INFO  listening on 0.0.0.0:8080
2026-02-11T09:00:02Z DEBUG loaded config from /etc/app/config.yaml
```

`--json-out` turns the same counters into JSON for a dashboard:

```json
{
  "total": 18,
  "matched": 18,
  "malformed": 0,
  "json_lines": 18,
  "plain_lines": 0,
  "levels": {
    "DEBUG": 2,
    "INFO": 9,
    "WARN": 4,
    "ERROR": 3
  },
  "rate_per_second": 0.855,
  "first": "2026-02-11T09:00:01.120000+00:00",
  "last": "2026-02-11T09:00:19.500000+00:00",
  "span_seconds": 18.38,
  "messages_truncated": false
}
```

Exit codes: `0` success, `1` nothing matched, `2` usage or runtime error.

## Configuration

`~/.config/logtail/config.toml` (or `$XDG_CONFIG_HOME/logtail/config.toml`,
or `$LOGTAIL_CONFIG`) can hold defaults; flags override them.

```toml
[filters]
level = "warn"
since = "1h"
exclude = "healthcheck"
keep_undated = false

[filters.fields]
service = "api"

[display]
width = 100
color = true

[follow]
poll = 0.25
interval = 1.0
from_start = false
```

An invalid file is reported, never silently ignored. `logtail stats --print-config`
shows the merged result as JSON; `--no-config` skips the file entirely.

## Project structure

```
logtail/
├── logtail/
│   ├── __init__.py      package version and program name
│   ├── parsing.py       JSON/plain detection, timestamp and level extraction
│   ├── levels.py        level spellings, ordering, thresholds
│   ├── filters.py       level, regex, time window, field filters, chains
│   ├── aggregate.py     counters, minute buckets, top messages, EWMA rate
│   ├── stats.py         reservoir sampler and percentile estimation
│   ├── render.py        tables, bars, colour, narrow-width handling
│   ├── follow.py        tail -f with rotation detection
│   ├── config.py        TOML config plus CLI merging
│   └── cli.py           stats, top, levels, filter, follow subcommands
├── tests/
│   ├── data/            clean.log, app.jsonl, mixed.log, malformed.log,
│   │                    rotated.log.1, rotated.log.2
│   └── test_*.py        one module per package module, plus test_cli.py
├── CHANGELOG.md
├── LICENSE
├── pyproject.toml
└── README.md
```

## How the pieces fit

`cli` builds a `FilterChain` from the merged `Config`, streams lines through
`parsing`, feeds the survivors to an `Aggregator`, and hands snapshots to
`render`. `follow` reuses `parsing` and the same chain for live mode. Because
each module has one job, each has one test module:

```bash
python3 -m unittest discover -s tests -t .
```

## License

MIT — see [LICENSE](LICENSE).
