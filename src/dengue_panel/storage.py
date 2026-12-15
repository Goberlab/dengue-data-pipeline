"""Atomic writes and content-addressed Parquet objects for a local feed."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import BinaryIO

from .manifest import Asset, FeedError, Release, check, digest

Location = str | os.PathLike[str] | None


def feed_root(feed: Location) -> Path:
    value = os.fspath(feed or os.environ.get("DENGUE_FEED", "data/feed"))
    check("://" not in value, "Publication needs a local staging feed")
    return Path(value).expanduser().resolve()


def cache_root(cache: Location) -> Path:
    return Path(cache or os.environ.get("DENGUE_CACHE", "data/panel-cache")).expanduser().resolve()


@contextmanager
def writing(root: Path) -> Iterator[None]:
    """One writer per root. OS locks are released even when the writer dies."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".dengue-writer.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        for name in ("objects", "manifests"):
            (root / name).mkdir(exist_ok=True)
        # All writers use the same temporary name under this lock. A killed
        # writer can leave only an unpublished part, never a partial pointer.
        (root / ".dengue-incoming").unlink(missing_ok=True)
        try:
            yield
        finally:
            (root / ".dengue-incoming").unlink(missing_ok=True)


def _commit(temp: Path, path: Path) -> None:
    os.replace(temp, path)
    if os.name != "nt":
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write(root: Path, path: Path, data: bytes) -> None:
    temp = root / ".dengue-incoming"
    with temp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    _commit(temp, path)


def head(root: Path, *, optional: bool = False) -> str | None:
    try:
        return digest((root / "LATEST").read_text(encoding="ascii").strip())
    except FileNotFoundError as exc:
        if optional:
            return None
        raise FeedError(f"No published release at {root}") from exc
    except UnicodeError as exc:
        raise FeedError("Invalid LATEST pointer") from exc


def verify(path: Path, expected: str, size: int) -> None:
    check(
        not path.is_symlink() and path.is_file() and path.stat().st_size == size,
        f"Missing or wrong-sized asset {path.name}",
    )
    with path.open("rb") as f:
        check(
            hashlib.file_digest(f, "sha256").hexdigest() == expected,
            f"Asset checksum mismatch for {path.name}",
        )


def install(root: Path, source: Path, asset: Asset) -> bool:
    def open_local():
        check(not source.is_symlink() and source.is_file(), f"Missing asset {asset.name}")
        return source.open("rb")

    return install_from(root, open_local, asset)


def install_from(
    root: Path, open_stream: Callable[[], AbstractContextManager[BinaryIO]], asset: Asset
) -> bool:
    """Reuse verified objects. A replacement must match the original digest."""
    path = asset.path(root)
    if path.exists():
        try:
            verify(path, asset.sha256, asset.size)
            return False
        except FeedError:
            pass  # Try to repair from the verified source without trusting either copy.
    temp = root / ".dengue-incoming"
    sha = hashlib.sha256()
    with open_stream() as src, temp.open("xb") as dst:
        while block := src.read(1024 * 1024):
            check(
                dst.tell() + len(block) <= asset.size,
                f"Asset exceeds declared length: {asset.name}",
            )
            dst.write(block)
            sha.update(block)
        check(
            dst.tell() == asset.size and sha.hexdigest() == asset.sha256,
            f"Asset checksum mismatch for {asset.name}",
        )
        dst.flush()
        os.fsync(dst.fileno())
    _commit(temp, path)
    return True


def finish(root: Path, release: Release, *, latest: bool) -> None:
    """Publish the immutable manifest before switching the small pointer."""
    dest = root / "manifests" / f"{release.pin}.json"
    if not dest.is_file() or dest.read_bytes() != release.encoded:
        write(root, dest, release.encoded)
    if latest and head(root, optional=True) != release.pin:
        write(root, root / "LATEST", (release.pin + "\n").encode())
