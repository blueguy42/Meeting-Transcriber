"""A meeting folder. This is the one place that knows what is inside it and what each file is called:

    meta.json                      what the recording knew (start time, offsets, pauses, device changes)
    recordings/mic.wav, system.wav the audio (compressed to .m4a / .flac after transcribing)
    shots/shot_<seconds>.jpg       screenshots, named by the second of the recording they were taken
    speakers.json                  the speakers: which voice each line came from, and the history of their names (see speaker_store.py)
    notes.txt                      what you typed in the notes panel
    documents/                     the documents you added (and, in extracted/, the text read from them)
    transcribe.partial.json        where a paused transcription stopped
    transcript.md, summary-<style>.md, summary.docx   the results
"""

import json
import re
from datetime import datetime
from pathlib import Path

from ..core import fileio

RECORDINGS = "recordings"


class Meeting:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def __repr__(self) -> str:
        return f"Meeting({str(self.folder)!r})"

    def __eq__(self, other) -> bool:
        return isinstance(other, Meeting) and self.folder == other.folder

    def __hash__(self) -> int:
        return hash(self.folder)

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def display_name(self) -> str:
        """The title, or the date and time while it has none ("11 Dec, 11:02"); a folder named otherwise keeps its name."""
        m = re.match(r"^(\d{4}-\d{2}-\d{2}_\d{4})(?:-\d+)?(?: - (.+))?$", self.name)
        if not m:
            return self.name
        if m.group(2):
            return m.group(2)
        try:
            at = datetime.strptime(m.group(1), "%Y-%m-%d_%H%M")
        except ValueError:
            return self.name
        return f"{at.day} {at:%b, %H:%M}"

    # ---- where things are
    @property
    def meta_file(self) -> Path:
        return self.folder / "meta.json"

    @property
    def shots_dir(self) -> Path:
        return self.folder / "shots"

    @property
    def recordings_dir(self) -> Path:
        return self.folder / RECORDINGS

    @property
    def audio_dir(self) -> Path:
        """Where the tracks live: recordings/ (older meetings kept them in the meeting folder itself)."""
        return self.recordings_dir if self.recordings_dir.is_dir() else self.folder

    @property
    def speakers_file(self) -> Path:
        return self.folder / "speakers.json"

    @property
    def old_speaker_lines_file(self) -> Path:  # (earlier layout, converted by speaker_store)
        return self.folder / "speakers.lines.json"

    @property
    def old_speakers_log_file(self) -> Path:
        return self.folder / "speakers.log.json"

    @property
    def notes_file(self) -> Path:
        return self.folder / "notes.txt"

    @property
    def documents_dir(self) -> Path:
        return self.folder / "documents"

    @property
    def extracted_dir(self) -> Path:
        return self.documents_dir / "extracted"

    @property
    def documents_manifest(self) -> Path:
        return self.documents_dir / "documents.json"

    @property
    def partial_file(self) -> Path:
        return self.folder / "transcribe.partial.json"

    @property
    def transcript_file(self) -> Path:
        legacy = self.folder / "transcript" / "transcript.md"  # older meetings
        new = self.folder / "transcript.md"
        return legacy if legacy.exists() and not new.exists() else new

    @property
    def new_transcript_file(self) -> Path:
        """Where a transcript is written (always the current location)."""
        return self.folder / "transcript.md"

    @property
    def docx_file(self) -> Path:
        return self.folder / "summary.docx"

    def summary_file(self, style: str) -> Path:
        return self.folder / f"summary-{Path(style).name}.md"

    def summaries(self) -> list[Path]:
        """The summary-<style>.md files, newest first."""
        return sorted(self.folder.glob("summary-*.md"), key=lambda p: p.stat().st_mtime, reverse=True)

    def shot_file(self, seconds: int) -> Path:
        return self.shots_dir / f"shot_{seconds:05d}.jpg"

    def shot_files(self) -> list[Path]:
        return sorted(self.shots_dir.glob("shot_*.jpg"))

    # ---- what is there
    @property
    def has_recording(self) -> bool:
        """Was it recorded by this app (it has meta.json)?"""
        return self.meta_file.exists()

    @property
    def has_transcript(self) -> bool:
        return self.transcript_file.exists()

    # ---- meta.json
    def read_meta(self) -> dict:
        return json.loads(self.meta_file.read_text(encoding="utf-8"))

    def write_meta(self, meta: dict) -> None:
        """Replace meta.json in one step: a reader (or a crash) sees the old file or the new one, never half of one."""
        fileio.write_json(self.meta_file, meta, indent=2)

    # ---- the folder itself
    def create(self) -> None:
        """A fresh meeting folder; it must not exist yet. Only you can open it (0700): a meetings folder in /Users/Shared
        or on an external disk would otherwise let other people on this Mac read the recordings and transcripts."""
        self.folder.mkdir(parents=True, mode=0o700)
        self.folder.chmod(0o700)  # (whatever the umask)
        self.shots_dir.mkdir()
        self.recordings_dir.mkdir()
