"""The system-audio track of a recording: system.wav, written by a native helper that speaks platforms/helper_protocol.py
(on macOS the Swift sck-audio), plus the sound output changes during the recording."""

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .. import platforms
from ..core.wav import repair_header
from ..platforms import helper_protocol as helper

log = logging.getLogger(__name__)


class SystemAudioTrack:
    """One per Recorder, used by each recording in turn (`start` ... `close`).

    on_first(t): the helper's first sound arrived; on_device_change(track, name): the output was switched;
    on_unconfirmed(command): a version 2 helper did not confirm a mute or unmute; warn(text): tell the person."""

    def __init__(self, *, on_first: Callable[[float], None], on_device_change: Callable[[str, str | None], None],
                 on_unconfirmed: Callable[[helper.Command], None], warn: Callable[[str], None]):
        self._on_first, self._on_device_change, self._on_unconfirmed, self.warn = on_first, on_device_change, on_unconfirmed, warn
        self.proc: helper.HelperProcess | None = None  # the helper of the recording that is going on
        self.events: list[dict] = []  # default output changes during the recording (wall clock)
        self.start_device: str | None = None  # the default output when the recording started
        self._path: Path | None = None
        self._current: object = None  # what the running reader belongs to: a line read for an older one is dropped
        self._stop = threading.Event()
        self._watcher: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.proc is not None

    def start(self, path: Path, muted: bool) -> bool:
        """Start the helper writing `path`. False (and a warning) if there is no helper on this system."""
        capture = platforms.current().system_audio
        devices = platforms.current().audio_devices
        self.events = []
        self.start_device = devices.name(devices.default_output())
        if not capture.available():
            self.warn("The system audio helper is missing, so only your voice is being recorded.")
            return False
        self.proc = capture.start(path, muted)
        self.proc.on_unconfirmed = self._on_unconfirmed
        self._path = path
        self._current = token = object()
        threading.Thread(target=self._read, args=(self.proc, token), daemon=True).start()
        self._stop.clear()
        self._watcher = threading.Thread(target=self._watch_output, daemon=True)
        self._watcher.start()
        return True

    def send(self, command: helper.Command) -> bool:
        """False when there is no helper, or it has gone. Never waits on the helper (see HelperProcess.send)."""
        return self.proc is not None and self.proc.send(command)

    def _read(self, proc, token) -> None:
        """Read one helper's output for one recording. A line still in the pipe when that recording has ended (and maybe the
        next one started) is not this recording's: it is dropped, never given to the next one."""
        try:
            for line in proc.stdout:
                if self._current is not token:
                    continue  # (keep reading to the end, so the helper is never blocked writing)
                event = helper.parse(line)
                proc.observe(event)
                if event.kind is helper.EventKind.FIRST:
                    self._on_first(event.at)
                elif event.kind is helper.EventKind.ERROR:
                    self.warn(f"System audio: {event.message}. Check the Screen Recording permission.")
                elif event.kind is helper.EventKind.RESTARTED:
                    log.info("System audio capture was restarted by the helper (the file stays aligned)")
                elif event.kind is helper.EventKind.HELLO:
                    log.info("The system audio helper speaks protocol version %s", event.version)
        finally:
            close = getattr(proc.stdout, "close", None)  # (read to the end: the helper has gone)
            if close is not None:
                close()

    def _watch_output(self) -> None:
        """Log changes of the default output device. System audio is captured from the whole display, so it keeps
        recording across a change; this only notes which device it was playing through."""
        devices = platforms.current().audio_devices
        cur = devices.default_output()
        while not self._stop.wait(1.0):
            new = devices.default_output()
            if new is not None and new != cur:
                cur = new
                name = devices.name(new)
                self.events.append({"t": time.time(), "event": "switched", "device": name})
                self._on_device_change("system", name)

    def close(self) -> None:
        """Stop the output watcher and the helper (SIGINT, then kill if it does not finish the file in time). A helper that
        had to be killed may leave a WAV header that does not say how long it is: it is repaired from the file's size."""
        self._stop.set()
        self._current = None
        if self._watcher is not None:
            self._watcher.join(timeout=5)
            self._watcher = None
        if self.proc is not None:
            code = self.proc.stop()
            self.proc = None
            if code != 0 and self._path is not None and self._path.exists():
                try:
                    if repair_header(self._path):
                        log.warning("system.wav was not finished by the helper; its header was repaired from the file size")
                except Exception:
                    log.warning("Could not repair the header of %s", self._path, exc_info=True)
        self._path = None
