"""Notices when the default microphone or sound output is switched while nothing is being recorded (during a recording the
Recorder follows the devices itself)."""

import logging
import threading

from .. import platforms

log = logging.getLogger(__name__)


class DeviceWatcher:
    """Looks at the default input and output (platforms: AudioDevices) once a second. A change is reported with the new device's name, but only
    while `active()` says so (the baseline keeps following the devices either way, so nothing stale is reported later)."""

    def __init__(self, on_change, active=lambda: True, interval: float = 1.0):
        self.on_change = on_change  # ("mic" | "system", device name); called from the watcher thread
        self.active = active
        self.interval = interval
        devices = platforms.current().audio_devices
        self._last = {"mic": devices.default_input(), "system": devices.default_output()}
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.poll()

    def poll(self) -> None:
        devices = platforms.current().audio_devices
        for track, current in (("mic", devices.default_input), ("system", devices.default_output)):
            new = current()
            if new is None or new == self._last[track]:
                continue
            self._last[track] = new
            name = devices.name(new)
            if name and self.active():
                try:
                    self.on_change(track, name)
                except Exception:
                    log.warning("Telling about a device change failed", exc_info=True)
