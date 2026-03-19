"""Shared helpers for the logtail test suite."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

from logtail.cli import main

DATA = Path(__file__).parent / "data"
SUBCOMMANDS = {"stats", "top", "levels", "filter", "follow"}


def data_path(name: str) -> Path:
    """Absolute path of a fixture file."""
    path = DATA / name
    if not path.exists():  # pragma: no cover - guards against fixture typos
        raise FileNotFoundError(f"missing fixture: {path}")
    return path


def read_lines(name: str) -> list[str]:
    """Fixture lines without their trailing newlines."""
    return data_path(name).read_text(encoding="utf-8").splitlines()


def run_cli(
    argv: Sequence[str],
    *,
    stdin: str | None = None,
) -> tuple[int, str, str]:
    """Run the CLI in-process and capture ``(exit code, stdout, stderr)``.

    ``--no-config`` is injected after the subcommand so a developer's real
    ``~/.config/logtail/config.toml`` can never change a test result.
    """
    arguments = list(argv)
    if arguments and arguments[0] in SUBCOMMANDS and "--no-config" not in arguments:
        arguments.insert(1, "--no-config")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if stdin is None:
            code = main(arguments)
        else:
            with mock.patch("sys.stdin", io.StringIO(stdin)):
                code = main(arguments)
    return code, out.getvalue(), err.getvalue()
