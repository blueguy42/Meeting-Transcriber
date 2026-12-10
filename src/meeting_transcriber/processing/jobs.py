"""Tracks the meetings that are being processed, for the floating bar's progress ring and status panel.

The worker thread feeds it the pipeline's progress messages (see progress.py); the UI reads snapshot().
Thread-safe: feed() runs on the worker thread, snapshot() on the main thread.
"""

import enum
import itertools
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from ..core import progress
from ..core.ui_contract import Job
from . import estimate

log = logging.getLogger(__name__)


class JobState(str, enum.Enum):
    """A job's state. The values are what the status panel reads (web/popup/status.js)."""
    QUEUED = "queued"        # waiting its turn (also after Resume)
    ACTIVE = "active"        # being processed (saving the files included: see control.JobControl for that part)
    PAUSED = "paused"
    CANCELLED = "cancelled"
    DONE = "done"
    FAILED = "failed"


# What may follow what. Every change of state goes through Tracker._to, under the lock; anything else is refused and logged.
NEXT = {
    JobState.QUEUED: {JobState.ACTIVE, JobState.CANCELLED, JobState.FAILED},
    JobState.ACTIVE: {JobState.PAUSED, JobState.CANCELLED, JobState.DONE, JobState.FAILED},
    JobState.PAUSED: {JobState.QUEUED, JobState.CANCELLED},
    JobState.CANCELLED: set(),
    JobState.DONE: set(),
    JobState.FAILED: set(),
}

CREEP_LIMIT = 0.95  # how far into its share a part that reports no progress moves while we wait for it
FOLDER = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})(?:-\d+)?(?: - (.+))?$")
KEEP_DONE_SECONDS = 600  # a finished meeting stays in the panel this long unless you dismiss it


def display_name(folder: str) -> str:
    """'2026-10-20_1402' -> 'Meeting, Oct 20 · 14:02'; once titled, just the title."""
    m = FOLDER.match(folder)
    if not m:
        return folder
    if m.group(6):
        return m.group(6)
    y, mo, d, h, mi = (int(m.group(i)) for i in range(1, 6))
    try:
        return f"Meeting, {datetime(y, mo, d, h, mi):%b} {d} · {h:02d}:{mi:02d}"
    except ValueError:
        return folder


def when_text(folder: str) -> str:
    """'2026-10-29_1620 - Weekly sync' -> 'Thu, Oct 29, 2026 · 16:20' (when the meeting was recorded); '' if the folder has no date."""
    m = FOLDER.match(folder)
    if not m:
        return ""
    y, mo, d, h, mi = (int(m.group(i)) for i in range(1, 6))
    try:
        t = datetime(y, mo, d, h, mi)
    except ValueError:
        return ""
    return f"{t:%a}, {t:%b} {d}, {y} · {h:02d}:{mi:02d}"


def _step(key: str, label: str, state: str = "todo") -> dict:
    return {"key": key, "label": label, "state": state, "sub": "", "children": []}


def reading(ev: progress.Event, labels) -> dict | None:
    """What a progress event means for a job's steps, from its type and data (never its wording), for a job whose speaker
    labels are `labels` (mic, other people). None: it changes no step (a note, or a track this job does not have).
    -> {"kind": "transcribing", "label", "fraction": 0..1 | None}, {"kind": "speech", "bursts": {label: n}}, {"kind": "whisper", "mb"},
    {"kind": "readdocs", "done", "total"}, {"kind": "diarizing", "fraction", "note"}, {"kind": "diarized", "failed"},
    {"kind": "naming"}, {"kind": "summarizing"} or {"kind": "docx"}."""
    labels = list(labels)
    if isinstance(ev, progress.SpeechFound):
        return {"kind": "speech", "bursts": {label: n for label, n in ev.counts if label in labels}}
    if isinstance(ev, progress.Transcribing):
        return {"kind": "transcribing", "label": ev.label, "fraction": ev.fraction} if ev.label in labels else None
    if isinstance(ev, progress.DownloadingWhisper):
        return {"kind": "whisper", "mb": ev.mb}
    if isinstance(ev, progress.ReadingDocuments):
        return {"kind": "readdocs", "done": ev.done, "total": ev.total}
    if isinstance(ev, progress.SpeakersFailed):
        return {"kind": "diarized", "failed": True}
    if isinstance(ev, progress.Diarizing):
        return {"kind": "diarizing", "fraction": ev.percent / 100, "note": ""}
    if isinstance(ev, progress.MatchingVoices):
        return {"kind": "diarizing", "fraction": 0.99, "note": "Matching voices"}
    if isinstance(ev, progress.DownloadingSpeakerModel):
        return {"kind": "diarizing", "fraction": 0.0, "note": f"Downloading model {ev.n} of 2"}
    if isinstance(ev, progress.SpeakersFound):  # (only the other people are told apart)
        return {"kind": "diarized", "failed": False} if len(labels) > 1 and ev.label == labels[1] else None
    if isinstance(ev, progress.Naming):
        return {"kind": "naming"}
    if isinstance(ev, progress.Summarizing):
        return {"kind": "summarizing"}
    if isinstance(ev, progress.Saving):
        return {"kind": "docx"}
    return None


class Tracker:
    def __init__(self, labels: tuple[str, str], on_change=lambda: None, clock=time.monotonic):
        self.labels = tuple(labels)  # (microphone label, system audio label) for a job added without its own, e.g. ("Me", "Others")
        self.clock = clock
        self.on_change = on_change
        self._listeners: list = []  # subscribe(): told of every progress report, (job id, event)
        self._jobs: list[dict] = []
        self._lock = threading.Lock()
        self._ids = itertools.count(1)

    # ---- worker side
    def subscribe(self, listener) -> None:
        """listener(job_id, event) is called with every progress report fed to a job (on the worker's thread)."""
        self._listeners.append(listener)

    def add(self, folder: Path, summarize: bool, transcribe: bool = True, recorded: bool = True, notes: int = 0, diarize: bool = False,
            documents: int = 0, reading: bool = False, mode: str = "full", naming: bool = False, audio: float | None = None,
            labels: tuple[str, str] | None = None) -> int:
        """`labels`: the speaker labels of the settings the job runs with, which its progress reports use (changing them in
        Settings meanwhile does not change how this job's reports are read)."""
        steps = []
        if recorded:
            steps.append(_step("recorded", "Recorded", "done"))
        if reading:  # documents are still being read when the recording stops: the summary waits for them
            steps.append(_step("readdocs", "Reading documents"))
        if transcribe:
            steps.append(_step("transcribe", "Transcribing"))
        if naming:  # Claude names the speakers from the transcript, once it is written
            steps.append(_step("naming", "Naming speakers"))
        if summarize:
            steps.append(_step("summarize", "Summarizing"))
            lines = []  # what the summary will use besides the transcript: say so under the step
            if notes:
                lines.append(f"with your notes ({notes} line{'s' if notes != 1 else ''})")
            if documents:
                lines.append(f"{'and ' if notes else 'with '}{documents} document{'s' if documents != 1 else ''}")
            if lines:
                steps[-1]["detail"] = "\n".join(lines)
        if mode != "name":
            steps.append(_step("save", "Saving files"))
        job = {"id": next(self._ids), "folder": str(folder), "name": display_name(folder.name), "when": when_text(folder.name), "state": "queued",
               "steps": steps, "diarize": bool(diarize and transcribe), "out": None, "error": "", "seen": False, "finished": 0.0,
               "mode": mode, "paused_at": None, "note": "", "stopping": "",  # mode: "full" | "transcribe" | "summarize" | "name"
               # for the percentage: the meeting's length (s), the speech bursts once counted, the part running now and how far it is
               # (None: it does not say, so time tells), when it began, and the furthest the percentage has been
               "labels": tuple(labels or self.labels), "audio": audio, "bursts": None, "documents": documents, "part": None, "part_at": None, "since": 0.0, "shown": 0.0}
        with self._lock:
            self._jobs.append(job)
        self.on_change()
        return job["id"]

    def begin(self, job_id: int) -> bool:
        with self._lock:
            job = self._get(job_id)
            if not self._to(job, JobState.ACTIVE):
                return False
            if job["paused_at"]:  # resuming: carry on at the step that was paused
                self._advance(job, job["paused_at"])
                job["paused_at"] = None
            else:
                self._advance(job, job["steps"][1]["key"] if job["steps"][0]["key"] == "recorded" else job["steps"][0]["key"])
            step = next((s["key"] for s in job["steps"] if s["state"] == "now"), None)
            if step is not None:  # (a resumed step starts its part again; the percentage waits until the work has caught up)
                self._enter(job, "load" if step == "transcribe" else step, 0.0 if step == "readdocs" else None, again=True)
        self.on_change()
        return True

    def feed(self, job_id: int, report) -> None:
        """A progress report (a progress.Event; a plain text is a Note) of this job: its steps follow it, and listeners hear it."""
        report = progress.event(report)
        for listener in list(self._listeners):
            try:
                listener(job_id, report)
            except Exception:
                log.exception("A progress listener failed on %r", report)
        with self._lock:
            labels = self._get(job_id)["labels"]
        ev = reading(report, labels)
        if ev is None:
            return
        with self._lock:
            job = self._get(job_id)
            if ev["kind"] == "speech":
                job["bursts"] = {track: ev["bursts"].get(label, 0) for track, label in zip(estimate.TRACKS, labels)}
            elif ev["kind"] == "transcribing":
                step = self._advance(job, "transcribe")
                if step is None:
                    return
                track = estimate.TRACKS[labels.index(ev["label"])]
                self._enter(job, track, ev["fraction"] or 0.0)
                if track == "system" and (ev["fraction"] or 0) >= 1:  # what follows says nothing until it is well under way
                    self._enter(job, "segment" if job["diarize"] else "write")
                kids = step["children"]
                seen_it = False
                for c in kids:  # the tracks run one after the other: the ones before this label are finished
                    if c["key"] == ev["label"]:
                        seen_it = True
                        c["state"] = "now" if c.get("fraction", 0.0) < 1 else "done"
                        if ev["fraction"] is not None:
                            c["fraction"] = ev["fraction"]
                            c["sub"] = f"{round(ev['fraction'] * 100)}%"
                            if ev["fraction"] >= 1:
                                c.update(state="done", sub="")
                        elif c["state"] == "now":
                            c["sub"] = ""
                    elif not seen_it:
                        c.update(state="done", sub="")
            elif ev["kind"] == "whisper":  # first run (or a broken cache): the speech model is fetched before any track starts
                step = self._advance(job, "transcribe")
                if step is None:
                    return
                kids = step["children"]
                model = next((c for c in kids if c["key"] == "model"), None)
                if model is None:
                    model = {"key": "model", "label": "Downloading model", "state": "now", "sub": "", "fraction": 0.0}
                    kids.insert(0, model)
                    for c in kids[1:]:  # the tracks wait for the model
                        c.update(state="todo", sub="Waiting")
                model.update(state="now", sub=f"{ev['mb']} MB")
                self._enter(job, "load", 0.0)  # (a download is not part of the percentage: how long it takes depends on the network)
            elif ev["kind"] in ("diarizing", "diarized"):
                step = self._advance(job, "transcribe")
                child = next((c for c in (step["children"] if step else []) if c["key"] == "diarize"), None)
                if child is None:
                    return
                for c in step["children"]:  # speakers are told apart once both tracks are transcribed
                    if c["key"] != "diarize":
                        c.update(state="done", sub="")
                if ev["kind"] == "diarized":
                    child.update(state="done", fraction=1.0, sub="Skipped" if ev["failed"] else "")
                    self._enter(job, "write")
                else:
                    if ev["note"] == "Matching voices":
                        self._enter(job, "match")
                    elif ev["note"]:  # downloading a speaker model: wait
                        self._enter(job, "segment", 0.0)
                    else:
                        self._enter(job, "voices", ev["fraction"])
                    child.update(state="now", fraction=ev["fraction"], sub=ev["note"] or f"{round(ev['fraction'] * 100)}%")
            elif ev["kind"] == "readdocs":
                step = self._advance(job, "readdocs")
                if step is not None:
                    step["sub"] = f"{ev['done']} of {ev['total']}"
                    self._enter(job, "readdocs", ev["done"] / max(ev["total"], 1))
            elif ev["kind"] == "naming":
                if any(st["key"] == "naming" for st in job["steps"]):  # (a summary run that has to name the speakers first has no such step)
                    self._advance(job, "naming")
                    self._enter(job, "naming")
            elif ev["kind"] == "summarizing":
                if self._advance(job, "summarize") is not None:
                    self._enter(job, "summarize")
            elif ev["kind"] == "docx":
                if self._advance(job, "save") is not None:
                    self._enter(job, "save")
        self.on_change()

    # ---- pause / cancel (see control.py): the worker thread stops at its next progress report
    def stopping(self, job_id: int, reason: str) -> None:
        """Pause or cancel was asked for; the step has not stopped yet."""
        with self._lock:
            job = self._get(job_id)
            if job["state"] != JobState.ACTIVE:
                log.warning("Job %s: asked to %s while %s; ignored", job_id, reason, job["state"])
                return
            job["stopping"] = reason
        self.on_change()

    def pause(self, job_id: int) -> bool:
        with self._lock:
            job = self._get(job_id)
            self._progress(job)  # the percentage stays where it is now
            if not self._to(job, JobState.PAUSED):
                return False
            now = next((s for s in job["steps"] if s["state"] == "now"), None)
            job.update(stopping="", paused_at=now["key"] if now else None, note="")
            if now is not None:
                now["state"] = "paused"
                for c in now["children"]:
                    if c["state"] == "now":
                        c.update(state="paused", sub="Paused" + (f" · {c['sub']}" if c.get("sub") else ""))
                        if now["key"] == "transcribe":
                            job["note"] = ("Resuming starts this step again. The transcript is kept." if c["key"] == "diarize"
                                           else "Resuming continues from the last speech burst.")
                if not job["note"]:
                    job["note"] = {"summarize": "Resuming starts this step again. The transcript is kept.",
                                   "naming": "Resuming starts this step again. The transcript is kept.",
                                   "readdocs": "Resuming carries on with the documents."}.get(now["key"], "")
        self.on_change()
        return True

    def resume(self, job_id: int) -> bool:
        """Back in the queue; begin() carries on at the step that was paused."""
        with self._lock:
            job = self._get(job_id)
            if not self._to(job, JobState.QUEUED):
                return False
            job.update(note="", stopping="")
            for s in job["steps"]:
                if s["state"] == "paused":
                    s["state"] = "now"
                for c in s["children"]:
                    if c["state"] == "paused":
                        c.update(state="now", sub="")
        self.on_change()
        return True

    def cancel(self, job_id: int, expected: str | None = None) -> bool:
        """expected: the state the request was made in (what the panel showed); if the job has moved on, nothing changes."""
        with self._lock:
            job = self._get(job_id)
            if not self._to(job, JobState.CANCELLED, expected=expected):
                return False
            job.update(stopping="", note="")
            for s in job["steps"]:
                if s["state"] in ("now", "paused"):
                    s["state"] = "cancelled"
                    for c in s["children"]:
                        if c["state"] in ("now", "paused"):
                            c.update(state="cancelled", sub="")
        self.on_change()
        return True

    def dismiss(self, job_id: int) -> None:
        """Remove a meeting's tab: a cancelled, failed or finished one (running and paused ones are not dismissed)."""
        with self._lock:
            job = next((j for j in self._jobs if j["id"] == job_id), None)
            if job is not None and job["state"] in ("cancelled", "done", "failed"):
                job["seen"] = True
        self.on_change()

    def job(self, job_id: int) -> dict | None:
        with self._lock:
            j = next((j for j in self._jobs if j["id"] == job_id), None)
            return None if j is None else {k: v for k, v in j.items() if k != "steps"}

    def finish(self, job_id: int, folder: Path, out: Path) -> bool:
        with self._lock:
            job = self._get(job_id)
            if not self._to(job, JobState.DONE):
                return False
            for s in job["steps"]:
                s.update(state="done", sub="")
                for c in s["children"]:
                    c.update(state="done", sub="")
            job.update(stopping="", folder=str(folder), out=str(out), name=display_name(folder.name), finished=time.time())
        self.on_change()
        return True

    def fail(self, job_id: int, message: str) -> bool:
        with self._lock:
            job = self._get(job_id)
            if not self._to(job, JobState.FAILED):
                return False
            job.update(stopping="", error=message[:200], finished=time.time())
        self.on_change()
        return True

    # ---- UI side
    def acknowledge(self, job_id: int | None = None) -> None:
        """You have seen this result (or dismissed it): it leaves the bar. None = all finished jobs."""
        with self._lock:
            for j in self._jobs:
                if j["state"] in ("done", "failed") and job_id in (None, j["id"]):
                    j["seen"] = True
        self.on_change()

    @property
    def busy(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs if j["state"] in ("queued", "active"))

    def snapshot(self) -> list[Job]:
        """Jobs worth showing: running or waiting ones, then unseen results; oldest first."""
        now = time.time()
        with self._lock:
            self._jobs = [j for j in self._jobs if not (j["seen"] or (j["state"] == "done" and j["finished"] and now - j["finished"] > KEEP_DONE_SECONDS))]  # (only finished meetings expire: failed, paused and cancelled ones wait for you)
            out = []
            for j in self._jobs:
                c = {k: v for k, v in j.items() if k != "steps"}
                c["steps"] = [{**s, "children": [dict(k) for k in s["children"]]} for s in j["steps"]]
                c["progress"] = self._progress(j)
                c["stage"] = self._stage(j)
                out.append(c)
            return out

    # ---- internals
    @staticmethod
    def _to(job: dict, state: JobState, expected: str | None = None) -> bool:
        """Change the job's state if the table allows it and, given `expected`, the job is still in that state (call with the
        lock held). A refused change is logged, not raised: it is a stale request (a button the panel showed a moment before
        the job moved on), not a broken job."""
        now = JobState(job["state"])
        if expected is not None and now is not JobState(expected):
            log.info("Job %s: a request made while %s came after it became %s; ignored", job["id"], JobState(expected).value, now.value)
            return False
        if state not in NEXT[now]:
            log.warning("Job %s: %s -> %s is not allowed; left %s", job["id"], now.value, state.value, now.value)
            return False
        job["state"] = state.value
        return True

    def _get(self, job_id: int) -> dict:
        return next(j for j in self._jobs if j["id"] == job_id)

    @staticmethod
    def _track_name(job: dict, label: str) -> str:
        return "Your mic" if label == job["labels"][0] else "System audio"

    def _advance(self, job: dict, key: str) -> dict | None:
        """Make `key` the current step: everything before it is done. -> that step (None if the job has none)."""
        hit = None
        for s in job["steps"]:
            if s["key"] == key:
                s["state"] = "now"
                if key == "transcribe" and not s["children"]:  # show both tracks from the start; the second waits its turn
                    s["children"] = [
                        {"key": label, "label": self._track_name(job, label), "state": "now" if i == 0 else "todo",
                         "sub": "" if i == 0 else "Waiting", "fraction": 0.0}
                        for i, label in enumerate(job["labels"])
                    ]
                    if job.get("diarize"):  # telling the other people apart is the last part of transcribing
                        s["children"].append({"key": "diarize", "label": "Speakers", "state": "todo", "sub": "Waiting", "fraction": 0.0})
                hit = s
                break
            s.update(state="done", sub="")
            for c in s["children"]:
                c.update(state="done", sub="")
        return hit

    def _parts(self, job: dict) -> list[str]:
        """The parts this run goes through, in order (see estimate): only they share the percentage."""
        out = []
        for s in job["steps"]:
            if s["key"] == "transcribe":
                out += ["load", *estimate.TRACKS, *(("segment", "voices", "match") if job["diarize"] else ()), "write"]
            elif s["key"] != "recorded":
                out.append(s["key"])
        return out

    def _enter(self, job: dict, part: str, fraction: float | None = None, again: bool = False) -> None:
        """`part` is running, `fraction` of it done (None: it does not say). Parts only move forward, except `again` (resuming)."""
        parts = self._parts(job)
        if part not in parts:
            return
        if not again and job["part"] in parts and parts.index(part) < parts.index(job["part"]):
            return  # (a late repeat of "100%" from a track that is done)
        if again or part != job["part"] or (job["part_at"] is not None and fraction is None):
            job["since"] = self.clock()
        job["part"], job["part_at"] = part, fraction

    def _progress(self, job: dict) -> float:
        """Each part's share is its share of the expected time. It never goes back, and stays under 100% until the job is done."""
        if job["state"] == "done":
            return 1.0
        parts = self._parts(job)
        if job["state"] == "active" and job["part"] in parts:
            seconds = estimate.expected(job["audio"], job["bursts"], job["documents"])
            total = sum(seconds[p] for p in parts) or 1.0
            fraction = job["part_at"]
            if fraction is None:
                fraction = min((self.clock() - job["since"]) / max(seconds[job["part"]], 0.1), CREEP_LIMIT)
            done = sum(seconds[p] for p in parts[: parts.index(job["part"])]) + seconds[job["part"]] * min(fraction, 1.0)
            job["shown"] = max(job["shown"], min(done / total, 0.99))
        return round(job["shown"], 3)

    def _stage(self, job: dict) -> str:
        if job["state"] in ("done", "failed", "queued", "paused", "cancelled"):
            return job["state"]
        now = next((s["key"] for s in job["steps"] if s["state"] == "now"), "transcribe")
        return {"readdocs": "reading", "transcribe": "transcribing", "naming": "naming", "summarize": "summarizing", "save": "saving"}.get(now, "transcribing")
