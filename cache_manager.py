"""Bounded, restart-clean disk cache for local StreamBox media ranges and artwork."""
from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO
import hashlib
import os
from pathlib import Path
import shutil
import threading
from typing import BinaryIO, Iterator


class DiskCache:
    def __init__(self, folder: str | Path, enabled: bool = True, max_mb: int = 512):
        self.folder = Path(folder).resolve()
        self.enabled = bool(enabled)
        if self.enabled:
            self.folder.mkdir(parents=True, exist_ok=True)
        self.max_mb = max(64, min(16384, int(max_mb)))
        self._lock = threading.RLock()
        self._active: dict[Path, int] = {}
        self._size = self._measure()

    @property
    def max_bytes(self) -> int:
        return self.max_mb * 1024 * 1024

    def _measure(self) -> int:
        total = 0
        if self.folder.exists():
            for path in self.folder.rglob("*"):
                try:
                    if path.is_file():
                        total += path.stat().st_size
                except OSError:
                    continue
        return total

    def stats(self) -> dict:
        with self._lock:
            return {
                "enabled": self.enabled,
                "maxMb": self.max_mb,
                "usedBytes": self._size,
                "folder": str(self.folder),
            }

    def clear(self, progress=None) -> None:
        """Clear every temporary cache file at startup or when cache is disabled."""
        if not self.folder.exists():
            with self._lock:
                self._size = 0
            return
        children = list(self.folder.iterdir())
        total = max(1, len(children))
        for index, child in enumerate(children, start=1):
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except OSError:
                pass
            if progress:
                progress(index / total)
        with self._lock:
            # A single reconciliation after bulk deletion; stats calls stay O(1).
            self._size = self._measure()

    def configure(self, enabled: bool, max_mb: int) -> None:
        max_mb = max(64, min(16384, int(max_mb)))
        with self._lock:
            self.enabled = bool(enabled)
            self.max_mb = max_mb
            if not self.enabled:
                self.clear()
            else:
                self.folder.mkdir(parents=True, exist_ok=True)
                self._evict_to_limit(0)

    def _evict_to_limit(self, incoming: int) -> bool:
        if incoming > self.max_bytes:
            return False
        if self._size + incoming <= self.max_bytes:
            return True
        candidates: list[tuple[float, Path, int]] = []
        for path in self.folder.rglob("*"):
            try:
                if path.is_file() and path not in self._active:
                    stat = path.stat()
                    candidates.append((stat.st_atime, path, stat.st_size))
            except OSError:
                continue
        candidates.sort(key=lambda item: item[0])
        for _, path, size in candidates:
            try:
                path.unlink()
                self._size = max(0, self._size - size)
            except OSError:
                continue
            if self._size + incoming <= self.max_bytes:
                break
        return self._size + incoming <= self.max_bytes

    @staticmethod
    def _key(source: Path, start: int, length: int) -> str:
        stat = source.stat()
        raw = f"{source.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{start}|{length}"
        return hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()

    @contextmanager
    def _open_cached(self, source: Path, start: int, length: int) -> Iterator[BinaryIO]:
        """Yield an open file positioned at the requested byte range."""
        source = Path(source)
        if not self.enabled or length <= 0:
            with source.open("rb") as stream:
                stream.seek(start)
                yield stream
            return

        target: Path | None = None
        with self._lock:
            try:
                key = self._key(source, start, length)
                candidate = self.folder / f"{key}.cache"
                if candidate.is_file():
                    target = candidate
                elif self._evict_to_limit(length):
                    temporary = self.folder / f".{key}.{threading.get_ident()}.tmp"
                    copied = 0
                    try:
                        with source.open("rb") as src, temporary.open("wb") as dst:
                            src.seek(start)
                            remaining = length
                            while remaining:
                                block = src.read(min(1024 * 1024, remaining))
                                if not block:
                                    break
                                dst.write(block)
                                copied += len(block)
                                remaining -= len(block)
                        if copied == length:
                            os.replace(temporary, candidate)
                            self._size += copied
                            target = candidate
                        else:
                            temporary.unlink(missing_ok=True)
                    except OSError:
                        temporary.unlink(missing_ok=True)
                # If the item is too large for the cap, or copying failed, read HDD directly.
            except OSError:
                target = None

            cached_stream = None
            if target is not None:
                try:
                    os.utime(target, None)
                    cached_stream = target.open("rb")
                    self._active[target] = self._active.get(target, 0) + 1
                except OSError:
                    target = None

        if cached_stream is None:
            with source.open("rb") as stream:
                stream.seek(start)
                yield stream
            return

        try:
            yield cached_stream
        finally:
            cached_stream.close()
            with self._lock:
                count = self._active.get(target, 0) - 1
                if count > 0:
                    self._active[target] = count
                else:
                    self._active.pop(target, None)
                if not self.enabled:
                    try:
                        file_size = target.stat().st_size
                        target.unlink(missing_ok=True)
                        self._size = max(0, self._size - file_size)
                    except OSError:
                        pass
                elif self._size > self.max_bytes:
                    self._evict_to_limit(0)

    @contextmanager
    def open_remote_range(self, remote_key: str, start: int, length: int, fetcher):
        """Open a peer byte-range, caching the exact requested range within the same hard cap."""
        start = max(0, int(start))
        length = max(0, int(length))
        if length == 0:
            yield BytesIO(b"")
            return
        if not self.enabled or length > self.max_bytes:
            yield BytesIO(fetcher())
            return
        digest = hashlib.sha256(f"{remote_key}|{start}|{length}".encode("utf-8", "surrogatepass")).hexdigest()
        target = self.folder / f"remote-{digest}.cache"
        with self._lock:
            if target.is_file():
                try:
                    os.utime(target, None)
                    stream = target.open("rb")
                except OSError:
                    stream = None
                if stream:
                    self._active[target] = self._active.get(target, 0) + 1
                else:
                    target = None
            else:
                target = None
                stream = None
        if stream is None:
            data = fetcher()
            if len(data) != length:
                yield BytesIO(data)
                return
            with self._lock:
                if self.enabled and self._evict_to_limit(length):
                    temporary = self.folder / f".{digest}.{threading.get_ident()}.tmp"
                    try:
                        with temporary.open("wb") as output:
                            output.write(data)
                        candidate = self.folder / f"remote-{digest}.cache"
                        if candidate.is_file():
                            temporary.unlink(missing_ok=True)
                        else:
                            os.replace(temporary, candidate)
                            self._size += len(data)
                        target = candidate
                        stream = target.open("rb")
                        self._active[target] = self._active.get(target, 0) + 1
                    except OSError:
                        temporary.unlink(missing_ok=True)
                        stream = None
            if stream is None:
                yield BytesIO(data)
                return
        try:
            yield stream
        finally:
            stream.close()
            with self._lock:
                count = self._active.get(target, 0) - 1
                if count > 0:
                    self._active[target] = count
                else:
                    self._active.pop(target, None)
                # If caching was disabled while a remote range was in use, remove
                # that range as soon as the last reader releases it.
                if not self.enabled:
                    try:
                        file_size = target.stat().st_size
                        target.unlink(missing_ok=True)
                        self._size = max(0, self._size - file_size)
                    except OSError:
                        pass
                elif self._size > self.max_bytes:
                    self._evict_to_limit(0)

    def open_range(self, source: str | Path, start: int, length: int):
        return self._open_cached(Path(source), max(0, int(start)), max(0, int(length)))

    def iter_range(self, source: str | Path, start: int, length: int, chunk_size: int = 4 * 1024 * 1024):
        """Read a potentially huge video range in independently cached bounded chunks."""
        source = Path(source)
        offset = max(0, int(start))
        remaining = max(0, int(length))
        while remaining:
            amount = min(max(64 * 1024, int(chunk_size)), remaining)
            with self.open_range(source, offset, amount) as stream:
                block = stream.read(amount)
            if not block:
                return
            yield block
            offset += len(block)
            remaining -= len(block)

    def open_file(self, source: str | Path):
        path = Path(source)
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        return self._open_cached(path, 0, size)
