"""Crash-safe local file persistence helpers.

These helpers protect execution journals and generated JSON artifacts from being
left half-written when a process exits during a write. They do not provide
multi-process locking; callers must retain their existing coordination policy.
"""
import os
import stat
import tempfile
from pathlib import Path


def atomic_write_text(path, content, encoding="utf-8"):
    """Atomically replace *path* with text written and fsynced in the same directory."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(destination.stat().st_mode) if destination.exists() else None
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding=encoding,
            newline="",
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, destination)
        temporary = None
        _fsync_directory(destination.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _fsync_directory(directory):
    """Persist the directory entry where supported; Windows does not expose this portably."""
    if os.name == "nt":
        return
    descriptor = None
    try:
        descriptor = os.open(directory, os.O_RDONLY)
        os.fsync(descriptor)
    except OSError:
        # Some filesystems do not support directory fsync. The file itself was fsynced.
        pass
    finally:
        if descriptor is not None:
            os.close(descriptor)
