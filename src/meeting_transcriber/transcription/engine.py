"""The speech-to-text engine (Strategy): what turns a piece of audio into Whisper-style segments.

Only one engine exists today: mlx-whisper, on Apple silicon. The rest of transcription (language handling, hallucination
filters, the checkpoint) asks an engine through this interface, so another one (faster-whisper on Windows) can be added
without touching it. The checkpoint's fingerprint includes the engine and its model: a pause continues only with both
unchanged.
"""

from __future__ import annotations

import sys
from typing import Protocol

import numpy as np

from ..core.errors import PlatformNotSupportedError
from ..settings.model import Settings


class TranscriptionEngine(Protocol):
    name: str  # which engine ("mlx-whisper"): part of the checkpoint's fingerprint
    model_id: str  # which model it runs (a Hugging Face repo or a local folder)

    def ensure_model(self, progress=lambda msg: None) -> None:
        """Make sure the model is on this computer (download it with progress if not); raises if it cannot be had."""

    def transcribe(self, audio: np.ndarray, language: str | None, prompt: str | None) -> dict:
        """Transcribe 16 kHz mono float audio. `language`: an ISO code, or None to detect it. `prompt`: words to expect.
        Returns {"language": <code>, "segments": [{"start", "end", "text", "avg_logprob", "no_speech_prob",
        "compression_ratio"}, ...]} with times in seconds from the start of `audio`."""


class MlxWhisperEngine:
    """Whisper on Apple silicon, through mlx-whisper (imported only when used)."""

    name = "mlx-whisper"

    def __init__(self, model: str):
        self.model_id = model

    def ensure_model(self, progress=lambda msg: None) -> None:
        from .models import ensure_model

        ensure_model(self.model_id, progress)

    def transcribe(self, audio: np.ndarray, language: str | None, prompt: str | None) -> dict:
        import mlx_whisper

        return mlx_whisper.transcribe(audio, path_or_hf_repo=self.model_id, language=language, initial_prompt=prompt,
                                      condition_on_previous_text=False, verbose=None)


class NoEngine:
    """No engine for this system yet: says so when used (nothing is faked)."""

    name = "none"

    def __init__(self, model: str, system: str):
        self.model_id, self.system = model, system

    def ensure_model(self, progress=lambda msg: None) -> None:
        raise PlatformNotSupportedError("Transcription", self.system)

    def transcribe(self, audio, language, prompt) -> dict:
        raise PlatformNotSupportedError("Transcription", self.system)


def engine_for(cfg: Settings, system: str | None = None) -> TranscriptionEngine:
    """The engine for this system, running the model the settings name."""
    system = sys.platform if system is None else system
    if system == "darwin":
        return MlxWhisperEngine(cfg.model)
    return NoEngine(cfg.model, system)
