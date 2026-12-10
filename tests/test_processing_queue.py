"""The processing queue: meetings are processed one at a time, in the order they were queued, on one worker thread, and
pause, resume, cancel, failures and quitting reach the job list. The pipeline itself is replaced by a stand-in that the test steps through, so
nothing is transcribed and no window opens."""

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from meeting_transcriber import platforms
from meeting_transcriber.app import processing_controller as pc
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.core import progress
from meeting_transcriber.processing.jobs import Tracker
from meeting_transcriber.settings.model import Settings

TIMEOUT = 10


class Queue(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cfg = Settings(meetings_dir=self.root, auto_summarize=False, diarize=False, name_speakers=False, use_documents=False)
        self.app = SimpleNamespace(jobs=Tracker(("Me", "Others")), docs=SimpleNamespace(pending=lambda m: 0, wait=lambda m, cb: None))
        self.ctl = pc.ProcessingController(self.app.jobs, self.app.docs, settings=lambda: cfg, reload_settings=lambda: cfg,
                                           prompt=lambda: None, open_status=lambda: None)  # (only what it uses: no App)
        self.running, self.overlap, self.lock = set(), [], threading.Lock()
        self.gates: dict[str, threading.Event] = {}
        self.started: dict[str, threading.Event] = {}
        self.behaviour: dict[str, str] = {}
        self.order: list[str] = []  # which meeting started when
        self.addCleanup(self.ctl.shutdown, 2)
        for p in (mock.patch.object(pc, "process", self.fake_process), mock.patch.object(pc, "on_main", lambda f, *a: f(*a)),
                  mock.patch.object(pc, "notify", lambda *a: None), mock.patch.object(platforms.current().desktop, "reveal", lambda *a: None)):  # (no Finder)
            p.start()
            self.addCleanup(p.stop)

    def meeting(self, name: str) -> Meeting:
        m = Meeting(self.root / name)
        m.create()
        self.gates[name], self.started[name] = threading.Event(), threading.Event()
        return m

    def fake_process(self, meeting, cfg, prompt, progress=print):
        with self.lock:
            if self.running:
                self.overlap.append((set(self.running), meeting.name))
            self.running.add(meeting.name)
        try:
            self.order.append(meeting.name)
            self.started[meeting.name].set()
            progress(f"Transcribing {cfg.my_label}…")
            while not self.gates[meeting.name].wait(0.02):
                progress(f"Transcribing {cfg.my_label}… 50%")  # each report is where a pause or cancel can stop the step
            if self.behaviour.get(meeting.name) == "fail":
                raise RuntimeError("the model ran out of memory")
            progress(pc.progress.DOCX)
            out = meeting.folder / "summary.docx"
            out.write_text("done", encoding="utf-8")
            return meeting, out
        finally:
            with self.lock:
                self.running.discard(meeting.name)

    def state(self, job: int) -> str:
        return self.app.jobs.job(job)["state"]

    def wait_state(self, job: int, *states: str) -> None:
        done = threading.Event()
        for _ in range(int(TIMEOUT / 0.02)):
            if self.state(job) in states:
                return
            done.wait(0.02)
        self.fail(f"job {job} stayed {self.state(job)!r}, expected {states}")

    def test_meetings_are_processed_one_at_a_time(self):
        a, b = self.meeting("a"), self.meeting("b")
        self.ctl.run_pipeline(a)
        self.assertTrue(self.started["a"].wait(TIMEOUT))
        self.ctl.run_pipeline(b)
        self.assertFalse(self.started["b"].wait(0.3))  # b waits for a
        self.gates["a"].set()
        self.assertTrue(self.started["b"].wait(TIMEOUT))
        self.gates["b"].set()
        self.wait_state(1, "done")
        self.wait_state(2, "done")
        self.assertEqual(self.overlap, [])

    def test_a_waiting_meeting_that_is_cancelled_never_runs(self):
        a, b = self.meeting("a"), self.meeting("b")
        self.ctl.run_pipeline(a)
        self.assertTrue(self.started["a"].wait(TIMEOUT))
        self.ctl.run_pipeline(b)
        self.ctl.cancel_job(2, self.app.jobs.job(2))  # waiting: no question is asked
        self.assertEqual(self.state(2), "cancelled")
        self.gates["a"].set()
        self.wait_state(1, "done")
        self.assertFalse(self.started["b"].wait(0.3))

    def test_pause_then_resume_runs_the_meeting_again(self):
        a = self.meeting("a")
        self.ctl.run_pipeline(a)
        self.assertTrue(self.started["a"].wait(TIMEOUT))
        self.ctl.pause_job(1)
        self.wait_state(1, "paused")
        self.started["a"].clear()
        self.gates["a"].set()
        self.ctl.resume_job(1)
        self.assertTrue(self.started["a"].wait(TIMEOUT))
        self.wait_state(1, "done")

    def test_a_failure_is_shown_on_the_job(self):
        a = self.meeting("a")
        self.behaviour["a"] = "fail"
        self.ctl.run_pipeline(a)
        self.gates["a"].set()
        self.wait_state(1, "failed")
        self.assertIn("ran out of memory", str(self.app.jobs.job(1)))

    def test_once_saving_has_started_a_pause_is_not_taken(self):
        a = self.meeting("a")
        saving = threading.Event()
        real_feed = self.app.jobs.feed

        def feed(job, text):
            real_feed(job, text)
            if text == progress.DOCX:
                self.ctl.pause_job(job)  # pressed just as the files are being saved
                saving.set()

        self.app.jobs.feed = feed
        self.ctl.run_pipeline(a)
        self.gates["a"].set()
        self.assertTrue(saving.wait(TIMEOUT))
        self.wait_state(1, "done")


    def test_waiting_meetings_run_in_the_order_they_were_queued(self):
        names = ["a", "b", "c"]
        for n in names:
            self.meeting(n)
            self.gates[n].set()
        gate = threading.Event()
        self.gates["first"], self.started["first"] = gate, threading.Event()
        first = Meeting(self.root / "first")
        first.create()
        self.ctl.run_pipeline(first)  # (holds the worker while the others are queued)
        self.assertTrue(self.started["first"].wait(TIMEOUT))
        for n in names:
            self.ctl.run_pipeline(Meeting(self.root / n))
        gate.set()
        for job in (1, 2, 3, 4):
            self.wait_state(job, "done")
        self.assertEqual(self.order, ["first", "a", "b", "c"])

    def test_a_resumed_meeting_goes_to_the_back(self):
        a, b, c = self.meeting("a"), self.meeting("b"), self.meeting("c")
        self.ctl.run_pipeline(a)
        self.assertTrue(self.started["a"].wait(TIMEOUT))
        self.ctl.run_pipeline(b)
        self.ctl.run_pipeline(c)
        self.ctl.pause_job(1)
        self.wait_state(1, "paused")
        self.assertTrue(self.started["b"].wait(TIMEOUT))
        self.ctl.resume_job(1)  # while b runs and c waits
        self.gates["a"].set(), self.gates["b"].set(), self.gates["c"].set()
        for job in (1, 2, 3):
            self.wait_state(job, "done")
        self.assertEqual(self.order, ["a", "b", "c", "a"])

    def test_a_pause_asked_for_just_before_saving_stops_before_the_files_are_written(self):
        a = self.meeting("a")
        real = pc.progress.DOCX

        def fake(meeting, cfg, prompt, progress=print):
            self.started["a"].set()
            self.ctl.pause_job(1)  # pressed a moment before the files are saved
            progress(real)
            (meeting.folder / "summary.docx").write_text("done", encoding="utf-8")
            return meeting, meeting.folder / "summary.docx"

        with mock.patch.object(pc, "process", fake):
            self.ctl.run_pipeline(a)
            self.wait_state(1, "paused")
        self.assertFalse((a.folder / "summary.docx").exists())

    def test_quitting_pauses_the_running_meeting_cancels_the_waiting_ones_and_ends_the_worker(self):
        a, b = self.meeting("a"), self.meeting("b")
        self.ctl.run_pipeline(a)
        self.assertTrue(self.started["a"].wait(TIMEOUT))
        self.ctl.run_pipeline(b)
        self.assertTrue(self.ctl.shutdown(TIMEOUT))
        self.assertEqual(self.state(1), "paused")
        self.assertFalse(self.started["b"].is_set())
        self.assertFalse(self.ctl._worker.is_alive())


if __name__ == "__main__":
    unittest.main()
