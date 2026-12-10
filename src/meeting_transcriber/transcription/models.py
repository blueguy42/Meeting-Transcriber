"""Making sure the Whisper model is on this Mac and complete, downloading it (with progress) if not."""

import hashlib
import json
import logging
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..core import control
from ..core.progress import downloading_whisper

log = logging.getLogger(__name__)


MODEL_STALL_S = 300  # no new bytes for this long = the download is stuck (the first bytes can take a minute)
MODEL_WEIGHTS = ("weights.safetensors", "weights.npz", "model.safetensors")
DOWNLOADER = "meeting_transcriber.transcription.model_download"
POLL_S = 2.0  # how often the download's size is looked at (and a pause or cancel is noticed)


def _spawn_download(model: str, errors) -> subprocess.Popen:
    """Start the download in a process of its own (see model_download.py); its last words go to `errors`."""
    return subprocess.Popen([sys.executable, "-m", DOWNLOADER, model], stdout=subprocess.PIPE, stderr=errors)


def _has_weights(folder: Path) -> bool:
    return any((folder / w).is_file() and (folder / w).stat().st_size > 0 for w in MODEL_WEIGHTS)


def _size(folder: Path) -> int:
    """Bytes in the files of `folder` now. The downloader renames files while this runs (`<hash>.incomplete` -> `<hash>`):
    one that is gone by the time its size is asked is counted under its new name next time."""
    total = 0
    for f in folder.glob("*") if folder.exists() else ():
        try:
            total += f.stat().st_size if f.is_file() else 0
        except FileNotFoundError:
            continue
    return total


def _content_hash(path: Path, kind: str) -> str:
    """The hash the Hugging Face hub names a cached file by: SHA-256 for large (LFS) files, git's SHA-1 for the rest."""
    h = hashlib.sha256() if kind == "sha256" else hashlib.sha1(b"blob %d\0" % path.stat().st_size)
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify_download(snapshot: Path) -> None:
    """Check each downloaded file against the hash the hub recorded for it (the cache names every file by it; the
    downloader itself does not check). A file that does not match is deleted, so the next attempt downloads it again."""
    for link in sorted(snapshot.rglob("*")):
        blob = link.resolve()
        if not blob.is_file():
            continue
        kind = "sha256" if re.fullmatch(r"[0-9a-f]{64}", blob.name) else "sha1" if re.fullmatch(r"[0-9a-f]{40}", blob.name) else None
        if kind and _content_hash(blob, kind) != blob.name:
            blob.unlink(missing_ok=True)
            link.unlink(missing_ok=True)
            raise RuntimeError(f"The downloaded Whisper model file {link.name} is damaged or not the published one (its checksum "
                               "differs). It was deleted; try again.")


def ensure_model(model: str, progress=lambda msg: None) -> None:
    """Check that the Whisper model is on this Mac and complete, downloading it if not. Without this a broken
    cache (a download that was interrupted, leaving empty weight files) makes the first transcription hang."""
    local = Path(model).expanduser()
    if local.exists():
        if not _has_weights(local):
            raise RuntimeError(f"The Whisper model folder {local} has no weights file ({', '.join(MODEL_WEIGHTS)}).")
        return
    from huggingface_hub import constants, snapshot_download

    try:
        if _has_weights(Path(snapshot_download(model, local_files_only=True))):
            return
    except Exception:
        log.debug("The Whisper model %s is not (completely) downloaded yet", model)
    progress(downloading_whisper(0))
    blobs = Path(constants.HF_HUB_CACHE) / ("models--" + model.replace("/", "--")) / "blobs"
    with tempfile.TemporaryFile() as errors:
        proc = _spawn_download(model, errors)
        try:
            last, moved = -1, time.monotonic()
            while True:
                control.check()  # a pause or cancel ends the download here (the finally below stops the process)
                try:
                    proc.wait(POLL_S)
                    finished = True
                except subprocess.TimeoutExpired:
                    finished = False
                size = _size(blobs)
                if size != last:
                    last, moved = size, time.monotonic()
                    progress(downloading_whisper(size // 2**20))
                elif not finished and time.monotonic() - moved > MODEL_STALL_S:
                    raise RuntimeError(
                        f"Downloading the Whisper model {model} is stuck at {size // 2**20} MB. Check your internet connection, "
                        f"delete the folder {blobs.parent} and try again (or pick another model in Settings)."
                    )
                if finished:
                    break
            out = proc.stdout.read().decode(errors="replace").strip().splitlines()
        finally:
            if proc.poll() is None:  # paused, cancelled or stuck: the download stops now (the hub keeps what it has)
                proc.kill()
            proc.wait()
            proc.stdout.close()
        try:
            result = json.loads(out[-1]) if out else {}
        except ValueError:
            result = {}
        if "path" not in result:
            errors.seek(0)
            said = errors.read().decode(errors="replace").strip().splitlines()[-1:]
            why = (f"{result['kind']}): {result['error'][:150]}" if "error" in result
                   else f"exit {proc.returncode}): {said[0][:150] if said else 'no reason given'}")
            raise RuntimeError(f"Could not download the Whisper model {model} ({why}")
    verify_download(Path(result["path"]))
    if not _has_weights(Path(result["path"])):
        raise RuntimeError(f"The Whisper model {model} downloaded without a weights file; it may not be an MLX Whisper model.")
