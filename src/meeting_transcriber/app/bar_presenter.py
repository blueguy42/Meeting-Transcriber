"""The app's side of the floating bar (see bar/)."""

import base64
import io
import logging
from collections.abc import Callable
from pathlib import Path

from .. import platforms
from ..desktop import permissions
from ..desktop.hotkeys import fmt_hotkey
from ..meetings import documents, notes
from ..recording.device_toast import TOAST_S, DeviceToasts
from ..settings import config
from ..settings.model import Settings
from ..core.ui_contract import BarState, JOB_ACTS, MenuItem  # (JOB_ACTS: panel buttons that carry the state they were drawn in)
from .speaker_controller import ACTS as SPEAKER_ACTS

log = logging.getLogger(__name__)


THUMB = (216, 108)  # a screenshot's thumbnail fits a 72 × 36 slot on screen; three times that for sharpness


class BarPresenter:
    """What the floating bar asks of the app: its state, tooltips, menus and the lists behind its popups, and what a click in them does.

    The Bar calls the `overlay_*` methods (see bar/host.py); everything else is the app's own work, done by its controllers."""

    def __init__(self, rec, jobs, *, recording, processing, speakers, permissions, settings: Callable[[], Settings],
                 bar: Callable[[], object], refresh_bar: Callable[[], None], toggle_word_group: Callable[[int], None],
                 choose_prompt: Callable[[str], None], open_settings: Callable[[], None], confirm_quit: Callable[[], None]):
        """rec: the Recorder; jobs: the job list; recording / processing / speakers / permissions: the controllers a click goes to.
        settings: the settings now; bar: the floating bar (None before it is made); refresh_bar: redraw it; the rest: what the
        More menu and the quit button do."""
        self.rec = rec
        self.jobs = jobs
        self.recording, self.processing, self.speakers, self.permissions = recording, processing, speakers, permissions
        self._settings, self._bar, self._refresh = settings, bar, refresh_bar
        self._toggle_word_group, self._choose_prompt, self._open_settings, self._confirm_quit = toggle_word_group, choose_prompt, open_settings, confirm_quit
        self.toasts = DeviceToasts()
        self._thumbs: dict = {}  # (screenshot file, its change time) -> (thumbnail as a data URL, saved size)

    def device_toast(self, track: str, device: str) -> None:
        """The microphone or the sound output moved to another device: say so beside the bar."""
        bar = self._bar()
        if bar is not None:
            bar.show_toast(self.toasts.message(track, device), TOAST_S)

    def state(self) -> BarState:
        jobs = self.jobs.snapshot()
        # The ring follows the most relevant meeting: one running, else one waiting, else a paused one, else the latest tab (done,
        # failed or cancelled): whatever tabs are in the panel, the ring says so and opens it.
        show = next((j for j in jobs if j["state"] == "active"), None) or next((j for j in jobs if j["state"] == "queued"), None) or next((j for j in jobs if j["state"] == "paused"), None) or (jobs[-1] if jobs else None)
        return {
            "recording": self.rec.recording,
            "elapsed": int(self.rec.elapsed()),  # recording time: a pause is not counted
            "paused": bool(self.rec.paused),
            "notesLines": notes.line_count(self.recording.notes_text) if self.rec.recording else 0,
            "docsCount": documents.count(self.rec.meeting) if self.rec.recording else 0,
            "docsReady": sum(1 for d in documents.load(self.rec.meeting) if d.get("status") == "ready") if self.rec.recording else 0,
            "shotsCount": len(self.rec.meeting.shot_files()) if self.rec.recording else 0,
            "micMuted": bool(self.rec.mic_muted),
            "sysMuted": bool(self.rec.sys_muted),
            "busy": len(jobs),  # the badge counts the tabs in the processing panel (so a paused or finished one can still be reopened)
            "perm": bool(self.permissions.missing),
            "restart": self.permissions.restart_pending(),
            "job": {"stage": show["stage"], "progress": show["progress"]} if show else None,
        }

    def overlay_in_captures(self) -> bool:
        return bool(self._settings().overlay_in_captures)

    def overlay_action(self, op):
        recording = self.recording
        {"toggle": recording.toggle, "shot": recording.shot, "notes": recording.toggle_notes, "docs_add": recording.add_documents,
         "mute_mic": recording.toggle_mic, "mute_system": recording.toggle_system, "pause": recording.toggle_pause,
         "cancel_rec": recording.cancel_recording, "perm": self.permissions.fix, "quit": self._confirm_quit}[op]()
        self._refresh()

    def overlay_tip(self, tip_id):
        cfg, rec = self._settings(), self.rec
        busy = bool(self.jobs.snapshot()) and not rec.recording
        return {
            "rec": {"text": "Stop and summarize" if rec.recording else "Show processing status" if busy else "Start recording",
                    "hotkey": None if busy else fmt_hotkey(cfg.hotkey_record)},
            "shot": {"text": "Take screenshot" if rec.recording else "Take screenshot (while recording)",
                     "hotkey": fmt_hotkey(cfg.hotkey_screenshot) if rec.recording else None},
            "notes": {"text": "Take notes (while recording)" if not rec.recording
                      else f"Notes · {n} line{'s' if n != 1 else ''}" if (n := notes.line_count(self.recording.notes_text)) else "Take notes",
                      "hotkey": fmt_hotkey(cfg.hotkey_notes) if rec.recording else None},
            "docadd": {"text": "Add documents" if rec.recording else "Add documents (while recording)",
                       "hotkey": fmt_hotkey(cfg.hotkey_documents) if rec.recording else None},
            "doclist": {"text": self._doclist_tip(), "hotkey": None},
            "mic": {"text": "Unmute microphone" if rec.mic_muted else "Mute microphone", "hotkey": fmt_hotkey(cfg.hotkey_mute_mic)},
            "sys": {"text": "Unmute system audio" if rec.sys_muted else "Mute system audio", "hotkey": fmt_hotkey(cfg.hotkey_mute_system)},
            "perm": {"text": "Restart to apply the permission", "hotkey": None} if self.permissions.restart_pending()
                    else {"text": "Permissions needed", "items": [permissions.LABELS[m] for m in self.permissions.missing], "hotkey": None},
            "more": {"text": "More", "hotkey": None},
            "hide": {"text": "Hide bar", "hotkey": None},
            "quit": {"text": "Quit", "hotkey": None},
            "tab": {"text": "Show bar", "hotkey": None},
        }.get(tip_id)

    def _doclist_tip(self) -> str:
        name = "Documents & screenshots"
        if not self.rec.recording:
            return f"{name} (while recording)"
        docs = documents.load(self.rec.meeting)
        ready = sum(1 for d in docs if d.get("status") == "ready")
        total = len(docs) + len(self.rec.meeting.shot_files())
        if ready < len(docs):
            return f"{name} · {ready} of {len(docs)} document{'s' if len(docs) != 1 else ''} ready"
        return f"{name} · {total}" if total else name

    def overlay_docs(self) -> dict:
        """The two tabs of the list popup: the documents added to this recording (and how far reading each one is) and the
        screenshots taken so far, plus what the buttons under them need."""
        out = []
        for d in sorted(documents.load(self.rec.meeting) if self.rec.recording else [], key=lambda d: d["added_at"]):
            s = d.get("status")
            status = ({"k": "wait", "text": "Waiting"} if s == "queued" else
                      {"k": "run", "text": f"Reading… {round(d.get('progress', 0) * 100)}%" if d.get("progress", 0) > 0 else "Reading…"} if s == "reading" else
                      {"k": "ok", "text": "Ready"} if s == "ready" else
                      {"k": "warn", "text": "No text found"} if s == "nolext" else {"k": "err", "text": "Couldn't read"})
            what = d.get("note") if s in ("failed", "nolext") and d.get("note") else d.get("detail") or documents.label(d)
            out.append({"id": d["id"], "name": d["stored"], "kind": d["kind"], "meta": f"{what} · added {notes.stamp(d['added_at'])[1:-1]}",
                        "status": status, "pct": d.get("progress", 0)})
        cfg = self._settings()
        return {"docs": out, "shots": self._shots(), "paused": bool(self.rec.paused),
                "addKey": fmt_hotkey(cfg.hotkey_documents), "shotKey": fmt_hotkey(cfg.hotkey_screenshot)}

    def _shots(self) -> list:
        """This recording's screenshots, oldest first, each named by the time its marker will have in the transcript."""
        if not self.rec.recording:
            return []
        out, seen = [], {}
        for path in self.rec.meeting.shot_files():
            try:
                key = (str(path), path.stat().st_mtime_ns)
                seconds = int(path.stem.split("_")[1])
            except (OSError, ValueError, IndexError):
                continue
            seen[key] = self._thumbs.get(key) or self._thumbnail(path)
            src, size = seen[key]
            out.append({"id": path.name, "name": f"Screenshot at {notes.stamp(max(seconds - self.rec.origin_delay, 0))[1:-1]}", "meta": size, "src": src})
        self._thumbs = seen  # (deleted pictures and earlier meetings drop out)
        return out

    @staticmethod
    def _thumbnail(path) -> tuple:
        """-> (a small copy of the picture as a data URL (the popup's page can not open files), its size as "590 × 320")."""
        from PIL import Image

        try:
            with Image.open(path) as im:
                size = f"{im.width} × {im.height}"
                scale = min(THUMB[0] / im.width, THUMB[1] / im.height)  # its own shape, as large as the slot allows
                small = im.convert("RGB").resize((max(round(im.width * scale), 1), max(round(im.height * scale), 1)), reducing_gap=2.0)
            buf = io.BytesIO()
            small.save(buf, "JPEG", quality=70)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), size
        except Exception:
            log.exception("Could not make a thumbnail of a screenshot")
            return "", ""

    def overlay_docs_action(self, act: str, item_id: str | None = None) -> None:
        if act == "add":
            self.recording.add_documents(from_list=True)
        elif act == "shot":
            self.recording.shot(from_list=True)
        elif self.rec.recording and act == "delete":
            documents.delete(self.rec.meeting, item_id)
        elif self.rec.recording and act == "delete_shot":
            self.rec.delete_shot(item_id)
        self._refresh()

    def overlay_docs_file(self, tab: str, item_id: str):
        """The file behind a row of the list (for the preview), or None."""
        if not self.rec.recording:
            return None
        meeting = self.rec.meeting
        if tab == "shots":
            return next((p for p in meeting.shot_files() if p.name == item_id), None)
        d = documents.get(meeting, item_id)
        if d is None:
            return None
        copy = meeting.documents_dir / d["stored"]
        path = copy if copy.exists() else Path(d.get("source", ""))  # still waiting to be copied: the original
        return path if path.is_file() else None

    def overlay_notes_info(self) -> dict:
        return {"timeKey": self._settings().hotkey_notes_time, "timeLabel": fmt_hotkey(self._settings().hotkey_notes_time)}

    def overlay_notes_save(self, text: str) -> str | None:
        """The notes panel sends everything typed so far; it goes to notes.txt in the meeting's folder."""
        self.recording.notes_text = text[:notes.MAX_CHARS]
        meeting = self.recording.notes_meeting
        if meeting is None or not meeting.folder.exists():
            return None
        try:
            notes.save_notes(meeting, self.recording.notes_text)
        except OSError as e:
            return f"Couldn't save: {str(e)[:60]}"
        return None

    def overlay_menu(self) -> list[MenuItem]:
        styles = [{"id": f"style:{n}", "label": n, "checked": n == self._settings().default_prompt} for n in config.list_prompts()]
        label = "Restart to apply the permission" if self.permissions.restart_pending() else "⚠ Permissions needed…"
        warn = [{"id": "perm", "label": label}, {"divider": True}] if self.permissions.missing else []
        return warn + [
            {"id": "style", "label": "Summary style", "sub": styles},
            *([{"id": "words", "label": "Names and terms", "sub": [{"id": f"words:{i}", "label": g.get("name", ""), "checked": bool(g.get("on"))}
                                                                  for i, g in enumerate(self._settings().word_groups)]}] if self._settings().word_groups else []),
            {"divider": True},
            {"id": "process", "label": "Process a meeting", "sub": [  # the steps in their order
                {"id": "transcribe", "label": "Transcribe…"},
                {"id": "speakers", "label": "Name speakers…"},
                {"id": "summarize", "label": "Summarize…"},
            ]},
            {"id": "folder", "label": "Open meetings folder"},
            {"id": "settings", "label": "Settings…", "hint": "⌘,"},
        ]

    def overlay_menu_click(self, item_id):
        if item_id.startswith("words:"):
            self._toggle_word_group(int(item_id[len("words:"):]))
        elif item_id.startswith("style:"):
            self._choose_prompt(item_id[len("style:"):])
        elif item_id == "perm":
            self.permissions.fix()
        elif item_id == "summarize":
            self.processing.summarize_chosen()
        elif item_id == "transcribe":
            self.processing.transcribe_chosen()
        elif item_id == "speakers":
            self.processing.name_chosen()
        elif item_id == "settings":
            self._open_settings()
        elif item_id == "folder":
            platforms.current().desktop.open(self._settings().meetings_dir)

    def overlay_status(self):
        jobs = [{**j, **self.speakers.info(j)} if j["state"] == "done" else j for j in self.jobs.snapshot()]  # (a finished meeting also lists its speakers)
        return {"jobs": jobs, "canRecord": not self.rec.recording}

    def overlay_status_action(self, act, job_id, arg=None):
        job = next((j for j in self.jobs.snapshot() if j["id"] == job_id), None)
        if act in JOB_ACTS and arg and job and job["state"] != arg:  # the panel showed an older state: show it as it is now
            log.info("Job %s: %s pressed while the panel showed %s, but it is %s now", job_id, act, arg, job["state"])
            self.open_status()
            return
        if act == "summary" and job and job["out"]:
            platforms.current().desktop.open(job["out"])  # (the tab stays: only Dismiss, or ten minutes after finishing, removes it)
        elif act == "folder" and job:
            platforms.current().desktop.open(job.get("folder") or self._settings().meetings_dir)
        elif act == "pause" and job and job["state"] == "active":
            self.processing.pause_job(job_id)
        elif act == "resume" and job:
            self.processing.resume_job(job_id)
        elif act == "cancel" and job:
            if not self.processing.cancel_job(job_id, job):
                self.open_status()
        elif act == "again" and job and job["state"] in ("cancelled", "failed"):  # (a finished transcript is kept)
            self.processing.process_again(job)
        elif act == "dismiss" and job:
            self.speakers.stop()
            self.jobs.dismiss(job_id)
        elif act == "stopsound":
            self.speakers.stop()
        elif act in SPEAKER_ACTS and job and job["state"] == "done":
            self.speakers.act(act, job, arg)
        elif act == "record" and not self.rec.recording:
            self.recording.toggle()
        elif act == "close":
            pass  # × only hides the panel; every tab is still there when it is opened again

    def open_status(self):
        bar = self._bar()
        if bar is not None and not bar.hidden:
            bar.open_status()
