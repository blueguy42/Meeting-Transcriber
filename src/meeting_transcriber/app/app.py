"""The app: records, transcribes and summarizes meetings, controlled from the floating bar (bar/).

Run via the double-clickable MeetingTranscriber.app (or `python -m meeting_transcriber`).
"""

import logging
import os
import re

from PyObjCTools import AppHelper

from .. import log as mtlog  # (sets the environment that quiets the libraries the modules below import)
from ..core.throttle import Throttle
from ..desktop import permissions
from ..desktop.hotkeys import Hotkeys
from ..desktop.macos import alert, bring_to_front, every, hide_dock_icon, notify, on_main, stay_responsive
from ..meetings import documents
from ..processing.jobs import Tracker
from ..recording import Recorder
from ..recording.device_watcher import DeviceWatcher
from ..recording.mic import MIC_BACK
from ..settings import config
from ..settings.api import RESTART_ONLY
from ..settings.model import Settings
from .bar_presenter import BarPresenter
from .permission_controller import PermissionController
from .processing_controller import ProcessingController
from .speaker_controller import SpeakerController
from .recording_controller import RecordingController

log = logging.getLogger(__name__)


def warning_title(message: str) -> str:
    """The heading for something the recorder says while recording."""
    if message == MIC_BACK:
        return "Microphone reconnected"
    return "System audio problem" if "system audio" in message.lower() else "Microphone problem"


class App:
    """The app. It owns what the parts share (the settings, the recorder, the job list, the document reader, the bar) and
    puts the parts together: `recording`, `processing`, `permissions` do the work and `presenter` tells the bar what to show.
    It also owns the hotkeys and quitting."""

    def __init__(self):
        config.ensure_settings()
        self.cfg = config.defaults()
        self._config_error = None  # what is wrong with config.toml, already told (None: nothing)
        self._config_read = False  # has config.toml been read without error since the app opened?
        self.reload_cfg()
        if not self.cfg.meetings_dir.exists():  # one the app makes is private; one you chose keeps the access you gave it
            self.cfg.meetings_dir.mkdir(parents=True, mode=0o700)
        self._progress_throttle = mtlog.Throttle()
        log.info("Meetings folder: %s; permissions missing: %s", self.cfg.meetings_dir, permissions.missing() or "none")
        self._opened_with = {k: getattr(self.cfg, k) for k in RESTART_ONLY}  # the settings read only now
        self.prompt = self.cfg.default_prompt  # the Summary style
        self.bar = None  # the floating control bar, created once the app is running
        self._quitting = False  # on the way out: the bar is leaving the screen
        self._settings = None  # the Settings window, created on first use
        self.rec = Recorder(self.cfg, on_warning=lambda m: notify(warning_title(m), m))
        # Workers report changes many times a second (adding 30 documents asks for about 90 redraws in 40 ms): the bar is
        # redrawn at most 10 times a second for them, always after the last change. (Your own actions redraw it at once.)
        self._bar_refresh = Throttle(self.refresh_bar, lambda delay, fn: AppHelper.callLater(delay, fn), interval=0.1)
        self.jobs = Tracker((self.cfg.my_label, self.cfg.others_label), on_change=self._bar_refresh.request)
        self.docs = documents.DocumentWorker(on_change=self._bar_refresh.request)  # reads the documents you add, in the background
        self.jobs.subscribe(lambda _job, ev: self.status(ev, problem=ev.problem))  # every processing step is logged
        self.permissions = PermissionController(recording=lambda: self.rec.recording, busy=lambda: self.jobs.busy, quit=lambda: self.quit())
        self.recording = RecordingController(
            self.rec, self.docs, settings=lambda: self.cfg, reload_settings=lambda: self.reload_cfg(), bar=lambda: self.bar,
            status=lambda text: self.status(text), refresh_bar=lambda: self.refresh_bar(),
            process=lambda meeting: self.processing.run_pipeline(meeting), fix_permissions=lambda: self.permissions.fix())
        self.processing = ProcessingController(self.jobs, self.docs, settings=lambda: self.cfg, reload_settings=lambda: self.reload_cfg(),
                                               prompt=lambda: self.prompt, open_status=lambda: self.presenter.open_status())
        self.speakers = SpeakerController(settings=lambda: self.cfg, bar=lambda: self.bar, dismiss_job=lambda job: self.jobs.dismiss(job),
                                          run_pipeline=lambda *a, **k: self.processing.run_pipeline(*a, **k))
        self.presenter = BarPresenter(
            self.rec, self.jobs, recording=self.recording, processing=self.processing, speakers=self.speakers, permissions=self.permissions,
            settings=lambda: self.cfg, bar=lambda: self.bar, refresh_bar=lambda: self.refresh_bar(),
            toggle_word_group=lambda i: self.toggle_word_group(i), choose_prompt=lambda name: self.choose_prompt(name),
            open_settings=lambda: self.open_settings(), confirm_quit=lambda: self.confirm_quit())
        self.rec.on_device_change = lambda track, device: on_main(self.presenter.device_toast, track, device)  # called from the recorder's watcher threads
        # a switch while recording is noticed by the recorder; this one covers the rest of the time
        self._devices = DeviceWatcher(lambda track, device: on_main(self.presenter.device_toast, track, device), active=lambda: not self.rec.recording)
        self._devices.start()
        try:
            self._hotkeys = Hotkeys()
        except OSError as e:
            self._hotkeys = None
            notify("Keyboard shortcuts are off", str(e)[:150])

        self.rec.mic_muted = bool(self.cfg.start_muted_mic)  # the "when the app opens" setting
        self.rec.sys_muted = bool(self.cfg.start_muted_system)
        self._apply_settings()
        on_main(self.refresh_bar)  # shows the bar as soon as the run loop starts
        every(1, self.refresh_bar)
        AppHelper.callLater(1, self.permissions.welcome)  # first-launch permission step, once the bar is up

    def reload_cfg(self) -> Settings:
        """Re-read config.toml. A typo in it must not crash the app: keep the last good settings (the defaults when it
        opens) and say so once, not on every reload."""
        try:
            self.cfg = config.load()
            self._config_error, self._config_read = None, True
        except Exception as e:
            if str(e) != self._config_error:
                log.warning("%s Using the %s settings until it is fixed.", e, "previous" if self._config_read else "default")
                notify("Settings file has an error", f"Reverted to {'your previous' if self._config_read else 'the default'} settings.")
            self._config_error = str(e)
        return self.cfg

    # ---- settings window
    def open_settings(self):
        if self._settings is None:
            from .settings_window import SettingsWindow

            self._settings = SettingsWindow(on_change=self._on_settings_changed, needs_restart=self.needs_restart, restart=self.permissions.restart)
        self._settings.show()

    def _on_settings_changed(self):
        self.reload_cfg()
        self._apply_settings()

    def _apply_settings(self):
        """Make the hotkeys follow the current settings."""
        self.prompt = self.cfg.default_prompt
        self.rec.cfg = self.cfg if not self.rec.recording else self.rec.cfg  # never change mid-recording
        if self.bar is not None:
            self.bar.set_capturable(bool(self.cfg.overlay_in_captures))
        self._start_hotkeys()

    def toggle_word_group(self, index: int) -> None:
        """Switch a group of names and terms on or off from the bar; it counts from the next transcript."""
        groups = [dict(g) for g in self.reload_cfg().word_groups]
        if not 0 <= index < len(groups):
            return
        groups[index]["on"] = not groups[index].get("on")
        try:
            config.set_values({"word_groups": groups})
        except Exception as e:
            notify("Could not save setting", str(e)[:150])
            return
        self._on_settings_changed()

    def needs_restart(self, values: dict) -> bool:
        """Does anything in the saved settings only take effect when the app opens, and differ from what it opened with?"""
        return any(bool(values.get(k)) != bool(self._opened_with.get(k)) for k in RESTART_ONLY)

    def choose_prompt(self, name):
        try:
            config.set_value("default_prompt", name)  # remembered for the next launch
        except Exception as e:
            notify("Could not save setting", str(e)[:150])
            return
        self._on_settings_changed()

    def status(self, text, problem: bool | None = None):
        """Log what the app is doing: the steps, not every percent (the bar's progress comes from processing/jobs.py).
        problem: whether it is a warning; None (a plain message from the recording side) decides it from the words."""
        text = str(text)
        if self._progress_throttle(text):
            if problem is None:
                problem = bool(re.search(r"silent|failed|not told apart|muted", text, re.I))
            log.log(logging.WARNING if problem else logging.INFO, text)

    def refresh_bar(self):
        """Create the bar on first use and keep it showing the app's current state."""
        try:
            if self.bar is None:
                from ..bar import Bar

                self.bar = Bar(self.presenter)
                self.bar.enter()
            self.bar.update(self.presenter.state())
        except Exception as e:
            log.exception("Control bar failed to start")
            if self.bar is None:  # without the bar there is no way to use the app
                bring_to_front()
                alert("The control bar could not start", f"{str(e)[:300]}\n\nSee ~/Library/Logs/MeetingTranscriber.log.")
                self.quit()

    # ---- hotkeys
    def _start_hotkeys(self):
        """(Re)register the global hotkeys. Callbacks arrive on the main thread."""
        if self._hotkeys is None:
            return
        problems = self._hotkeys.set(
            {
                self.cfg.hotkey_screenshot: self.recording.shot,
                self.cfg.hotkey_notes: self.recording.toggle_notes,
                self.cfg.hotkey_documents: self.recording.add_documents,
                self.cfg.hotkey_record: self.recording.toggle,
                self.cfg.hotkey_mute_mic: self.recording.toggle_mic,
                self.cfg.hotkey_mute_system: self.recording.toggle_system,
            }
        )
        if problems:
            notify("A keyboard shortcut isn't working", "; ".join(problems)[:200])

    def confirm_quit(self):
        """The quit button sits right on the bar, so ask before it throws away work in progress."""
        what = "A recording is in progress" if self.rec.recording else "A meeting is still being processed" if self.jobs.busy else None
        if what:
            bring_to_front()
            if not alert("Quit Meeting Transcriber?", f"{what}. " + ("Quitting stops it; the recording is kept and can be summarized later."
                         if self.rec.recording else "Quitting now stops it; you can summarize the meeting again later."), ok="Quit", cancel="Cancel"):
                return
        self.quit()

    def _stop_workers(self) -> None:
        """Stop the background work in order before the process ends: the meeting being processed pauses (transcribing
        keeps its checkpoint), the document being read is finished. Each waits a limited time; quitting never hangs on them."""
        for name, stop in (("processing", lambda: self.processing.shutdown(timeout=10.0)), ("documents", lambda: self.docs.shutdown(timeout=5.0))):
            try:
                stop()
            except Exception:
                log.exception("Stopping the %s worker failed; quitting anyway", name)

    def quit(self):
        """The bar leaves the screen first, then the app stops what it is doing and ends."""
        if self._quitting:
            return
        self._quitting = True
        if self.bar is None:
            self._end()
        else:
            self.bar.leave(self._end)

    def _end(self):
        try:
            if self.rec.recording:
                if self.bar is not None:
                    self.bar.close_notes()  # the notes panel saves what is still unsaved...
                self.rec.stop()
                AppHelper.callLater(0.4, self._terminate)  # ...a moment later, when that has arrived
                return
            self._terminate()
        except Exception:
            self._quitting = False
            if self.bar is not None:
                self.bar.show()  # still running: you must be able to try again
            raise

    def _terminate(self):
        from AppKit import NSApp

        self._stop_workers()
        if self.rec.mic_stuck:  # a normal exit would have PortAudio close the stuck stream again, and hang
            logging.shutdown()
            os._exit(0)
        NSApp.terminate_(None)


def main():
    mtlog.setup()
    hide_dock_icon()
    from .settings_window import install_edit_menu

    install_edit_menu()  # no menu bar: without a main menu Cmd+A / C / V / Z would not work in the notes panel or Settings
    stay_responsive()
    app = App()  # keep a reference: the timers and the bar call back into it
    AppHelper.runEventLoop()
    return app


if __name__ == "__main__":
    main()
