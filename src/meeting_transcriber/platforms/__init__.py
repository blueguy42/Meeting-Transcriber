"""The platform layer: which implementation of each OS capability this process uses.

    from ..platforms import current
    current().processes.terminate_tree(proc)

`current()` (a Factory) picks the implementations for `sys.platform` once. `use(...)` replaces them, for tests or for a
caller that needs another one (Dependency Injection without threading a parameter through every call). On a system that
has no implementation yet, each capability raises PlatformNotSupportedError when it is *used*, so everything still imports
and the parts that do not need it keep working.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace

from ..core.errors import PlatformNotSupportedError
from .interfaces import (AudioCodec, AudioDevices, Desktop, PdfDocuments, ProcessControl, ScreenCapture, SystemAudioCapture,
                         TextRecognition)

__all__ = ["Platform", "current", "use", "for_system", "app_bundle", "PlatformNotSupportedError",
           "AudioCodec", "AudioDevices", "Desktop", "PdfDocuments", "ProcessControl", "ScreenCapture", "SystemAudioCapture",
           "TextRecognition"]


@dataclass(frozen=True)
class Platform:
    name: str
    processes: ProcessControl
    audio_codec: AudioCodec
    system_audio: SystemAudioCapture
    audio_devices: AudioDevices
    desktop: Desktop
    text_recognition: TextRecognition
    pdf: PdfDocuments
    screen: ScreenCapture


class Unsupported:
    """Stands in for a capability with no implementation on this system: says so when used, honestly (no fake behaviour)."""

    formats: Mapping[str, str] = {}

    def __init__(self, capability: str, system: str):
        self.capability, self.system = capability, system

    def available(self) -> bool:
        return False

    def _fail(self, *_a, **_k):
        raise PlatformNotSupportedError(self.capability, self.system)

    isolated = terminate_tree = tool_env = lower_priority = duration = compress = decode = start = _fail
    open = reveal = open_privacy_settings = read_picture = pointer = grab_display = to_image = _fail


class UnknownDevices:
    """No way to ask this system for its default devices: every answer is "cannot tell" (None), so a recording simply does
    not follow device changes. Nothing is made up."""

    def default_input(self) -> None:
        return None

    def default_output(self) -> None:
        return None

    def name(self, device) -> None:
        return None


def for_system(system: str) -> Platform:
    """The implementations for a `sys.platform` value."""
    if system == "darwin":
        from .macos import AfconvertCodec, CoreAudioDevices, MacDesktop, PosixProcessControl, ScreenCaptureKitAudio
        from .quartz import PdfKitDocuments, QuartzScreen, VisionTextRecognition

        return Platform("macos", PosixProcessControl(), AfconvertCodec(), ScreenCaptureKitAudio(), CoreAudioDevices(), MacDesktop(),
                        VisionTextRecognition(), PdfKitDocuments(), QuartzScreen())
    return Platform(system, Unsupported("Running Claude Code", system), Unsupported("Audio compression", system),
                    Unsupported("System audio recording", system), UnknownDevices(),
                    Unsupported("Opening files and system settings", system), Unsupported("Text recognition", system),
                    Unsupported("Reading PDFs", system), Unsupported("Screenshots", system))


_lock = threading.Lock()
_current: Platform | None = None


def current() -> Platform:
    global _current
    with _lock:
        if _current is None:
            _current = for_system(sys.platform)
        return _current


@contextlib.contextmanager
def use(platform: Platform | None = None, **providers) -> Iterator[Platform]:
    """Use `platform` (or the current one with some providers replaced) inside the `with` block."""
    global _current
    before = current()
    chosen = replace(platform or before, **providers)
    with _lock:
        _current = chosen
    try:
        yield chosen
    finally:
        with _lock:
            _current = before


def run_isolated(cmd: list[str], **kwargs) -> subprocess.Popen:
    """Start `cmd` as a process tree of its own (see ProcessControl)."""
    return subprocess.Popen(cmd, **current().processes.isolated(), **kwargs)


def tool_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    import os

    return current().processes.tool_env(os.environ if base is None else base)


def app_bundle():
    """The installed app this process runs inside (on macOS the .app, found from where its Python environment is), or None
    when it runs from a source checkout or a plain install."""
    if sys.platform == "darwin":
        from .macos import app_bundle as bundle

        return bundle()
    return None
