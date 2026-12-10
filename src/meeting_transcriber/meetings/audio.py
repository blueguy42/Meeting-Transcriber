"""Shrink recordings after transcription (the policy: which tracks, when, and only after checking the result).

Recording stays WAV (survives a crash); once the transcript is safely saved, each track is compressed and the WAV is
removed - but only after the compressed file is verified. The tools that do the converting belong to the platform
(platforms.current().audio_codec: on macOS the built-in afconvert, so there is nothing extra to install).
"""

from pathlib import Path

from .. import platforms
from .meeting import Meeting

TRACKS = ("mic", "system")
EXTENSIONS = {"aac": "m4a", "flac": "flac"}  # compression setting -> file extension, whatever tool wrote it


def has_audio(meeting: Meeting) -> bool:
    """Is there a recording to transcribe (WAV or compressed) in this meeting folder?"""
    base = meeting.audio_dir
    exts = ["wav", *EXTENSIONS.values()]
    return any((base / f"{name}.{ext}").exists() for name in TRACKS for ext in exts)


def compress_meeting(meeting: Meeting, mode: str) -> list[str]:
    """Returns human-readable notes for anything that could not be compressed (WAV is kept then)."""
    codec = platforms.current().audio_codec
    if mode not in EXTENSIONS or not codec.available():
        return []
    base = meeting.audio_dir
    notes = []
    for name in TRACKS:
        wav, dst = base / f"{name}.wav", base / f"{name}.{EXTENSIONS[mode]}"
        if not wav.exists():
            continue
        try:
            codec.compress(wav, dst, mode)
            d_wav, d_dst = codec.duration(wav), codec.duration(dst)
            if not d_wav or not d_dst or abs(d_wav - d_dst) > 1.0:
                raise RuntimeError(f"duration mismatch ({d_wav} vs {d_dst})")
            wav.unlink()
        except Exception as e:
            dst.unlink(missing_ok=True)
            notes.append(f"{name}: kept WAV ({e})")
    return notes


def find_track(meeting: Meeting, name: str, tmp: Path) -> Path | None:
    """The WAV if it exists, else decode a compressed copy to a temporary 16 kHz WAV."""
    base = meeting.audio_dir
    wav = base / f"{name}.wav"
    if wav.exists():
        return wav
    for ext in EXTENSIONS.values():
        src = base / f"{name}.{ext}"
        if src.exists():
            out = tmp / f"{name}.wav"
            platforms.current().audio_codec.decode(src, out)
            return out
    return None
