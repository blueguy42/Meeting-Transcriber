"""The speakers of a finished meeting, in the processing panel: what the rows show, hearing their samples, giving a name."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

from PyObjCTools import AppHelper

from ..desktop.macos import alert, ask_name, bring_to_front
from ..bar.surfaces import js_literal
from ..desktop.player import SamplePlayer
from ..meetings import speakers, waveform
from ..meetings.meeting import Meeting
from ..processing.pipeline import naming_possible
from ..settings.model import Settings

log = logging.getLogger(__name__)

EXTRA = 3.0  # seconds one press of "earlier" or "later" adds around a sample
EXTRA_MAX = 3  # presses each way
BARS = 135  # bars drawn for the sound of a sample
LIST_TEXT = 90  # characters of a line shown in the list of samples
ACTS = ("open", "play", "prev", "next", "pick", "map", "seek", "order", "more", "through", "list", "rename", "resummarize", "namespeakers")  # buttons of the Speakers rows


@dataclass
class View:
    """What one speaker's open block shows (kept while the panel stays open)."""

    cur: float | None = None  # the sample you are on, by where it starts (None: the first)
    order: str = "clear"  # "clear" (clearest first) | "time"
    before: int = 0  # presses of "earlier"
    after: int = 0
    through: bool = False  # play the next sample when one ends
    list_open: bool = False


class SpeakerController:
    def __init__(self, *, settings: Callable[[], Settings], bar: Callable[[], object], dismiss_job: Callable[[int], None],
                 run_pipeline: Callable[..., None]):
        """settings: the settings now; bar: the floating bar (None before it is made); dismiss_job: remove a job's tab;
        run_pipeline: queue a meeting (ProcessingController.run_pipeline)."""
        self._settings, self._bar, self._dismiss, self._run = settings, bar, dismiss_job, run_pipeline
        self.player = SamplePlayer()
        self.playing: tuple[str, str] | None = None  # (meeting folder, label) of the sample that is playing (or paused)
        self.paused = False
        self.views: dict[tuple[str, str], View] = {}
        self.open: dict[str, str] = {}  # meeting folder -> the speaker whose samples are open (one at a time)
        self.env: dict[str, object] = {}  # meeting folder -> how loud its recording is (see meetings/waveform.py), None if it cannot be read
        self._loading: set[str] = set()
        self._peaks: dict[tuple, list[float]] = {}
        self._cache: dict[str, tuple[tuple, dict]] = {}  # meeting folder -> (what the files looked like, the rows)

    # ---- what the panel shows
    def info(self, job: dict) -> dict:
        """The extra fields of a finished meeting's tab: its speakers (empty when there is nothing to name)."""
        meeting = Meeting(job["folder"])
        cfg = self._settings()
        try:
            changed = [f.stat().st_mtime_ns if f.exists() else 0 for f in (meeting.speakers_file, meeting.meta_file)]
            stamp = (meeting.transcript_file.stat().st_mtime_ns, *changed, tuple(cfg.vocabulary), cfg.others_label, cfg.my_label)
        except OSError:
            return {}
        hit = self._cache.get(job["folder"])
        if hit is None or hit[0] != stamp:
            rows = speakers.rows(meeting, cfg)
            total = max([t for t, _s, _x in speakers.lines(meeting)] or [0.0]) + 5.0
            hit = self._cache[job["folder"]] = (stamp, {"rows": rows, "total": total, "stale": speakers.summary_stale(meeting), "checked": speakers.checked(meeting)})
        can_play = speakers.audio_file(meeting) is not None
        rows = []
        for r in hit[1]["rows"]:
            key = (job["folder"], r["label"])
            row = {k: v for k, v in r.items() if k != "samples"}
            row.update(count=len(r["samples"]), playing=self.playing == key, paused=self.playing == key and self.paused)
            if self.open.get(job["folder"]) == r["label"] and r["samples"]:
                row["open"] = self._open_block(meeting, key, r["samples"], hit[1]["total"], can_play)
            rows.append(row)
        return {"speakers": rows, "speakersStale": hit[1]["stale"], "speakersChecked": hit[1]["checked"],
                "canPlay": can_play, "canName": naming_possible(cfg)}

    def _view(self, key) -> View:
        return self.views.setdefault(key, View())

    @staticmethod
    def _ordered(view: View, found: list[dict]) -> list[dict]:
        return sorted(found, key=lambda s: s["start"]) if view.order == "time" else found

    @staticmethod
    def _pos(view: View, ordered: list[dict]) -> int:
        return next((i for i, s in enumerate(ordered) if s["start"] == view.cur), 0)

    @staticmethod
    def _stretch(view: View, sample: dict) -> tuple[float, float]:
        """The part of the recording a sample plays, with what "earlier" and "later" added (recording seconds)."""
        return max(0.0, sample["start"] - EXTRA * view.before), sample["end"] + EXTRA * view.after

    def _open_block(self, meeting: Meeting, key, found: list[dict], total: float, can_play: bool) -> dict:
        view = self._view(key)
        ordered = self._ordered(view, found)
        pos = self._pos(view, ordered)
        lo, hi = self._stretch(view, ordered[pos])
        folder = key[0]
        peaks = None
        if can_play:
            if folder in self.env and self.env[folder] is not None:
                start = speakers.track_time(meeting, lo)
                peaks = self._peaks.setdefault((folder, round(lo, 2), round(hi, 2)), waveform.peaks(self.env[folder], start, start + (hi - lo), BARS))
            elif folder not in self.env:
                self._load_sound(meeting)
        cur = ordered[pos]
        return {
            "order": view.order, "pos": pos, "count": len(ordered), "total": total, "before": view.before, "after": view.after,
            "lead": round(cur["start"] - lo, 2), "tail": round(hi - cur["end"], 2), "through": view.through, "listOpen": view.list_open, "secs": round(hi - lo, 2),
            "now": {"text": cur["text"], "at": cur["at"], "clear": cur["clear"], "len": round(cur["end"] - cur["start"], 1)},
            "samples": [{"start": s["start"], "at": s["at"], "clear": s["clear"],
                         "text": s["text"] if len(s["text"]) <= LIST_TEXT else s["text"][:LIST_TEXT - 1].rstrip() + "…"} for s in ordered],
            "peaks": peaks, "at": round(self.player.elapsed, 2) if self.playing == key and (self.paused or self.player.playing) else None,  # where it has got to, so a redraw does not set it back to the start
        }

    def _load_sound(self, meeting: Meeting) -> None:
        """Read the recording's loudness in the background, once; the panel redraws with the waveform when it is there."""
        folder = str(meeting.folder)
        if folder in self._loading:
            return
        self._loading.add(folder)

        def work():
            env = waveform.envelope(meeting)
            AppHelper.callAfter(self._sound_ready, folder, env)

        threading.Thread(target=work, daemon=True).start()

    def _sound_ready(self, folder: str, env) -> None:
        self._loading.discard(folder)
        self.env[folder] = env
        self.refresh()

    # ---- what the buttons do
    def act(self, act: str, job: dict, arg: str | None) -> None:
        meeting, folder = Meeting(job["folder"]), job["folder"]
        label, _, value = (arg or "").partition("\t")
        if act == "resummarize":
            self._dismiss(job["id"])
            self._run(meeting, summarize_only=True)
            return
        if act == "namespeakers":
            self._dismiss(job["id"])
            self._run(meeting, name_only=True)
            return
        if not label:
            return
        if act == "rename":
            self.rename(meeting, label)
            return
        key = (folder, label)
        found = speakers.samples(meeting, self._settings(), label)
        if not found:
            return
        view = self._view(key)
        ordered = self._ordered(view, found)
        pos = self._pos(view, ordered)
        if act == "open":
            self._toggle_open(folder, label)
        elif act == "play":
            self.open[folder] = label  # hearing a person opens them (and closes whoever was open)
            self._toggle_play(meeting, key, view, ordered[pos])
        elif act in ("prev", "next"):
            self._go(meeting, key, view, ordered, min(max(pos + (1 if act == "next" else -1), 0), len(ordered) - 1))
        elif act in ("pick", "map"):
            self._go(meeting, key, view, ordered, int(value))
        elif act == "seek":
            self._seek(meeting, key, view, ordered[pos], float(value))
        elif act == "order":
            view.cur = ordered[pos]["start"]  # you stay on the sample you are on
            view.order = value if value in ("clear", "time") else ("time" if view.order == "clear" else "clear")
        elif act == "more":
            self._more(meeting, key, view, ordered[pos], value)
        elif act == "through":
            view.through = not view.through
        elif act == "list":
            view.list_open = not view.list_open
        self.refresh()

    def stop(self) -> None:
        """Stop the sound, whatever the reason (the panel closed, another meeting's tab on show, the tab gone)."""
        if self.playing is not None or self.player.playing:
            self.player.stop()

    def refresh(self) -> None:
        bar = self._bar()
        if bar is not None and bar.status.wanted:
            bar.status.render_tabs()

    def _toggle_open(self, folder: str, label: str) -> None:
        if self.open.get(folder) == label:
            del self.open[folder]
        else:
            self.open[folder] = label
        if self.playing is not None and self.playing[0] == folder and self.playing[1] != self.open.get(folder):
            self.player.stop()  # closing a person, or opening another, stops the sound

    def _toggle_play(self, meeting: Meeting, key, view: View, sample: dict) -> None:
        if self.playing == key and self.player.playing:
            self.player.resume() if self.paused else self.player.pause()
            self.paused = self.player.paused
            return
        self._play(meeting, key, view, sample)

    def _play(self, meeting: Meeting, key, view: View, sample: dict) -> bool:
        path = speakers.audio_file(meeting)
        if path is None:
            return False
        view.cur = sample["start"]
        lo, hi = self._stretch(view, sample)

        def ended():
            finished = self.player.finished
            if self.playing == key:
                self.playing, self.paused = None, False
            if finished and view.through:
                self._play_next(meeting, key, view)
            self.refresh()

        if self.player.play(path, speakers.track_time(meeting, lo), hi - lo, ended, lambda e, secs=hi - lo: self._tick(e, secs, key[1])):
            self.playing, self.paused = key, False
            return True
        return False

    def _play_next(self, meeting: Meeting, key, view: View) -> None:
        ordered = self._ordered(view, speakers.samples(meeting, self._settings(), key[1]))
        pos = self._pos(view, ordered)
        if pos + 1 < len(ordered):
            self._play(meeting, key, view, ordered[pos + 1])

    def _follow(self, meeting: Meeting, key, view: View, sample: dict) -> None:
        """The sample on show changed: if this person's sound is playing, the new one plays at once; if it was paused it is let go (the new one waits
        for Play), and if nothing was playing nothing starts."""
        if self.playing != key or not self.player.playing:
            return
        if self.paused:
            self.player.stop()
        else:
            self._play(meeting, key, view, sample)

    def _go(self, meeting: Meeting, key, view: View, ordered: list[dict], pos: int) -> None:
        """Move to another sample."""
        if not 0 <= pos < len(ordered):
            return
        view.cur, view.before, view.after = ordered[pos]["start"], 0, 0
        self._follow(meeting, key, view, ordered[pos])

    def _more(self, meeting: Meeting, key, view: View, sample: dict, which: str) -> None:
        if which == "before":
            view.before = min(view.before + 1, EXTRA_MAX)
        elif which == "after":
            view.after = min(view.after + 1, EXTRA_MAX)
        else:
            view.before = view.after = 0
        self._follow(meeting, key, view, sample)

    def _seek(self, meeting: Meeting, key, view: View, sample: dict, fraction: float) -> None:
        lo, hi = self._stretch(view, sample)
        if not (self.playing == key and self.player.playing) and not self._play(meeting, key, view, sample):
            return
        self.player.seek(min(max(fraction, 0.0), 1.0) * (hi - lo))

    def _tick(self, elapsed: float, secs: float, label: str) -> None:
        bar = self._bar()
        if bar is not None and bar.status.wanted:
            bar.status.surface.eval(f"window.__prog && window.__prog({elapsed:.2f},{secs:.2f},{js_literal(label)})")

    def rename(self, meeting: Meeting, label: str) -> None:
        """Ask for a name; an empty one takes the name away again."""
        cfg = self._settings()
        names = speakers.saved(meeting)
        current = (names.get(label) or {}).get("name", "")
        bring_to_front()
        while True:
            answer = ask_name(f"Who is {label}?" if not current else f"Rename {current}",
                              "Type a name, or pick one from the list. Leave it empty to go back to the generic label.",
                              speakers.roster(meeting, cfg), current)
            if answer is None:
                return
            try:
                speakers.rename(meeting, cfg, label, answer)
                break
            except ValueError as e:
                alert("Choose another name", str(e))
                current = answer
        self._cache.pop(str(meeting.folder), None)
        self.refresh()
