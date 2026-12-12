"""Recording: start, stop, pause, cancel, mute, screenshots, notes, documents."""

import logging
import time
from collections.abc import Callable
from pathlib import Path

from ..desktop import permissions
from ..desktop.macos import alert, bring_to_front, notify, on_main
from ..meetings import documents
from ..meetings.meeting import Meeting
from ..recording import screenshot
from ..recording.flash import flash_screen
from ..settings import config
from ..settings.model import Settings

log = logging.getLogger(__name__)


class RecordingController:
    """Everything you can do while recording: start, stop, pause, cancel, mute, screenshots, notes and documents."""

    def __init__(self, rec, docs, *, settings: Callable[[], Settings], reload_settings: Callable[[], Settings], bar: Callable[[], object],
                 status: Callable[[str], None], refresh_bar: Callable[[], None], process: Callable[[Meeting], None],
                 fix_permissions: Callable[[], None]):
        """rec: the Recorder; docs: the document reader. settings / reload_settings: the settings now / after reading config.toml
        again; bar: the floating bar (None before it is made); status: log what is happening; refresh_bar: redraw the bar;
        process: queue a recording that has just stopped; fix_permissions: ask for a missing permission."""
        self.rec = rec
        self.docs = docs
        self._settings, self._reload, self._bar, self._status = settings, reload_settings, bar, status
        self._refresh, self._process, self._fix_permissions = refresh_bar, process, fix_permissions
        self.started = 0.0
        self.selector = None  # the area chooser of a screenshot, while it is on screen
        self.notes_text = ""  # what is in the notes panel for the current (or last) recording
        self.notes_meeting: Meeting | None = None  # ...and the meeting it is saved in (kept after stopping, for the last keystrokes)

    def toggle(self):
        starting = not self.rec.recording
        try:
            if not self.rec.recording:
                if permissions.mic_status() in ("denied", "undetermined"):
                    notify("Recording not started", "Allow the microphone for Meeting Transcriber.")
                    self._fix_permissions()
                    return
                if not permissions.screen_granted():
                    notify("Other participants won't be recorded",
                           "Allow Screen & System Audio Recording in System Settings, then reopen the app.")
                self.rec.cfg = self._reload()  # pick up edits to config.toml
                self.rec.start()
                log.info("Recording started: %s", self.rec.meeting)
                self.notes_text, self.notes_meeting = "", self.rec.meeting  # a fresh notes panel for this meeting
                if self._bar() is not None:
                    self._bar().reset_notes()
                self.started = time.time()
                self._status("Recording…")
            else:
                log.info("Recording stopped after %ds: %s", time.time() - self.started, self.rec.meeting)
                if self.selector is not None:
                    self.selector.cancel()  # the recording is over: no more screenshots
                if self._bar() is not None:
                    self._bar().close_notes()  # saves the last keystrokes (notes.txt is read when the summary is written)
                    self._bar().close_docs()
                self._process(self.rec.stop())
        except Exception as e:
            notify(f"Couldn't {'start' if starting else 'stop'} recording", str(e))
            log.exception("Record toggle failed")
        self._refresh()

    def toggle_pause(self):
        """Pause the recording (nothing is recorded, and the time does not count) or resume it."""
        if not self.rec.recording:
            return
        if self.rec.paused:
            if self.rec.resume():
                log.info("Recording resumed")
                self._status("Recording…")
        else:
            if self.selector is not None:
                self.selector.cancel()
            if self.rec.pause():
                log.info("Recording paused")
                self._status("Paused")
            else:
                notify("Couldn't pause", "Still recording: the system audio helper isn't responding.")
        self._refresh()

    def cancel_recording(self):
        """Ask, then throw the recording away: the meeting folder is deleted and nothing is summarized."""
        if not self.rec.recording:
            return
        bring_to_front()
        if not alert("Cancel this recording?", "The recording so far, with its notes, screenshots and documents, will be deleted from your Mac. "
                     "This cannot be undone.", ok="Keep recording", cancel="Delete recording", destructive_second=True) == "second":
            return
        if not self.rec.recording:  # it ended while the question was open
            return
        meeting = self.rec.meeting
        log.info("Recording cancelled and deleted: %s", meeting)
        if self.selector is not None:
            self.selector.cancel()
        if self._bar() is not None:
            self._bar().close_popups()  # (the notes panel is closed without saving into the folder that is about to go)
            self._bar().reset_notes()
        documents.cancel_all(meeting)  # readers still at work stop instead of recreating files
        self.rec.cancel()
        self.notes_text, self.notes_meeting = "", None
        self._status("Recording cancelled")
        self._refresh()

    def _toggle_mute(self, track, label):
        if self.rec.paused:  # greyed while paused
            return
        muted = not (self.rec.mic_muted if track == "mic" else self.rec.sys_muted)
        if not self.rec.set_muted(track, muted):
            state = "It's still being recorded" if muted else "It's still muted"
            notify(f"Couldn't {'mute' if muted else 'unmute'} {label}", f"{state}: the system audio helper isn't responding.")
            return
        if self.rec.recording:
            self._status(f"{label.capitalize()} muted - not being recorded" if muted else "Recording…")
        on_main(self._refresh)

    def toggle_mic(self):
        self._toggle_mute("mic", "microphone")

    def toggle_system(self):
        self._toggle_mute("system", "system audio")

    def _show_list(self, tab: str, reveal: str | None) -> None:
        """Bring the documents and screenshots list back, scrolled to what is new."""
        if self._bar() is not None and self.rec.recording:
            self._bar().docs.open(tab, reveal)

    def shot(self, from_list: bool = False):
        """Freeze the screen under the mouse, let you choose an area, and save only that area (see screenshot.py).
        Asked for from the list, the list comes back afterwards, with the new picture marked (or nothing, if cancelled)."""
        if not self.rec.recording or self.rec.paused or self.selector is not None:  # no screenshots while paused
            return
        try:
            self.rec.require_screen_access()
            screen = screenshot.screen_under_mouse()
            frozen = screenshot.freeze(screen)
            if frozen is None:
                raise RuntimeError("could not capture the screen")
        except Exception as e:
            notify("Screenshot failed", str(e))
            return
        secs = self.rec.elapsed()  # the moment the screen froze, in recording time: what the transcript marker says
        if self._bar() is not None:
            self._bar().close_popups()

        def done(box):
            self.selector = None
            if box is None or not self.rec.recording:  # cancelled, or the recording ended meanwhile
                if from_list:
                    self._show_list("shots", None)
                return
            path = None
            try:
                import Quartz

                from ..recording.screen import cg_to_pil

                x, y, w, h = box
                crop = Quartz.CGImageCreateWithImageInRect(frozen, ((x, y), (w, h)))
                path = self.rec.save_shot(cg_to_pil(crop), secs)
                on_main(flash_screen)
                self._status(f"Screenshots: {self.rec.shot_count}")
            except Exception as e:
                notify("Screenshot failed", str(e))
            self._refresh()
            if from_list:
                self._show_list("shots", path.name if path else None)

        self.selector = screenshot.AreaSelector(screen, frozen, done)
        self.selector.show()

    def toggle_notes(self):
        if not self.rec.recording or self._bar() is None:
            return
        self._bar().toggle_notes()
        self._refresh()

    def add_documents(self, from_list: bool = False):
        """Pick files to give the summary more context. They are copied into the meeting folder and read in the background.
        Asked for from the list, the list comes back afterwards, scrolled to the new files."""
        if not self.rec.recording or self.rec.meeting is None:
            return
        meeting = self.rec.meeting
        paths, ocr_on = self._choose_documents(bool(self._settings().documents_ocr))
        if not paths:
            if from_list:
                self._show_list("docs", None)
            return
        if ocr_on != bool(self._settings().documents_ocr):
            try:
                config.set_value("documents_ocr", ocr_on)  # the box starts the way you left it
                self._reload()
            except Exception:
                log.exception("Could not save the OCR setting")
        new, skipped = documents.add(meeting, [Path(p) for p in paths], int(self.rec.elapsed()), ocr_on)
        if skipped:
            notify(f"{len(skipped)} document{'s' if len(skipped) > 1 else ''} not added", "; ".join(skipped)[:220], meeting.folder)
        if new:
            self.docs.submit(meeting, new)
        self._refresh()
        if from_list and self.rec.meeting is meeting:
            self._show_list("docs", new[-1]["id"] if new else None)

    def _choose_documents(self, ocr_default: bool) -> tuple[list[str], bool]:
        """The file chooser (several files at once) with a "Read text in images (OCR)" box under the list."""
        from AppKit import NSButton, NSColor, NSFont, NSOpenPanel, NSTextField, NSView
        from Foundation import NSMakeRect

        if self._bar() is not None:
            self._bar().close_popups()  # the bar's popups float above the chooser and would block parts of it
        bring_to_front()
        panel = NSOpenPanel.openPanel()
        panel.setLevel_(100)  # above the bar and its popups (they float at level 25 and 26)
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(True)
        panel.setPrompt_("Add")
        panel.setAllowedFileTypes_(sorted(e.lstrip(".") for e in documents.SUPPORTED))
        box = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 640, 64))
        check = NSButton.checkboxWithTitle_target_action_("Read text in images (OCR)", None, None)
        check.setState_(1 if ocr_default else 0)
        check.setFrame_(NSMakeRect(20, 40, 600, 20))
        hint = NSTextField.wrappingLabelWithString_("Uses Apple's text recognition on your Mac. Good for scans and for pictures inside documents; slower for big PDFs.")
        hint.setFont_(NSFont.systemFontOfSize_(11))
        hint.setTextColor_(NSColor.secondaryLabelColor())
        hint.setFrame_(NSMakeRect(38, 6, 580, 32))
        box.addSubview_(check)
        box.addSubview_(hint)
        panel.setAccessoryView_(box)
        try:
            panel.setAccessoryViewDisclosed_(True)
        except Exception:
            log.debug("Could not show the document panel's options open", exc_info=True)
        if panel.runModal() != 1:
            return [], ocr_default
        return [str(u.path()) for u in panel.URLs()], check.state() == 1
