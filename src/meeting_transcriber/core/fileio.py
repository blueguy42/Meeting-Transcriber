"""Writing a file so that a reader, or a crash, sees the old file or the new one and never half of one.

The new content goes to a hidden temporary file next to the target (same folder, so the same disk), is flushed to the disk,
and then replaces the target in one step (`os.replace`, atomic on macOS, Linux and Windows). Every write has a temporary
file of its own, so two writers of the same file cannot mix their content. A new file gets the usual permissions (the umask
applies); a replaced file keeps the permissions it had.
"""

import contextlib
import json
import os
import secrets
from pathlib import Path


def _fsync_folder(folder: Path) -> None:
    """Make the rename itself durable (POSIX; Windows has no folder handles to flush and does not need it)."""
    if os.name != "posix":
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError:
        pass  # some file systems (network shares) do not support it: the replace has still happened
    finally:
        os.close(fd)


@contextlib.contextmanager
def atomic_path(path: Path):
    """Yield a temporary path next to `path` for code that writes a file itself (a WAV writer, pandoc). When the block ends
    without an error the file is flushed and replaces `path`; on an error it is deleted and `path` is left as it was."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        yield tmp
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    _fsync_folder(path.parent)


def write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    with atomic_path(path) as tmp:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)  # (0o666 less the umask, like open())
        with os.fdopen(fd, "wb") as f:
            f.write(data)


def write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    write_bytes(path, text.encode(encoding))


def write_json(path: Path, data, **dumps_options) -> None:
    write_text(path, json.dumps(data, **dumps_options))
