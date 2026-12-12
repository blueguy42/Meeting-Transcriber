"""A recording session: the meeting folder, its clock, pauses and mutes, meta.json and screenshots. The sound itself is
captured by two tracks, each its own class: the microphone (mic.py) and the system audio helper (system_audio.py).

What a meeting folder holds is described in meetings/meeting.py."""

import logging
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from ..meetings.meeting import Meeting
from ..settings.model import Settings
from ..platforms import helper_protocol as helper
from .clock import RecordingClock
from .device_events import merged_events
from .mic import MIC_STUCK, SR, MicCapture  # noqa: F401  (SR, MIC_STUCK: also read from here)
from .screen import grab_display, mouse_position, screen_access
from .system_audio import SystemAudioTrack
from .wavtools import cut_wav

log = logging.getLogger(__name__)


class Recorder:
    """The recording session (the plan calls it RecordingSession; the name Recorder is kept, as the app and the command line
    use it)."""

    def __init__(self, cfg: Settings, on_warning=print):
        self.cfg = cfg
        self.warn = on_warning
        self.meeting: Meeting | None = None
        self.clock = RecordingClock()  # the recording's own time: wall time minus pauses (see clock.py)
        self.mic_first: float | None = None
        self.sys_first: float | None = None
        self.on_device_change = None  # ("mic" | "system", device name): called from a watcher thread when the device was switched
        self.mic = MicCapture(paused=lambda: self.clock.paused, muted=lambda: self.mic_muted, rel=lambda t, o: self.clock.rel(t, o),
                              on_first=self._mic_started, on_device_change=self._device_changed, warn=lambda m: self.warn(m))
        self.system = SystemAudioTrack(on_first=self._system_started, on_device_change=self._device_changed,
                                       on_unconfirmed=self._unconfirmed, warn=lambda m: self.warn(m))
        self.shot_count = 0
        self.mic_muted = False
        self.sys_muted = False
        self._mute_start: dict[str, float | None] = {"mic": None, "system": None}  # wall clock, while muted
        self._mute_spans: dict[str, list[tuple[float, float]]] = {"mic": [], "system": []}
        self._mute_lock = threading.Lock()
        # meta.json is saved while recording too, so a crash leaves a recording that can still be transcribed. One thread does it
        # (the audio callbacks only raise the flag), one lock keeps the final save from overlapping a running one.
        self._meta_lock = threading.Lock()
        self._meta_dirty = threading.Event()
        self._meta_stop = threading.Event()
        self._meta_thread: threading.Thread | None = None

    @property
    def mic_stuck(self) -> bool:
        """A microphone stream never finished closing: no recording can start until the app is restarted."""
        return self.mic.stuck

    @property
    def recording(self) -> bool:
        return self.meeting is not None

    @property
    def t0(self) -> float:
        """When the recording started (wall clock)."""
        return self.clock.t0

    @property
    def paused(self) -> bool:
        """A real pause: nothing is recorded, and the time does not count."""
        return self.clock.paused

    def elapsed(self) -> float:
        """Seconds of recording so far, not counting pauses (what the timer, notes and screenshots use)."""
        return self.clock.elapsed() if self.recording else 0.0

    def start(self) -> Meeting:
        if self.recording:
            raise RuntimeError("already recording")
        if self.mic_stuck:
            raise RuntimeError(MIC_STUCK)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        d = self.cfg.meetings_dir / stamp
        n = 2
        while d.exists():
            d = self.cfg.meetings_dir / f"{stamp}-{n}"
            n += 1
        meeting = Meeting(d)
        meeting.create()
        self.meeting = meeting
        self.clock.start(time.time())
        self.mic_first = self.sys_first = None
        self.shot_count = 0
        # mutes are set any time and carry over: one that is on at the start counts from the start
        self._mute_start = {"mic": self.t0 if self.mic_muted else None, "system": self.t0 if self.sys_muted else None}
        self._mute_spans = {"mic": [], "system": []}
        try:
            self._start_capture(meeting)
            self._start_meta_saver()
        except Exception:
            # Don't leave a half-started recording (open files, a running helper) behind.
            self._close()
            self.meeting = None
            shutil.rmtree(meeting.folder, ignore_errors=True)
            raise
        return meeting

    def _start_capture(self, meeting: Meeting) -> None:
        self.system.start(meeting.recordings_dir / "system.wav", self.sys_muted)
        self.mic.start(meeting.recordings_dir / "mic.wav")

    def _mic_started(self, at: float) -> None:
        self.mic_first = at
        self._meta_dirty.set()  # (the saver writes it: no disk work on the audio thread)

    def _system_started(self, at: float) -> None:
        self.sys_first = at
        self._meta_dirty.set()

    def _unconfirmed(self, command: helper.Command) -> None:
        if command is helper.Command.MUTE:
            self.warn("The system audio mute may not have worked: what is played may still be recorded.")
        else:
            self.warn("Unmuting the system audio may not have worked: it may stay silent.")

    def _device_changed(self, track: str, name: str | None) -> None:
        if name and self.on_device_change is not None:
            try:
                self.on_device_change(track, name)
            except Exception:
                log.warning("Telling about a device change failed", exc_info=True)

    # ---- mute: the audio is replaced by silence at the source, so what was said is never saved
    def set_muted(self, track: str, muted: bool) -> bool:
        """Mute or unmute "mic" or "system", recording or not (it applies to the next recording too).
        Returns False if the system audio helper is running but can't be reached."""
        with self._mute_lock:
            if track == "system":
                if self.recording and not self.paused and not self.system.send(helper.Command.for_muted(muted)):  # paused: the helper stays silent until resume
                    return False
                self.sys_muted = muted
            else:
                self.mic_muted = muted
            if not self.recording:
                return True
            self._meta_dirty.set()
            now = time.time()
            if muted and self._mute_start[track] is None:
                self._mute_start[track] = now
            elif not muted and self._mute_start[track] is not None:
                self._mute_spans[track].append((self._mute_start[track], now))
                self._mute_start[track] = None
        return True

    # ---- pause: nothing is recorded, and the paused time is not counted (see clock.py)
    def pause(self) -> bool:
        """Stop recording until resume(). The microphone stops writing; the system audio helper writes silence that is cut
        out when the recording ends. False if it can't be done."""
        with self._mute_lock:
            if not self.recording or self.paused:
                return False
            if self.system.running and not self.system.send(helper.Command.MUTE):
                return False
            self.clock.pause()
            self._meta_dirty.set()
        return True

    def resume(self) -> bool:
        with self._mute_lock:
            if not self.recording or not self.paused:
                return False
            now = time.time()
            if self.system.running:
                self.system.send(helper.Command.for_muted(self.sys_muted))  # back to the mute you had set
            self.clock.resume(now)
            self.mic.resync()  # the clock moved on without the file: no padding for the paused time
            self._meta_dirty.set()
        return True

    def cancel(self) -> Meeting | None:
        """Stop and throw the recording away: the meeting folder is deleted. Returns the meeting that was deleted."""
        if not self.recording:
            return None
        meeting = self.meeting
        try:
            self._close()
        finally:
            self.meeting = None
            self.clock.resume()
        root = Path(self.cfg.meetings_dir).resolve()
        if meeting.folder.resolve().parent == root:  # only ever a meeting folder inside the meetings folder
            shutil.rmtree(meeting.folder, ignore_errors=True)
        return meeting

    def screenshot(self) -> Path | None:
        """The whole screen under the mouse, saved at once (the command line uses this; the app lets you choose an area)."""
        if not self.recording:
            return None
        self.require_screen_access()
        secs = time.time() - self.t0
        x, y = mouse_position()
        return self.save_shot(grab_display(x, y), secs)

    @staticmethod
    def require_screen_access() -> None:
        if not screen_access():
            raise RuntimeError("Screen Recording permission needed: allow Meeting Transcriber in System Settings, then restart it")

    def save_shot(self, img, secs: float) -> Path | None:
        """Save a picture (the whole screen or a chosen area) as shots/shot_<seconds>.jpg, scaled by screenshot_scale.
        `secs` is how far into the recording the picture was taken: the moment the screen froze."""
        if not self.recording:
            return None
        from PIL import Image

        scale = self.cfg.screenshot_scale
        if scale < 100:
            img = img.resize((round(img.width * scale / 100), round(img.height * scale / 100)), Image.LANCZOS)
        n = int(secs)
        while self.meeting.shot_file(n).exists():  # two shots in one second
            n += 1
        path = self.meeting.shot_file(n)
        img.save(path, quality=80)
        self.shot_count += 1
        return path

    def delete_shot(self, name: str) -> bool:
        """Throw away one of this recording's screenshots (by file name): it never reaches the transcript or the summary."""
        if not self.recording:
            return False
        path = next((p for p in self.meeting.shot_files() if p.name == name), None)
        if path is None:
            return False
        path.unlink(missing_ok=True)
        self.shot_count = max(self.shot_count - 1, 0)
        return True

    @property
    def origin_delay(self) -> float:
        """Seconds between pressing record and the first sound: screenshot file names count from the former, the transcript from the latter."""
        firsts = [t for t in (self.mic_first, self.sys_first) if t]
        return min(firsts) - self.t0 if firsts else 0.0

    def _close(self) -> None:
        """Stop everything that may be running. Safe to call twice and after a partial start."""
        self._stop_meta_saver()  # first: nothing may write into the folder once it is being finished or deleted
        self.mic.close()
        self.system.close()  # SIGINT, then kill if it does not finish the file in time (see helper_protocol)

    # ---- meta.json: what this recording knew, saved at the start, kept up to date, and finished when it stops
    def _start_meta_saver(self) -> None:
        self._meta_stop.clear()
        self._meta_dirty.clear()
        self._save_meta(time.time(), complete=False)  # from the first moment there is a recording to recover
        self._meta_thread = threading.Thread(target=self._meta_loop, daemon=True)
        self._meta_thread.start()

    def _stop_meta_saver(self) -> None:
        self._meta_stop.set()
        self._meta_dirty.set()
        if self._meta_thread is not None:
            self._meta_thread.join(timeout=5)
            self._meta_thread = None

    def _meta_loop(self) -> None:
        """Save when something worth saving happened (a track started, a pause, a mute), and every 10 seconds anyway
        (the length of the recording so far). A burst of changes is one save."""
        while not self._meta_stop.is_set():
            self._meta_dirty.wait(10)
            if self._meta_stop.wait(0.5):  # let a burst of changes finish
                return
            self._meta_dirty.clear()
            try:
                self._save_meta(time.time(), complete=False)
            except Exception:
                log.warning("Could not save meta.json while recording (the next change tries again; stopping saves it)", exc_info=True)

    def _save_meta(self, end: float, complete: bool) -> None:
        with self._meta_lock:
            meeting = self.meeting
            if meeting is not None and meeting.folder.exists():
                meeting.write_meta(self._build_meta(end, complete))
            if complete:  # the final save: let go of the meeting under the same lock, so no save can come after it
                self.meeting = None

    def _build_meta(self, end: float, complete: bool) -> dict:
        with self._mute_lock:  # pause, resume and mute change these together
            pauses = list(self.clock.pauses) + ([(self.clock.pause_start, end)] if self.clock.pause_start is not None else [])
            mute_start, mute_spans = dict(self._mute_start), {k: list(v) for k, v in self._mute_spans.items()}
        mic_first, sys_first = self.mic_first, self.sys_first  # (set by other threads, once each)
        firsts = [t for t in (mic_first, sys_first) if t]
        origin = min(firsts) if firsts else self.t0
        rel = lambda t: self.clock.rel(t, origin)  # noqa: E731
        meta = {
            "started": datetime.fromtimestamp(self.t0).isoformat(timespec="seconds"),
            "duration": round(rel(end), 1),
            "origin_delay": round(origin - self.t0, 3),  # screenshot clock starts at t0, audio at origin
            "mic_offset": round(mic_first - origin, 3) if mic_first else None,
            "system_offset": round(sys_first - origin, 3) if sys_first else None,
        }
        for track in ("mic", "system"):
            spans = mute_spans[track] + ([(mute_start[track], end)] if mute_start[track] is not None else [])  # still muted now
            meta[f"{track}_muted"] = [[round(rel(a), 1), round(rel(b), 1)] for a, b in spans]
        meta["mic_device"] = self.mic.start_device  # default input / output when recording started
        meta["system_device"] = self.system.start_device
        if pauses:  # "at": recording time of the pause, "for": seconds not recorded
            meta["paused"] = [{"at": round(rel(a), 1), "for": round(b - a, 1)} for a, b in pauses]
        events = merged_events(list(self.mic.events), list(self.system.events), rel)
        if events:
            meta["device_events"] = events
        meta["complete"] = complete  # False: the app quit or crashed before the recording was stopped
        return meta

    def stop(self) -> Meeting:
        if not self.recording:
            raise RuntimeError("not recording")
        meeting = self.meeting
        try:
            end = time.time()
            self.clock.resume(end)  # stopped while paused: the pause ends here
            self._close()
            if self.sys_first and self.clock.pauses:  # the helper kept writing (silence) through the pauses: cut them out
                try:
                    cut_wav(meeting.recordings_dir / "system.wav", self.sys_first, self.clock.pauses)
                except Exception as e:
                    log.warning("Could not remove the paused parts of the system audio: %s", e)
                    self.warn("The paused parts couldn't be removed from the system audio.")
            self._save_meta(end, complete=True)
        finally:
            self.meeting = None
        return meeting
