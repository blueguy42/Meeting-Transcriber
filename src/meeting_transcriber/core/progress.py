"""What the pipeline reports while it works, as typed events.

Each event is a small frozen dataclass carrying its data and its display text (str(event) is the text shown and logged).
The job list (processing/jobs.py) reads the data, never the wording; what a report means for pause and cancel, and whether
it reports a problem, are fields too. Anything else reported is a Note: shown and logged, nothing more.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    """A progress report. Subclasses say what happened; these defaults fit most of them."""

    @property
    def text(self) -> str:
        raise NotImplementedError

    @property
    def may_interrupt(self) -> bool:
        """A pause or cancel asked for may stop the step at this report."""
        return True

    @property
    def uncancellable(self) -> bool:
        """From this report on the step cannot be stopped any more (the result files are being written)."""
        return False

    @property
    def problem(self) -> bool:
        """Something went wrong but the meeting goes on (logged as a warning)."""
        return False

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True)
class Note(Event):
    """Anything else worth showing: no step changes because of it."""
    message: str
    interruptible: bool = True
    is_problem: bool = False

    @property
    def text(self) -> str:
        return self.message

    @property
    def may_interrupt(self) -> bool:
        return self.interruptible

    @property
    def problem(self) -> bool:
        return self.is_problem


@dataclass(frozen=True)
class SpeechFound(Event):
    """Said once, before the first track is transcribed: the speech bursts of every track."""
    counts: tuple[tuple[str, int], ...]

    @property
    def bursts(self) -> dict[str, int]:
        return dict(self.counts)

    @property
    def text(self) -> str:
        return "Speech found: " + "; ".join(f"{label}={n}" for label, n in self.counts)


@dataclass(frozen=True)
class Transcribing(Event):
    label: str
    fraction: float | None = None  # None: it has only started (bursts says how many it will do)
    bursts: int | None = None

    @property
    def text(self) -> str:
        if self.fraction is None:
            return f"Transcribing {self.label} ({self.bursts} speech bursts)…"
        return f"Transcribing {self.label}… {self.fraction:.0%}"


@dataclass(frozen=True)
class ReadingDocuments(Event):
    done: int
    total: int

    @property
    def text(self) -> str:
        return f"Reading documents… {self.done} of {self.total}"


@dataclass(frozen=True)
class Diarizing(Event):
    """Telling the other speakers apart, `percent` done."""
    percent: int

    @property
    def text(self) -> str:
        return f"Telling speakers apart… {self.percent}%"


@dataclass(frozen=True)
class MatchingVoices(Event):
    @property
    def text(self) -> str:
        return "Telling speakers apart… matching voices"


@dataclass(frozen=True)
class DownloadingSpeakerModel(Event):
    n: int  # 1 or 2

    @property
    def text(self) -> str:
        return f"Downloading speaker model {self.n} of 2…"


@dataclass(frozen=True)
class DownloadingWhisper(Event):
    mb: int

    @property
    def text(self) -> str:
        return f"Downloading the Whisper model… {self.mb} MB"


@dataclass(frozen=True)
class SpeakersFound(Event):
    label: str
    count: int

    @property
    def text(self) -> str:
        return f"Found {self.count} {self.label} speaker(s)" if self.count > 1 else f"{self.label}: one speaker"


SPEAKERS_FAILED = "Speakers were not told apart: "  # (the start of SpeakersFailed's text)


@dataclass(frozen=True)
class SpeakersFailed(Event):
    """The transcript is kept without telling the other speakers apart."""
    reason: str

    @property
    def text(self) -> str:
        return SPEAKERS_FAILED + self.reason

    @property
    def problem(self) -> bool:
        return True


@dataclass(frozen=True)
class Naming(Event):
    @property
    def text(self) -> str:
        return "Naming speakers…"


@dataclass(frozen=True)
class NamingSkipped(Event):
    reason: str

    @property
    def text(self) -> str:
        return "Speaker names skipped: " + self.reason


@dataclass(frozen=True)
class Summarizing(Event):
    ai: str = "Claude"

    @property
    def text(self) -> str:
        return f"Summarizing with {self.ai}…"


@dataclass(frozen=True)
class Saving(Event):
    """The result files (the Word document) are being written: too late to pause or cancel from here."""

    @property
    def text(self) -> str:
        return "Creating Word document…"

    @property
    def uncancellable(self) -> bool:
        return True


# ---- the names the pipeline uses to make them
SUMMARIZING = Summarizing()
DOCX = Saving()
NAMING = Naming()
MATCHING_VOICES = MatchingVoices()


def summarizing(ai: str) -> Summarizing:
    return Summarizing(ai)


def transcribing(label: str, fraction: float | None = None, bursts: int | None = None) -> Transcribing:
    return Transcribing(label, fraction, bursts)


def speech_found(counts: dict[str, int]) -> SpeechFound:
    return SpeechFound(tuple(counts.items()))


def reading_documents(done: int, total: int) -> ReadingDocuments:
    return ReadingDocuments(done, total)


def diarizing(percent: int) -> Diarizing:
    return Diarizing(percent)


def downloading_model(n: int) -> DownloadingSpeakerModel:
    return DownloadingSpeakerModel(n)


def downloading_whisper(mb: int) -> DownloadingWhisper:
    return DownloadingWhisper(mb)


def speakers_found(label: str, count: int) -> SpeakersFound:
    return SpeakersFound(label, count)


def speakers_failed(reason: str) -> SpeakersFailed:
    return SpeakersFailed(reason)


def naming_skipped(reason: str) -> NamingSkipped:
    return NamingSkipped(reason)


@dataclass(frozen=True)
class WordExportFailed(Note):
    """The summary is written; only the .docx copy of it is missing."""


def word_export_failed(reason: str) -> WordExportFailed:
    return WordExportFailed(f"Word export failed (Markdown summary kept): {reason}", is_problem=True)


def audio_compression(note: str) -> Note:
    """Quick, and the transcript is already saved: a pause asked for now waits for the next step."""
    return Note(f"Audio compression: {note}", interruptible=False)


def event(report) -> Event:
    """A report as an event: a plain text (from code that only says something) becomes a Note."""
    return report if isinstance(report, Event) else Note(str(report))
