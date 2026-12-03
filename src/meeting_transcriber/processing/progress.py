"""The progress messages the pipeline reports, in one place, so the floating bar can read them back.

transcription/ and processing/pipeline.py build their messages with these helpers; jobs.py (next to this file) turns a message into an
event with parse(). A message nobody here knows is simply shown as text (parse returns None).
"""

import re

SUMMARIZING = "Summarizing with Claude…"
DOCX = "Creating Word document…"
NAMING = "Naming speakers…"
NAMING_SKIPPED = "Speaker names skipped: "  # followed by the reason


def transcribing(label: str, fraction: float | None = None, bursts: int | None = None) -> str:
    if fraction is None:
        return f"Transcribing {label} ({bursts} speech bursts)…"
    return f"Transcribing {label}… {fraction:.0%}"


def speech_found(counts: dict[str, int]) -> str:
    """Said once, before the first track is transcribed: the speech bursts of every track."""
    return "Speech found: " + "; ".join(f"{label}={n}" for label, n in counts.items())


def reading_documents(done: int, total: int) -> str:
    return f"Reading documents… {done} of {total}"


def diarizing(percent: int) -> str:
    return f"Telling speakers apart… {percent}%"


MATCHING_VOICES = "Telling speakers apart… matching voices"


def downloading_model(n: int) -> str:
    return f"Downloading speaker model {n} of 2…"


def downloading_whisper(mb: int) -> str:
    return f"Downloading the Whisper model… {mb} MB"


def speakers_found(label: str, count: int) -> str:
    return f"Found {count} {label} speaker(s)" if count > 1 else f"{label}: one speaker"


SPEAKERS_FAILED = "Speakers were not told apart: "  # followed by the reason


def parse(msg: str, labels: list[str]) -> dict | None:
    """-> {"kind": "transcribing", "label": ..., "fraction": 0..1 | None}, {"kind": "summarizing"}, {"kind": "docx"},
    {"kind": "diarizing", "fraction": 0..1 | None, "note": str}, {"kind": "diarized", "failed": bool}, {"kind": "whisper", "mb": int} (the speech model is being downloaded), {"kind": "speech", "bursts": {label: n}} or None."""
    if msg.startswith("Speech found: "):
        found = dict(part.rsplit("=", 1) for part in msg.removeprefix("Speech found: ").split("; ") if "=" in part)
        return {"kind": "speech", "bursts": {label: int(found[label]) for label in labels if found.get(label, "").isdigit()}}
    m = re.fullmatch(r"Downloading the Whisper model… (\d+) MB", msg)
    if m:
        return {"kind": "whisper", "mb": int(m.group(1))}
    m = re.fullmatch(r"Reading documents… (\d+) of (\d+)", msg)
    if m:
        return {"kind": "readdocs", "done": int(m.group(1)), "total": int(m.group(2))}
    if msg.startswith(SPEAKERS_FAILED):
        return {"kind": "diarized", "failed": True}
    m = re.fullmatch(r"Telling speakers apart… (\d+)%", msg)
    if m:
        return {"kind": "diarizing", "fraction": int(m.group(1)) / 100, "note": ""}
    if msg == MATCHING_VOICES:
        return {"kind": "diarizing", "fraction": 0.99, "note": "Matching voices"}
    m = re.fullmatch(r"Downloading speaker model (\d) of 2…", msg)
    if m:
        return {"kind": "diarizing", "fraction": 0.0, "note": f"Downloading model {m.group(1)} of 2"}
    if len(labels) > 1 and (re.fullmatch(rf"Found \d+ {re.escape(labels[1])} speaker\(s\)", msg) or msg == f"{labels[1]}: one speaker"):
        return {"kind": "diarized", "failed": False}
    if msg == NAMING:
        return {"kind": "naming"}
    if msg == SUMMARIZING:
        return {"kind": "summarizing"}
    if msg == DOCX:
        return {"kind": "docx"}
    for label in labels:
        m = re.fullmatch(rf"Transcribing {re.escape(label)}… (\d+)%", msg)
        if m:
            return {"kind": "transcribing", "label": label, "fraction": int(m.group(1)) / 100}
        if re.fullmatch(rf"Transcribing {re.escape(label)} \(\d+ speech bursts\)…", msg):
            return {"kind": "transcribing", "label": label, "fraction": None}
    return None
