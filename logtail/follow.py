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


