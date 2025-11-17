"""``tail -f`` style file following with rotation detection.

A follower remembers two things about the file it is attached to: its identity
(device + inode) and how far it has read.  A rotation is detected when either
changes plausibly:

* the inode differs (``mv app.log app.log.1`` followed by a fresh ``app.log``),
* or the size shrank below the current offset (``> app.log`` truncation).

On rotation the follower reopens the path from the beginning, so lines written
by the new file are not lost.  Reading is binary and line-oriented, so a
partially written last line is buffered until its newline arrives, and a
pathological single line is flushed at ``max_partial`` bytes instead of growing
without bound.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

DEFAULT_POLL = 0.25
DEFAULT_CHUNK = 65_536
DEFAULT_MAX_PARTIAL = 1 << 20


class FollowError(RuntimeError):
    """Raised when a follower is used after being closed."""


@dataclass(frozen=True)
class FileIdentity:
    """Identity of a file on disk, used to spot rotation."""

    device: int
    inode: int
    size: int


def identity(path: str | os.PathLike[str]) -> FileIdentity | None:
    """Stat ``path``; ``None`` when it does not exist."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return None
    return FileIdentity(device=info.st_dev, inode=info.st_ino, size=info.st_size)


def tail_lines(
    path: str | os.PathLike[str],
    count: int,
    *,
    block: int = 8192,
    encoding: str = "utf-8",
    errors: str = "replace",
) -> list[str]:
    """Last ``count`` lines of a file, reading backwards in bounded blocks."""
    if count <= 0:
        return []
    target = Path(path)
    with target.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        position = handle.tell()
        chunks: list[bytes] = []
        newlines = 0
        while position > 0 and newlines <= count:
            step = min(block, position)
            position -= step
            handle.seek(position)
            chunk = handle.read(step)
            chunks.append(chunk)
            newlines += chunk.count(b"\n")
    data = b"".join(reversed(chunks))
    raw_lines = data.split(b"\n")
    if raw_lines and raw_lines[-1] == b"":
        raw_lines.pop()
    return [line.rstrip(b"\r").decode(encoding, errors) for line in raw_lines[-count:]]


