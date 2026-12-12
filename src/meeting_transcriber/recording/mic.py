"""The microphone track of a recording: mic.wav at 16 kHz, kept aligned with the recording's clock while the default
microphone changes, disappears or stalls (sounddevice; the default device comes from the platform layer)."""

import logging
import queue
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path

from .. import platforms
from .wavtools import make_resampler

log = logging.getLogger(__name__)

SR = 16000
MIC_CLOSE_TIMEOUT = 3.0  # seconds the microphone gets to shut down before it is given up on
MIC_STUCK = "The microphone didn't shut down. Quit Meeting Transcriber and open it again before your next recording."


MIC_BACK = "Your voice is being recorded again."


class MicCapture:
    """One per Recorder, used by each recording in turn (`start` ... `close`).

    paused / muted: whether the recording is paused (nothing is written) or the microphone muted (silence is written, so the
    file stays aligned); rel(t, origin): recording seconds between two wall-clock times, pauses left out; on_first(t): the
    first sound arrived; on_device_change(track, name): the microphone was switched; warn(text): tell the person."""

    def __init__(self, *, paused: Callable[[], bool], muted: Callable[[], bool], rel: Callable[[float, float], float],
                 on_first: Callable[[float], None], on_device_change: Callable[[str, str | None], None], warn: Callable[[str], None]):
        self._paused, self._muted, self._rel = paused, muted, rel
        self._on_first, self._on_device_change, self.warn = on_first, on_device_change, warn
        self.first: float | None = None  # when this recording's first microphone sound arrived (wall clock)
        self.events: list[dict] = []  # device changes during the recording (wall clock)
        self.start_device: str | None = None  # the default input when the recording started
        self.stuck = False  # a stream never finished closing: audio is unusable until the app is restarted (see _drop)
        self._stream = None
        self._wav = None
        self._q: queue.Queue = queue.Queue()
        self._writer: threading.Thread | None = None
        self._lock = threading.Lock()  # guards opening/closing the stream (watcher vs. close)
        self._stop = threading.Event()
        self._watcher: threading.Thread | None = None
        self._dev: int | None = None  # default input device the stream was opened on
        self._last = 0.0  # when the callback last ran
        self._written = 0  # samples written to mic.wav (at SR)
        self._resync = False  # the stream was reopened, or the recording resumed: the next sound decides the padding
        self._lost = False

    def start(self, path: Path) -> None:
        devices = platforms.current().audio_devices
        self._wav = wave.open(str(path), "wb")
        self._wav.setnchannels(1)
        self._wav.setsampwidth(2)
        self._wav.setframerate(SR)
        self._writer = threading.Thread(target=self._write_loop, daemon=True)
        self._writer.start()
        self._stop.clear()
        self.first = None
        self._written = 0
        self._resync = False
        self._lost = False
        self.events = []
        self.start_device = devices.name(devices.default_input())
        if self.open():
            self._watcher = threading.Thread(target=self._watch, daemon=True)
            self._watcher.start()

    def resync(self) -> None:
        """The recording resumed: the clock moved on without the file, so the paused time is not padded."""
        self._resync = True

    def open(self) -> bool:
        """Open the default input at 16 kHz, or at its own rate with our own resampler. Warns and returns False on failure."""
        import sounddevice as sd

        resampler = None

        def cb(indata, frames, time_info, status):
            now = time.time()
            self._last = now
            if self._paused():  # nothing is written while paused: the file just carries on afterwards
                return
            if self.first is None:
                self.first = now
                self._on_first(now)  # (no disk work on the audio thread: the recorder only raises a flag)
            pcm = indata[:, 0] if resampler else indata  # fallback path may deliver several channels
            if resampler:
                pcm = resampler(pcm)
            if self._resync:  # reopened after a device change: keep the file aligned with the clock
                self._resync = False
                gap = int(self._rel(now, self.first) * SR) - self._written - len(pcm)
                if gap > 0:
                    self._q.put(bytes(gap * 2))
                    self._written += gap
            self._written += len(pcm)
            # muted: keep the file running (so it stays aligned with the clock) but write silence
            self._q.put(bytes(pcm.nbytes) if self._muted() else bytes(pcm))

        self._dev = platforms.current().audio_devices.default_input()
        self._last = time.time()
        try:
            try:
                self._stream = sd.InputStream(samplerate=SR, channels=1, dtype="int16", callback=cb)
                self._stream.start()
            except Exception as e:
                # CoreAudio (-10851 "Invalid Property Value") rejects 16 kHz on some inputs, e.g. Bluetooth
                # headsets and aggregate devices. Open it at its own rate and resample ourselves.
                log.info("The microphone rejected %d Hz (%s); retrying at the device rate", SR, e)
                if self._stream is not None:
                    self._stream.close()
                info = sd.query_devices(kind="input")
                rate = int(info["default_samplerate"])
                resampler = make_resampler(rate, SR)
                self._stream = sd.InputStream(samplerate=rate, channels=1, dtype="int16", callback=cb)
                self._stream.start()
            return True
        except Exception as e:  # no mic permission / no device
            log.warning("The microphone is unavailable: %s", e)
            if not self._lost:  # once per outage, not on every retry
                self.warn("The microphone isn't available, so your voice isn't being recorded.")
            self._stream = None
            return False

    def _drop(self) -> None:
        """Close the microphone stream, without ever hanging the app on it.

        Stopping a stream can deadlock inside CoreAudio (PortAudio's IO thread and the caller each wait for the other's
        lock). So it is closed on a thread of its own: if that doesn't come back it is left behind, the recording is
        finished as usual, and `stuck` says that no stream may be touched again in this process."""
        stream, self._stream = self._stream, None
        if stream is None:
            return

        def close():
            try:
                stream.stop()
                stream.close()
            except Exception:
                log.warning("Could not close the microphone stream", exc_info=True)

        closer = threading.Thread(target=close, daemon=True)
        closer.start()
        closer.join(MIC_CLOSE_TIMEOUT)
        if closer.is_alive():
            self.stuck = True
            self.warn(MIC_STUCK)

    def _watch(self) -> None:
        """Follow the default microphone: reopen when it changes, vanishes or stops delivering audio.

        The gap is filled with silence so mic.wav stays aligned with the clock and the system track."""
        import sounddevice as sd

        devices = platforms.current().audio_devices
        pending = None  # the switch / stall being handled, logged once the mic is open again
        while not self._stop.wait(1.0):
            with self._lock:
                if self._stop.is_set():
                    return
                cur = devices.default_input()
                if self._stream is None:  # lost earlier: retry until a device is back
                    reason = "retry"
                elif cur is not None and self._dev is not None and cur != self._dev:
                    reason = "changed"
                elif not self._stream.active or time.time() - self._last > 3:
                    reason = "stalled"
                else:
                    continue
                if reason != "retry":
                    pending = {"t": time.time(), "event": "switched" if reason == "changed" else "stalled"}
                    self._drop()
                    if self.stuck:  # nothing can be reopened: the rest of this recording has no microphone
                        self.events.append({**pending, "event": "lost"})
                        return
                    if not self._lost:
                        log.info("The microphone changed or disconnected; reopening it")
                try:  # PortAudio only sees devices that existed when it was initialised
                    sd._terminate()
                    sd._initialize()
                except Exception:
                    log.warning("Could not restart PortAudio to see the new microphone", exc_info=True)
                self._resync = True
                if self.open():
                    if self._lost:
                        self.warn(MIC_BACK)
                    self._lost = False
                    try:
                        name = sd.query_devices(kind="input")["name"]
                    except Exception:
                        log.debug("Could not read the new microphone's name", exc_info=True)
                        name = None
                    if pending is None:  # back after a spell with no mic
                        pending = {"t": time.time(), "event": "restored"}
                    self.events.append({**pending, "device": name})
                    if pending["event"] in ("switched", "restored"):
                        self._on_device_change("mic", name)
                    pending = None
                else:
                    if not self._lost:  # one entry per outage, not one per retry
                        self.events.append({**pending, "event": "lost"})
                    pending = None
                    self._lost = True

    def _write_loop(self) -> None:
        while True:
            chunk = self._q.get()
            if chunk is None:
                return
            self._wav.writeframes(chunk)

    def close(self) -> None:
        """Stop the watcher, the stream and the writer, and finish mic.wav. Safe to call twice and after a partial start."""
        self._stop.set()
        if self._watcher is not None:
            self._watcher.join(timeout=10)
            self._watcher = None
        with self._lock:
            self._drop()
        if self._writer is not None:
            self._q.put(None)
            self._writer.join(timeout=5)
            self._writer = None
        if self._wav is not None:
            try:
                self._wav.close()
            except Exception:
                log.warning("Could not close the microphone WAV file", exc_info=True)
            self._wav = None
