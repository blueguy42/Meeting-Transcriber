"""Processing meetings in the background, one at a time."""

import logging
import queue
import threading
import time
from collections.abc import Callable

from .. import platforms
from ..desktop.macos import alert, bring_to_front, notify, on_main
from ..meetings import documents
from ..meetings.audio import has_audio
from ..meetings.meeting import Meeting
from ..core import control, progress
from ..processing.pipeline import (after_transcript, name_existing, naming_possible, process, speakers_still_to_name, summarize_existing,
                                   transcribe_existing)
from ..settings.model import Settings
from ..summary.summarize import notes_lines
from ..transcription import clear_checkpoint

log = logging.getLogger(__name__)


def meeting_seconds(meeting) -> float | None:
    """The length of the recording, or None if the meeting does not say."""
    try:
        return float(meeting.read_meta()["duration"]) or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def done_title(meeting, out, name_only: bool, missed: set) -> str:
    """What the notification says is ready, and what is missing from it."""
    if name_only:
        return "Speakers ready to review"
    ready = "Transcript ready" if out.name == meeting.transcript_file.name else "Summary ready"
    if progress.WordExportFailed in missed:
        return f"{ready}, no Word file"
    if progress.NamingSkipped in missed:
        return f"{ready}, speakers not named"
    return ready


class ProcessingController:
    """Processing meetings: queueing a recording (or an existing meeting), running one at a time, and pausing, resuming, cancelling and repeating them."""

    def __init__(self, jobs, docs, *, settings: Callable[[], Settings], reload_settings: Callable[[], Settings], prompt: Callable[[], str],
                 open_status: Callable[[], None]):
        """jobs: the job list (processing/jobs.Tracker); docs: the document reader (meetings/documents.DocumentWorker).
        settings: the settings now; reload_settings: read config.toml again and return them (a job keeps the ones it was queued
        with); prompt: the Summary style chosen now; open_status: show the processing panel (on the main thread)."""
        self.jobs = jobs
        self.docs = docs
        self._settings, self._reload, self._prompt, self._open_status = settings, reload_settings, prompt, open_status
        self.controls: dict[int, control.JobControl] = {}  # pause / cancel switches of the meetings being processed (by job id)
        self.jobargs: dict[int, tuple] = {}  # what each job was started with, so Resume can run it again
        # One worker thread runs the meetings one at a time (GPU), in the order they were queued (a resumed one goes to the back);
        # recording never waits for it. Started with the first meeting.
        self._queue: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None
        self._worker_lock = threading.Lock()
        self._running: int | None = None  # the job the worker is on

    def _choose_meeting(self, message: str, button: str) -> Meeting | None:
        """Ask for a meeting folder (a folder picker starting in the meetings folder)."""
        from AppKit import NSOpenPanel
        from Foundation import NSURL

        bring_to_front()
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseDirectories_(True)
        panel.setCanChooseFiles_(False)
        panel.setMessage_(message)
        panel.setPrompt_(button)
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(self._settings().meetings_dir)))
        if panel.runModal() != 1:
            return None
        return Meeting(str(panel.URL().path()))

    def summarize_chosen(self):
        """Pick a meeting folder to summarize or re-summarize (in the current Summary style)."""
        meeting = self._choose_meeting("Choose a meeting folder to summarize", "Summarize")
        if meeting is None:
            return
        if not (meeting.has_recording or meeting.has_transcript):
            notify("Not a meeting folder", "That folder has no recording or transcript.", meeting.folder)
            return
        self.run_pipeline(meeting, summarize_only=True)

    def transcribe_chosen(self):
        """Pick a meeting folder and transcribe its recording (again), then summarize it, if that is on."""
        meeting = self._choose_meeting("Choose a meeting folder to transcribe", "Transcribe")
        if meeting is None:
            return
        if not meeting.has_recording or not has_audio(meeting):
            notify("No recording to transcribe", f"{meeting.display_name} has no audio files.", meeting.folder)
            return
        self.run_pipeline(meeting, transcribe_only=True)

    def name_chosen(self):
        """Pick a meeting folder and name its speakers: Claude reads the transcript (once); after that the speakers' row opens at once."""
        meeting = self._choose_meeting("Choose a meeting folder whose speakers you want to name", "Choose")
        if meeting is None:
            return
        cfg = self._reload()
        if not meeting.has_transcript:
            notify("No transcript yet", f"Transcribe {meeting.display_name} first.", meeting.folder)
            return
        from ..meetings import speakers

        if not speakers.raw_labels(meeting, cfg):
            notify("No speakers to name", "The transcript doesn't tell people apart.", meeting.folder)
            return
        self.run_pipeline(meeting, name_only=True)

    def run_pipeline(self, meeting, summarize_only=False, transcribe_only=False, name_only=False, from_transcript=False):
        """Queue a meeting. from_transcript: its transcript is written, carry on with what is left (naming the speakers, the summary)."""
        prompt = self._prompt()
        cfg0 = self._reload()  # the settings this job runs with, from queuing to the end (also after a pause)
        quick = summarize_only or transcribe_only or name_only or from_transcript  # an existing meeting
        reading = not quick and self.docs.pending(meeting) > 0  # a recording that has just stopped
        n_docs = len([x for x in documents.load(meeting) if x.get("status") in ("ready", "queued", "reading")]) if cfg0.use_documents else 0
        job = self.jobs.add(
            meeting.folder,
            summarize=not name_only and bool(cfg0.auto_summarize or summarize_only),  # (transcribing a meeting follows the auto-summarize setting)
            transcribe=not name_only and not from_transcript and not (summarize_only and meeting.has_transcript),
            recorded=not quick,  # an existing meeting: no "Recorded" step
            diarize=bool(cfg0.diarize),  # "Telling speakers apart" is a part of Transcribing
            audio=meeting_seconds(meeting),  # (longer meetings give transcribing a larger share of the percentage)
            notes=notes_lines(meeting, cfg0),
            documents=n_docs,
            reading=reading,  # the summary also reads the notes you took (shown under "Summarizing")
            mode="name" if name_only else "summarize" if summarize_only else "transcribe" if transcribe_only else "full",
            # Claude names the speakers once a transcript is written (a summary of a meeting with no transcript writes one first)
            naming=bool(name_only or ((not summarize_only or not meeting.has_transcript) and naming_possible(cfg0))),
            labels=(cfg0.my_label, cfg0.others_label),
        )
        on_main(self._open_status)
        log.info("Job queued: %s (summarize=%s, transcribe_only=%s, summarize_only=%s)", meeting.name, bool(cfg0.auto_summarize or summarize_only), transcribe_only, summarize_only)

        self._start_job(job, meeting, cfg0, summarize_only, transcribe_only, prompt, reading, name_only, from_transcript)

    def _start_job(self, job, meeting, cfg, summarize_only, transcribe_only, prompt, reading, name_only=False, from_transcript=False):
        """Queue one meeting's processing (or, after a pause, its processing again) for the worker, with the settings `cfg` it
        was queued with."""
        ctrl = control.JobControl()
        self.controls[job] = ctrl
        self.jobargs[job] = (meeting, cfg, summarize_only, transcribe_only, prompt, name_only)

        missed = set()  # what was skipped on the way, for the notification at the end

        def say(report):
            ev = progress.event(report)
            if isinstance(ev, (progress.NamingSkipped, progress.WordExportFailed)):
                missed.add(type(ev))
            if ev.uncancellable and not ctrl.start_saving():  # saving the files: from here it is too late to pause or cancel...
                ctrl.check()  # ...unless that was asked for first: then it stops here, before writing anything
            self.jobs.feed(job, ev)  # (the job's steps follow it; the app's status listener logs it)
            if ev.may_interrupt:
                ctrl.check()  # a pause or cancel stops the step here (see control.py)

        def work():  # (on the worker thread: see _work_loop)
            control.bind(ctrl)
            try:
                if ctrl.reason:  # cancelled while waiting its turn (the row already says so)
                    return
                if not self.jobs.begin(job):  # (no longer waiting: e.g. cancelled from the panel meanwhile)
                    return
                t0 = time.time()
                log.info("Job started: %s", meeting.name)
                if reading:  # the summary needs the documents: wait for the ones still being read
                    self.docs.wait(meeting, lambda done, total: say(progress.reading_documents(done, total)))
                if name_only:
                    new_meeting, out = name_existing(meeting, cfg, progress=say)
                elif from_transcript:
                    new_meeting, out = after_transcript(meeting, cfg, prompt, progress=say, summarize=True if summarize_only else None)
                elif transcribe_only:
                    new_meeting, out = transcribe_existing(meeting, cfg, prompt, progress=say)
                elif summarize_only:
                    new_meeting, out = summarize_existing(meeting, cfg, prompt, progress=say)
                else:
                    new_meeting, out = process(meeting, cfg, prompt, progress=say)
                self.jobs.finish(job, new_meeting.folder, out)
                on_main(self._open_status)
                log.info("Job done in %ds: %s", time.time() - t0, out)
                notify(done_title(new_meeting, out, name_only, missed), new_meeting.display_name, new_meeting.folder)
                platforms.current().desktop.reveal(out)  # show the result in Finder
            except control.Stopped as stop:
                if stop.reason == "cancel":
                    self.jobs.cancel(job)
                    clear_checkpoint(meeting)
                else:
                    self.jobs.pause(job)
                log.info("Job %s: %s", "cancelled" if stop.reason == "cancel" else "paused", meeting.name)
                on_main(self._open_status)
            except Exception as e:
                log.exception("Processing failed for %s", meeting.name)
                self.jobs.fail(job, str(e))
                on_main(self._open_status)
                log.error("Job failed: %s: %s", meeting.name, e)
                notify(f"Couldn't finish “{meeting.display_name}”", str(e)[:200], meeting.folder)
            finally:
                control.bind(None)

        self._queue.put((job, work))
        self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._worker is None or not self._worker.is_alive():
                # (daemon only as a fallback: shutdown() stops it in order; a hung step must not keep the app from quitting)
                self._worker = threading.Thread(target=self._work_loop, name="processing", daemon=True)
                self._worker.start()

    def _work_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:  # shutdown()
                return
            job, work = item
            self._running = job
            try:
                work()
            except Exception:  # (work() reports its own failures; this keeps the worker alive for the next meeting)
                log.exception("The processing worker failed on job %s", job)
            finally:
                self._running = None

    def shutdown(self, timeout: float = 10.0) -> bool:
        """The app is quitting: the meeting being processed is paused (transcribing keeps its checkpoint, so Process again
        carries on), the waiting ones do not start, and the worker ends. True if it ended within `timeout`."""
        job = self._running
        ctrl = self.controls.get(job) if job is not None else None
        if ctrl is not None:
            ctrl.stop("pause")  # (refused while saving the files: those are finished first)
        while True:  # the meetings still waiting will not run
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                waiting = self.controls.get(item[0])
                if waiting is not None:
                    waiting.stop("cancel")
        self._queue.put(None)
        worker = self._worker
        if worker is None or not worker.is_alive():
            return True
        worker.join(timeout)
        if worker.is_alive():
            log.warning("The processing worker did not stop within %.0f s; quitting anyway", timeout)
            return False
        return True

    def resume_job(self, job_id: int) -> None:
        """Run a paused meeting again from the step it was paused at (transcribing carries on from its checkpoint)."""
        args = self.jobargs.get(job_id)
        info = self.jobs.job(job_id)
        if args is None or info is None or info["state"] != "paused":
            return
        meeting, cfg, summarize_only, transcribe_only, prompt, name_only = args
        at = info["paused_at"]
        if at == "summarize" and not name_only:  # the transcript is done: only the summary is asked for again
            summarize_only, transcribe_only = True, False
        if not self.jobs.resume(job_id):  # (no longer paused)
            return
        log.info("Job resumed at %s: %s", at, meeting.name)
        self._start_job(job_id, meeting, cfg, summarize_only, transcribe_only, prompt, reading=(at == "readdocs"), name_only=name_only,
                        from_transcript=(at == "naming" and not name_only))  # name them, then summarize only if this job was going to

    def pause_job(self, job_id: int) -> None:
        """Stop the step that is running (within a second or two); Resume carries on from there."""
        ctrl = self.controls.get(job_id)
        if ctrl is not None and ctrl.stop("pause"):
            self.jobs.stopping(job_id, "pause")

    def cancel_job(self, job_id: int, job: dict) -> bool:
        """Stop a meeting's processing for good (the recording stays). Asks first when work would be thrown away.
        `job["state"]` is the state the request was made in: if the job has moved on since (also while the question was up),
        nothing is done and False is returned, so the caller can show the panel as it is now."""
        state = job["state"]
        if state in ("active", "paused"):
            bring_to_front()
            if alert("Stop processing this meeting?", "The recording is kept and you can process it again later (More → Process a meeting → Transcribe… or "
                     "Summarize…). Progress on the current step is lost.", ok="Keep going", cancel="Stop processing", destructive_second=True) != "second":
                return True
        ctrl = self.controls.get(job_id)
        if state == "paused" or state == "queued":
            if not self.jobs.cancel(job_id, expected=state):  # (a waiting one that started meanwhile is not cancelled unasked)
                return False
            if ctrl is not None:
                ctrl.stop("cancel")  # (a waiting meeting's turn is skipped)
            args = self.jobargs.get(job_id)
            if args is not None:
                clear_checkpoint(args[0])
            return True
        now = self.jobs.job(job_id)
        if state != "active" or now is None or now["state"] != "active":
            return False
        if ctrl is not None and ctrl.stop("cancel"):
            self.jobs.stopping(job_id, "cancel")
        return True

    def process_again(self, job: dict) -> None:
        meeting, mode = Meeting(job["folder"]), job["mode"]
        self.jobs.dismiss(job["id"])
        if mode == "name":
            self.run_pipeline(meeting, name_only=True)
        elif mode == "transcribe":
            self.run_pipeline(meeting, transcribe_only=True)
        elif mode != "summarize" and meeting.has_transcript and speakers_still_to_name(meeting, self._reload()):
            self.run_pipeline(meeting, from_transcript=True)  # stopped while naming the speakers: that is still to do
        elif mode == "summarize" or meeting.has_transcript:  # a finished transcript is kept
            self.run_pipeline(meeting, summarize_only=True)
        else:
            self.run_pipeline(meeting)
