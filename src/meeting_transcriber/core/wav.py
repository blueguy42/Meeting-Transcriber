"""Reading a WAV recording into memory, also one that was never finished (the app or the helper was stopped hard)."""

import struct
from pathlib import Path

import numpy as np

SR = 16000  # every analysis and the speech models work at 16 kHz mono


def load_wav(path: Path) -> np.ndarray:
    """Mono float32 @16 kHz. Parses the header by hand so recordings that were never
    finalised (app crash, force-quit) still load, and resamples if the source rate differs."""
    raw = path.read_bytes()
    pos, fmt, data = 12, None, b""
    while pos + 8 <= len(raw):
        cid, size = raw[pos : pos + 4], int.from_bytes(raw[pos + 4 : pos + 8], "little")
        body = pos + 8
        if cid == b"fmt ":
            fmt = struct.unpack("<HHIIHH", raw[body : body + 16])  # tag, ch, rate, _, _, bits
        elif cid == b"data":
            end = body + size
            if size == 0 or end > len(raw):
                end = len(raw)  # unfinalised header: read to end of file
            data = raw[body:end]
            break
        pos = body + size + (size & 1)
    if fmt is None:
        raise ValueError(f"{path.name}: not a WAV file")
    tag, ch, rate, _, _, bits = fmt
    if bits == 16:
        x = np.frombuffer(data[: len(data) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    elif bits == 32 and tag == 3:
        x = np.frombuffer(data[: len(data) // 4 * 4], dtype=np.float32).copy()
    else:
        raise ValueError(f"{path.name}: unsupported WAV format (tag={tag}, bits={bits})")
    if ch > 1:
        x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    if rate != SR and len(x):
        n = int(len(x) * SR / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


def _is_chunk(raw: bytes, pos: int) -> bool:
    """Whether a chunk header starts at `pos`: a printable four-letter id and a size that fits in the file."""
    if pos + 8 > len(raw):
        return False
    cid, size = raw[pos : pos + 4], int.from_bytes(raw[pos + 4 : pos + 8], "little")
    return all(32 <= c < 127 for c in cid) and pos + 8 + size <= len(raw)


def repair_header(path: Path) -> bool:
    """Make the sizes in a WAV header match the file, when the writer was stopped before it could (killed, crashed).

    Only the RIFF size and the size of the last chunk, the audio, are rewritten, in place; the samples are not touched.
    Returns True if the header was changed. A file whose header already fits, or that is not a WAV file, is left alone."""
    raw = path.read_bytes()
    if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        return False
    pos, block = 12, 1
    while pos + 8 <= len(raw):
        cid, size = raw[pos : pos + 4], int.from_bytes(raw[pos + 4 : pos + 8], "little")
        body = pos + 8
        if cid == b"fmt ":
            block = max(int.from_bytes(raw[body + 12 : body + 14], "little"), 1)  # bytes per frame
        if cid == b"data":
            end = body + size
            if end <= len(raw) and size and (end == len(raw) or _is_chunk(raw, end + (size & 1))):
                if int.from_bytes(raw[4:8], "little") == len(raw) - 8:
                    return False  # it fits
                fixed = None  # only the RIFF size is wrong
            else:
                fixed = (len(raw) - body) // block * block  # the audio runs to the end of the file
            with path.open("r+b") as f:
                if fixed is not None:
                    f.seek(pos + 4)
                    f.write(fixed.to_bytes(4, "little"))
                f.seek(4)
                f.write((len(raw) - 8).to_bytes(4, "little"))
            return True
        pos = body + size + (size & 1)
    return False
