"""What a paused transcription has done so far, so Resume continues from the next speech burst."""

import json
import time

import numpy as np

from ..core import fileio
from ..meetings.meeting import Meeting
from ..settings.model import Settings

SAVE_EVERY_S = 5.0


class Checkpoint:
    """What a paused transcription has done so far, so Resume continues from the next speech burst. One entry per track
    (the burst results and the language guess carried between bursts), valid only for the same engine, model, language,
    vocabulary and speech bursts: anything else and the track starts again."""

    def __init__(self, meeting: Meeting):
        self.path = meeting.partial_file
        self.tracks: dict = {}
        self._saved = time.monotonic()
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        tracks = saved.get("tracks") if isinstance(saved, dict) else None  # damaged by hand or by a crash: start over
        if isinstance(tracks, dict):
            self.tracks = {label: t for label, t in tracks.items() if isinstance(t, dict)}

    @staticmethod
    def fingerprint(cfg: Settings, audio: np.ndarray, regions: list, engine: str = "mlx-whisper") -> str:
        """Which engine and model, language settings, vocabulary and speech bursts a track's results come from."""
        import hashlib

        key = json.dumps([engine, cfg.model, cfg.language, list(cfg.allowed_languages), list(cfg.vocabulary), len(audio), [list(map(int, r)) for r in regions]])
        return hashlib.sha1(key.encode()).hexdigest()

    def resume(self, label: str, fp: str) -> tuple[int, list, dict]:
        t = self.tracks.get(label)
        if t and t.get("fp") == fp:
            try:
                return int(t["done"]), list(t["out"]), dict(t["state"])
            except (KeyError, TypeError, ValueError):
                pass  # an entry that is not what this version writes: this track starts again
        return 0, [], {}

    def update(self, label: str, fp: str, done: int, out: list, state: dict) -> None:
        self.tracks[label] = {"fp": fp, "done": done, "out": out, "state": state}
        if time.monotonic() - self._saved >= SAVE_EVERY_S:
            self.save()

    def save(self) -> None:
        if not self.tracks:
            return
        try:
            fileio.write_json(self.path, {"tracks": self.tracks})
        except OSError:
            pass  # a checkpoint is a convenience: never fail the job over it
        self._saved = time.monotonic()

    def clear(self) -> None:
        self.tracks = {}
        try:
            self.path.unlink()
        except OSError:
            pass


def clear_checkpoint(meeting: Meeting) -> None:
    Checkpoint(meeting).clear()
