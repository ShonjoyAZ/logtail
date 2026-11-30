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


def _add_common(parser: argparse.ArgumentParser) -> None:
    """Flags every subcommand shares."""
    parser.add_argument("--level", metavar="LEVEL", help="minimum level, e.g. warn or DEBUG")
    parser.add_argument("--since", metavar="SPEC", help="start of window: 15m, 2h, 7d or an ISO stamp")
    parser.add_argument("--until", metavar="SPEC", help="end of window, same syntax as --since")
    parser.add_argument("--grep", metavar="REGEX", help="keep lines matching this regex")
    parser.add_argument("--exclude", metavar="REGEX", help="drop lines matching this regex")
    parser.add_argument(
        "--field",
        metavar="KEY=VALUE",
        action="append",
        default=None,
        help="keep records whose JSON field equals VALUE (repeatable)",
    )
    parser.add_argument("--json-out", action="store_true", help="emit JSON instead of a table")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colour")
    parser.add_argument("--width", type=int, metavar="N", help="render width, default: terminal width")
    parser.add_argument("--config", metavar="PATH", help="config file to read")
    parser.add_argument("--no-config", action="store_true", help="ignore the config file")
    parser.add_argument(
        "--print-config",
        action="store_true",
        help="print the effective configuration and exit",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with every subcommand attached."""
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Stream, filter and summarise logs: stats, top messages, levels, filter, follow.",
        epilog="Example: logtail stats --level warn --since 15m app.log",
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    stats = subparsers.add_parser("stats", help="volume, levels, timeline and top messages")
    stats.add_argument("paths", nargs="*", default=["-"], help="log files, - for stdin")
    stats.add_argument("--top", type=int, metavar="N", help="how many messages to show")
    _add_common(stats)
    stats.set_defaults(func=command_stats)

    top = subparsers.add_parser("top", help="most frequent messages")
    top.add_argument("paths", nargs="*", default=["-"], help="log files, - for stdin")
    top.add_argument("--top", type=int, metavar="N", help="how many messages to show")
    _add_common(top)
    top.set_defaults(func=command_top)

    levels = subparsers.add_parser("levels", help="records per level")
    levels.add_argument("paths", nargs="*", default=["-"], help="log files, - for stdin")
    levels.add_argument("--list", action="store_true", help="list known levels and their spellings")
    _add_common(levels)
    levels.set_defaults(func=command_levels)

    filters = subparsers.add_parser("filter", help="print matching lines")
    filters.add_argument("paths", nargs="*", default=["-"], help="log files, - for stdin")
    filters.add_argument("--count", action="store_true", help="print the number of matches only")
    _add_common(filters)
    filters.set_defaults(func=command_filter)

    follow = subparsers.add_parser("follow", help="tail -f with rotation detection")
    follow.add_argument("paths", nargs="+", help="log files to follow")
    follow.add_argument("--tail", type=int, metavar="N", help="start with the last N lines")
    follow.add_argument("--from-start", action="store_true", help="read the file from the beginning")
    follow.add_argument("--poll", type=float, metavar="SECONDS", help="poll interval")
    follow.add_argument("--interval", type=float, metavar="SECONDS", help="stats refresh interval")
    follow.add_argument("--count", type=int, metavar="N", help="stop after N matching lines")
    follow.add_argument("--no-stats", action="store_true", help="only print lines, no live stats")
    follow.add_argument("--top", type=int, metavar="N", help="how many messages live stats show")
    _add_common(follow)
    follow.set_defaults(func=command_follow)

    return parser


def resolve_config(args: argparse.Namespace) -> Config:
    """Load the config file (unless disabled) and apply the CLI on top."""
    base = Config() if args.no_config else load_config(args.config)
    fields = dict(base.fields)
    for spec in args.field or ():
        key, value = parse_field_filter(spec)
        fields[key] = value
    overrides: dict[str, Any] = {
        "level": args.level,
        "since": args.since,
        "until": args.until,
        "grep": args.grep,
        "exclude": args.exclude,
        "fields": fields or None,
        "top": getattr(args, "top", None),
        "width": args.width,
        "color": False if args.no_color else None,
        "poll": getattr(args, "poll", None),
        "interval": getattr(args, "interval", None),
        "from_start": True if getattr(args, "from_start", False) else None,
        "count": getattr(args, "count", None) if args.command == "follow" else None,
    }
    return merge(base, overrides)


def chain_for(config: Config) -> FilterChain:
    """Build the filter chain described by the merged config."""
    return build_chain(
        min_level=config.level,
        grep=config.grep,
        exclude=config.exclude,
        since=config.since,
        until=config.until,
        fields=config.fields,
        keep_undated=config.keep_undated,
    )


def palette_for(config: Config) -> Palette:
    """Colour unless disabled in config or stdout is not a terminal."""
    return Palette(config.color and sys.stdout.isatty())


def iter_lines(paths: Sequence[str]) -> Iterator[tuple[str, int, str]]:
    """Yield ``(source, line number, line)`` for every input, stdin included."""
    for path in paths:
        if path == "-":
            for number, line in enumerate(sys.stdin, start=1):
                yield "<stdin>", number, line
            continue
        try:
            handle = Path(path).open("r", encoding="utf-8", errors="replace")
        except OSError as exc:
            raise CliError(f"cannot read {path}: {exc.strerror or exc}") from exc
        with handle:
            for number, line in enumerate(handle, start=1):
                yield path, number, line


def iter_records(paths: Sequence[str], *, default_year: int | None = None) -> Iterator[LogRecord]:
    """Parse every input line into a record."""
    for _source, number, line in iter_lines(paths):
        yield parse_line(line, number, default_year=default_year)


def collect(
    paths: Sequence[str],
    chain: FilterChain,
    aggregator: Aggregator,
    *,
    default_year: int | None = None,
) -> tuple[int, int]:
    """Stream the inputs into ``aggregator``, returning ``(scanned, matched)``."""
    scanned = 0
    matched = 0
    for record in iter_records(paths, default_year=default_year):
        scanned += 1
        if chain.matches(record):
            matched += 1
            aggregator.add(record)
    return scanned, matched


def build_aggregator(config: Config) -> Aggregator:
    """Aggregator sized by the effective config."""
    return Aggregator(top=config.top)


def _width(config: Config) -> int:
    return resolve_width(config.width, default=DEFAULT_WIDTH)


def _snapshot(aggregator: Aggregator, config: Config, matched: int) -> Snapshot:
    return aggregator.snapshot(top=config.top, matched=matched)


def command_stats(args: argparse.Namespace) -> int:
    """``logtail stats`` - the full report."""
    config = resolve_config(args)
    chain = chain_for(config)
    aggregator = build_aggregator(config)
    scanned, matched = collect(args.paths, chain, aggregator)
    width = _width(config)
    palette = palette_for(config)
    snapshot = _snapshot(aggregator, config, matched)
    if args.json_out:
        print(render_json(snapshot, scanned=scanned, filters=chain.describe(), source=list(args.paths)))
    else:
        print(
            render_report(
                snapshot,
                sources=args.paths,
                width=width,
                palette=palette,
                top=config.top,
            )
        )
        if chain:
            print(palette.dim(f"filter: {chain.describe()}"))
    return EXIT_OK if matched else EXIT_NO_MATCH


def command_top(args: argparse.Namespace) -> int:
    """``logtail top`` - most frequent messages."""
    config = resolve_config(args)
    chain = chain_for(config)
    aggregator = build_aggregator(config)
    scanned, matched = collect(args.paths, chain, aggregator)
    width = _width(config)
    palette = palette_for(config)
    snapshot = _snapshot(aggregator, config, matched)
    if args.json_out:
        print(
            render_json(
                snapshot,
                scanned=scanned,
                filters=chain.describe(),
                top=[{"message": message, "count": count} for message, count in snapshot.top],
            )
        )
    else:
        print(render_header(args.paths, snapshot, width=width, palette=palette))
        print(render_top(snapshot, width=width, palette=palette, limit=config.top))
    return EXIT_OK if matched else EXIT_NO_MATCH


def command_levels(args: argparse.Namespace) -> int:
    """``logtail levels`` - counts per level, or the alias table."""
    if args.list:
        rows = []
        for level in ORDER:
            spellings = sorted(alias for alias, target in ALIASES.items() if target == level)
            rows.append([level, str(severity(level)), ", ".join(spellings)])
        print(table(["LEVEL", "SEVERITY", "SPELLINGS"], rows, width=resolve_width(args.width, default=DEFAULT_WIDTH)))
        return EXIT_OK

    config = resolve_config(args)
    chain = chain_for(config)
    aggregator = build_aggregator(config)
    scanned, matched = collect(args.paths, chain, aggregator)
    width = _width(config)
    palette = palette_for(config)
    snapshot = _snapshot(aggregator, config, matched)
    if args.json_out:
        print(render_json(snapshot, scanned=scanned, filters=chain.describe()))
    else:
        print(render_header(args.paths, snapshot, width=width, palette=palette))
        print(render_levels(snapshot, width=width, palette=palette))
        print(palette.dim("levels: " + (level_breakdown(snapshot.levels) or "none")))
    return EXIT_OK if matched else EXIT_NO_MATCH


def command_filter(args: argparse.Namespace) -> int:
    """``logtail filter`` - grep with level and time awareness."""
    config = resolve_config(args)
    chain = chain_for(config)
    palette = palette_for(config)
    matched = 0
    for record in iter_records(args.paths):
        if not chain.matches(record):
            continue
        matched += 1
        if args.count:
            continue
        if args.json_out:
            print(json.dumps(record.to_dict(), sort_keys=False))
        elif palette.enabled and record.level != UNKNOWN:
            print(palette.level(record.level, record.raw))
        else:
            print(record.raw)
    if args.count:
        print(matched)
    return EXIT_OK if matched else EXIT_NO_MATCH


def command_follow(args: argparse.Namespace) -> int:
    """``logtail follow`` - live tail with optional rolling stats."""
    config = resolve_config(args)
    chain = chain_for(config)
    palette = palette_for(config)
    width = _width(config)
    if "-" in args.paths:
        raise CliError("follow needs real files; stdin is already a stream")
    aggregator = build_aggregator(config)
    followers = [
        Follower(path, from_start=config.from_start, tail=args.tail)
        for path in args.paths
    ]
    poll = config.poll
    interval = config.interval
    produced = 0
    scanned = 0
    matched = 0
    last_report = time.monotonic()
    try:
        while True:
            advanced = False
            for follower in followers:
                for line in follower.poll_once():
                    advanced = True
                    scanned += 1
                    record = parse_line(line)
                    if not chain.matches(record):
                        continue
                    matched += 1
                    aggregator.add(record)
                    if args.json_out:
                        print(json.dumps(record.to_dict(), sort_keys=False))
                    elif palette.enabled and record.level != UNKNOWN:
                        print(palette.level(record.level, record.raw))
                    else:
                        print(record.raw)
                    sys.stdout.flush()
                    produced += 1
                    if config.count is not None and produced >= config.count:
                        return EXIT_OK
            if not advanced:
                time.sleep(max(poll, 0.01))
            if not args.no_stats and time.monotonic() - last_report >= interval:
                last_report = time.monotonic()
                snapshot = aggregator.snapshot(top=config.top, matched=matched)
                print()
                print(render_header(args.paths, snapshot, width=width, palette=palette))
                print(render_facts(snapshot, width=width, palette=palette))
                print(render_timeline(snapshot, width=width, palette=palette))
                print(palette.dim(f"live: watching {len(followers)} file(s) for rotation"))
                sys.stdout.flush()
    except KeyboardInterrupt:  # pragma: no cover - interactive
        return EXIT_OK
    finally:
        for follower in followers:
            follower.close()


def main(argv: list[str] | None = None) -> int:
    """Entry point used by the console script and ``python -m logtail.cli``."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.print_config:
            print(json.dumps(resolve_config(args).to_dict(), indent=2))
            return EXIT_OK
        return int(args.func(args))
    except (CliError, ConfigError, FilterError, FollowError, ValueError, OSError) as exc:
        print(f"{PROG}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except BrokenPipeError:  # pragma: no cover - piping into head
        return EXIT_OK
    except KeyboardInterrupt:  # pragma: no cover - interactive
        return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
