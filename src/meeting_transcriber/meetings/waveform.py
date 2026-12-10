"""The shape of the sound of a stretch of the kept recording, for the small waveform drawn beside a sample.

The whole system track is read once and boiled down to how loud it is every 10 ms (a few hundred kilobytes for a long meeting); a
stretch is then drawn from that. Nothing is stored or sent anywhere."""

import logging
import tempfile
from pathlib import Path

import numpy as np

from ..core.wav import load_wav
from . import audio
from .meeting import Meeting

log = logging.getLogger(__name__)

RATE = 100  # loudness values per second
FLOOR = 0.1  # the shortest a bar is drawn, so a quiet stretch still looks like a waveform


def envelope(meeting: Meeting) -> np.ndarray | None:
    """How loud the system track is every 1/RATE s (None: no recording kept, or it cannot be read). Takes a few seconds: not on the main thread."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            path = audio.find_track(meeting, "system", Path(tmp))
            x = np.abs(load_wav(path)) if path else None
        except Exception:
            log.warning("Could not read the system track of %s for its waveform", meeting.name, exc_info=True)
            return None
    if x is None:
        return None
    step = 16000 // RATE
    x = x[: len(x) // step * step].reshape(-1, step)
    return x.max(axis=1) if len(x) else np.zeros(0, dtype=np.float32)


def peaks(env: np.ndarray, start: float, end: float, bars: int) -> list[float]:
    """`bars` heights from 0 to 1 for the track seconds start..end; the loudest bar of this stretch is 1 (a quiet voice is not drawn flat)."""
    a, b = max(0, int(start * RATE)), max(0, int(end * RATE))
    part = env[a:b]
    if not len(part):
        return [FLOOR] * bars
    cut = np.linspace(0, len(part), bars + 1).astype(int)
    tops = np.array([part[cut[i]:max(cut[i + 1], cut[i] + 1)].max() if cut[i] < len(part) else 0.0 for i in range(bars)])
    top = tops.max()
    if top < 1e-4:
        return [FLOOR] * bars
    return [round(float(FLOOR + (1 - FLOOR) * (v / top) ** 0.6), 3) for v in tops]
