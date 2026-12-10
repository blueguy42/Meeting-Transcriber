"""What the platform-independent core needs from the operating system, and nothing more.

Only capabilities that genuinely differ between macOS and Windows *and* that the core uses are here. The macOS UI shell (AppKit windows, the menu bar, hotkeys,
dialogs) is not abstracted: it is replaced per platform as a whole, not piece by piece.

Each Protocol is small on purpose (interface segregation): an implementation can provide one capability without the others.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:  # (only for the annotations: the platform layer must not import the recorder at import time)
    from .helper_protocol import HelperProcess


@runtime_checkable
class ProcessControl(Protocol):
    """Running a command-line tool (Claude Code) as a process tree that can be stopped as a whole."""

    def isolated(self) -> dict:
        """Extra subprocess.Popen keyword arguments that give the child (and everything it starts) a group of its own."""
        ...

    def terminate_tree(self, proc: subprocess.Popen, force: bool = False) -> None:
        """Stop the child and everything it started. Never raises if it is already gone."""
        ...

    def tool_env(self, base: Mapping[str, str]) -> dict[str, str]:
        """`base` with the places command-line tools are usually installed added to PATH."""
        ...

    def lower_priority(self, whole_process: bool = False) -> None:
        """Run the calling thread (or, with whole_process, this process) below the app and the call it may be recording.
        Raises OSError if the system refuses."""
        ...


@runtime_checkable
class AudioCodec(Protocol):
    """Shrinking recordings after transcription and reading them back."""

    formats: Mapping[str, str]  # compression setting ("aac", "flac") -> file extension

    def available(self) -> bool: ...

    def duration(self, path: Path) -> float | None:
        """Seconds of audio in `path`, or None if that cannot be told."""
        ...

    def compress(self, wav: Path, dst: Path, mode: str) -> None:
        """Write `wav` compressed as `mode` to `dst`. Raises AppError with the tool's message on failure."""
        ...

    def decode(self, src: Path, out: Path) -> None:
        """Decode a compressed track to a 16 kHz mono 16-bit WAV at `out`. Raises on failure."""
        ...


@runtime_checkable
class AudioDevices(Protocol):
    """Which microphone and sound output are the system's defaults now, and their names (a recording follows them)."""

    def default_input(self) -> int | None:
        """The default input device's id, or None if that cannot be told."""
        ...

    def default_output(self) -> int | None: ...

    def name(self, device: int | None) -> str | None:
        """A device's name as people know it, or None."""
        ...


@runtime_checkable
class Desktop(Protocol):
    """Handing things to the desktop: opening a file, folder or link with what the system uses for it, showing a file in the
    file manager, and the system settings where a permission is switched on."""

    def open(self, target: str | Path) -> None: ...

    def reveal(self, path: str | Path) -> None: ...

    def open_privacy_settings(self, which: str) -> None:
        """The settings page for a permission: "microphone" or "screen" (screen and system-audio recording)."""
        ...


@runtime_checkable
class TextRecognition(Protocol):
    """Reading the text in a picture, on this computer."""

    def available(self) -> bool: ...

    def read_picture(self, data: bytes, skip_small: bool = False) -> list[str] | None:
        """The lines of text in an encoded picture (PNG, JPEG...), top to bottom. None if it is not a picture; with
        skip_small, [] for one too small to hold a document (an icon, a logo)."""
        ...


class PdfDocument(Protocol):
    page_count: int

    def text(self, i: int) -> str:
        """Page i's own text (empty for a scanned page)."""
        ...

    def read_page(self, i: int) -> list[str]:
        """Page i read as a picture by text recognition: its lines, top to bottom."""
        ...


@runtime_checkable
class PdfDocuments(Protocol):
    def open(self, path: Path) -> PdfDocument:
        """Raises RuntimeError("not a readable PDF") or RuntimeError("Password-protected")."""
        ...


@runtime_checkable
class ScreenCapture(Protocol):
    """Where the pointer is, and a picture of the display under it."""

    def pointer(self) -> tuple[float, float]:
        """In points, from the top left of the main display."""
        ...

    def grab_display(self, x: float, y: float):
        """The display under (x, y) at its real pixel resolution, as a Pillow image."""
        ...

    def to_image(self, native):
        """A picture in the system's own form (on macOS a CGImage, as the screenshot area chooser has) as a Pillow image."""
        ...


@runtime_checkable
class SystemAudioCapture(Protocol):
    """Recording what the computer plays (the other people in a call) to a WAV file, through a native helper that speaks
    platforms/helper_protocol.py."""

    def available(self) -> bool: ...

    def start(self, out: Path, muted: bool) -> HelperProcess: ...
