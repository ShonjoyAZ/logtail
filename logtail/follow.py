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


class Follower:
    """Incrementally read a file that keeps growing, surviving rotations."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        from_start: bool = False,
        chunk: int = DEFAULT_CHUNK,
        max_partial: int = DEFAULT_MAX_PARTIAL,
        encoding: str = "utf-8",
        errors: str = "replace",
        stop: Callable[[], bool] | None = None,
        tail: int | None = None,
    ) -> None:
        if chunk <= 0:
            raise ValueError("chunk must be positive")
        self.path = Path(path)
        self.from_start = from_start
        self.chunk = chunk
        self.max_partial = max_partial
        self.encoding = encoding
        self.errors = errors
        self._stop = stop
        self._handle: object | None = None
        self._identity: FileIdentity | None = None
        self._offset = 0
        self._buffer = b""
        self._closed = False
        self._stop_requested = False
        self.rotations = 0
        self.lines_read = 0
        self._tail = tail
        self._first_open = True

    # -- lifecycle ---------------------------------------------------------
    def __enter__(self) -> Follower:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        """Release the handle; later polls raise."""
        if self._handle is not None:
            self._handle.close()  # type: ignore[attr-defined]
            self._handle = None
        self._closed = True

    def stop(self) -> None:
        """Ask :meth:`follow` to end after the current iteration."""
        self._stop_requested = True

    @property
    def stopped(self) -> bool:
        """True when a stop was requested by the caller or the ``stop`` hook."""
        if self._stop_requested:
            return True
        return bool(self._stop and self._stop())

    @property
    def offset(self) -> int:
        """Bytes consumed from the current file."""
        return self._offset

    # -- internals ---------------------------------------------------------
    def _open(self) -> bool:
        try:
            handle = self.path.open("rb", buffering=0)
        except FileNotFoundError:
            return False
        self._handle = handle
        info = os.fstat(handle.fileno())
        self._identity = FileIdentity(device=info.st_dev, inode=info.st_ino, size=info.st_size)
        start = 0
        if self._first_open and self._tail:
            start = max(0, info.st_size - self._tail)
            if start:
                handle.seek(start)
                probe = handle.read(self.chunk)
                newline = probe.find(b"\n")
                start = start + newline + 1 if newline >= 0 else start + len(probe)
        elif not self.from_start:
            start = info.st_size
        handle.seek(start)
        self._offset = start
        self._first_open = False
        return True

    def _reopen(self) -> None:
        if self._handle is not None:
            self._handle.close()  # type: ignore[attr-defined]
        self._handle = None
        self._buffer = b""
        self.rotations += 1
        self._first_open = False
        self.from_start = True
        self._open()

    def _extract(self, data: bytes) -> list[str]:
        self._buffer += data
        lines: list[str] = []
        while b"\n" not in self._buffer and len(self._buffer) > self.max_partial:
            flushed = self._buffer[: self.max_partial]
            self._buffer = self._buffer[self.max_partial :]
            lines.append(flushed.decode(self.encoding, self.errors))
        if lines:
            self.lines_read += len(lines)
            return lines
        parts = self._buffer.split(b"\n")
        self._buffer = parts.pop()
        lines = [part.rstrip(b"\r").decode(self.encoding, self.errors) for part in parts]
        self.lines_read += len(lines)
        return lines

    # -- reading -----------------------------------------------------------
    def poll_once(self) -> list[str]:
        """Read whatever is available now; returns zero or more complete lines."""
        if self._closed:
            raise FollowError("follower is closed")
        if self._handle is None and not self._open():
            return []

        current = identity(self.path)
        if current is not None and self._identity is not None:
            rotated = current.inode != self._identity.inode or current.device != self._identity.device
            shrank = current.size < self._offset
            if rotated or shrank:
                self._reopen()
                if self._handle is None:
                    return []

        try:
            data = self._handle.read(self.chunk)  # type: ignore[attr-defined]
        except (OSError, ValueError):
            return []
        if not data:
            return []
        self._offset += len(data)
        return self._extract(data)

    def follow(
        self,
        *,
        poll: float = DEFAULT_POLL,
        max_lines: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> Iterator[str]:
        """Yield lines as they appear until stopped or ``max_lines`` is hit."""
        produced = 0
        while not self.stopped:
            lines = self.poll_once()
            if lines:
                for line in lines:
                    yield line
                    produced += 1
                    if max_lines is not None and produced >= max_lines:
                        return
                continue
            if self.stopped:
                return
            if poll <= 0:
                return
            sleep(poll)

    def __iter__(self) -> Iterator[str]:
        return self.follow()
