import unittest
from pathlib import Path

from meeting_transcriber.core import progress
from meeting_transcriber.processing.jobs import reading, Tracker, display_name


class ProgressMessages(unittest.TestCase):
    def test_roundtrip(self):
        labels = ["Me", "Others"]
        self.assertEqual(reading(progress.transcribing("Me", 0.62), labels), {"kind": "transcribing", "label": "Me", "fraction": 0.62})
        self.assertEqual(reading(progress.transcribing("Others", bursts=14), labels)["fraction"], None)
        self.assertEqual(reading(progress.SUMMARIZING, labels), {"kind": "summarizing"})
        self.assertEqual(reading(progress.DOCX, labels), {"kind": "docx"})
        self.assertEqual(reading(progress.diarizing(40), labels), {"kind": "diarizing", "fraction": 0.4, "note": ""})
        self.assertEqual(reading(progress.MATCHING_VOICES, labels)["note"], "Matching voices")
        self.assertEqual(reading(progress.downloading_model(2), labels)["note"], "Downloading model 2 of 2")
        self.assertEqual(reading(progress.speakers_found("Others", 2), labels), {"kind": "diarized", "failed": False})
        self.assertEqual(reading(progress.speakers_found("Others", 1), labels), {"kind": "diarized", "failed": False})
        self.assertEqual(reading(progress.speakers_failed("no models"), labels), {"kind": "diarized", "failed": True})
        self.assertIsNone(reading(progress.speakers_found("Nobody", 2), labels))
        self.assertEqual(reading(progress.reading_documents(3, 5), labels), {"kind": "readdocs", "done": 3, "total": 5})
        self.assertIsNone(reading(progress.transcribing("Nobody", 0.05), labels))
        self.assertIsNone(reading(progress.event("Transcribing Me… 5%"), labels))  # (a text is only shown: the wording means nothing)


class Hotkeys(unittest.TestCase):
    def test_fmt_hotkey(self):
        from meeting_transcriber.desktop.hotkeys import fmt_hotkey

        self.assertEqual(fmt_hotkey("<ctrl>+<alt>+r"), "⌃⌥R")
        self.assertEqual(fmt_hotkey("<cmd>+<shift>+<f5>"), "⌘⇧F5")
        self.assertIsNone(fmt_hotkey(""))


class Names(unittest.TestCase):
    def test_display_name(self):
        self.assertEqual(display_name("2026-10-20_1402"), "Meeting, Oct 20 · 14:02")
        self.assertEqual(display_name("2026-10-07_1030 - Q4 Budget Review"), "Q4 Budget Review")
        self.assertEqual(display_name("something else"), "something else")


class Flow(unittest.TestCase):
    def setUp(self):
        self.t = Tracker(("Me", "Others"))
        self.id = self.t.add(Path("/m/2026-10-20_1402"), summarize=True)

    def job(self):
        return self.t.snapshot()[0]

    def test_full_run(self):
        self.assertEqual(self.job()["state"], "queued")
        self.assertEqual(self.t.busy, 1)
        self.t.begin(self.id)
        self.assertEqual(self.job()["stage"], "transcribing")
        kids = self.job()["steps"][1]["children"]  # both tracks are listed from the start
        self.assertEqual([(c["label"], c["state"], c["sub"]) for c in kids], [("Your mic", "now", ""), ("System audio", "todo", "Waiting")])
        self.t.feed(self.id, progress.transcribing("Me", bursts=3))
        self.t.feed(self.id, progress.transcribing("Me", 1.0))
        self.t.feed(self.id, progress.transcribing("Others", bursts=9))
        self.t.feed(self.id, progress.transcribing("Others", 0.62))
        tr = self.job()["steps"][1]
        self.assertEqual([(c["label"], c["state"], c["sub"]) for c in tr["children"]], [("Your mic", "done", ""), ("System audio", "now", "62%")])
        p1 = self.job()["progress"]
        self.assertTrue(0.55 < p1 < 0.75, p1)  # a 45-minute meeting is assumed: your mic and 62% of the system audio are most of its expected time
        self.t.feed(self.id, progress.SUMMARIZING)
        self.assertEqual(self.job()["stage"], "summarizing")
        self.assertEqual(self.job()["steps"][1]["state"], "done")
        self.assertGreater(self.job()["progress"], p1)
        self.t.feed(self.id, progress.DOCX)
        self.assertEqual(self.job()["stage"], "saving")
        self.t.finish(self.id, Path("/m/2026-10-20_1402 - Weekly sync"), Path("/m/x/summary.docx"))
        j = self.job()
        self.assertEqual((j["state"], j["progress"], j["name"]), ("done", 1.0, "Weekly sync"))
        self.assertEqual(self.t.busy, 0)
        self.t.acknowledge(self.id)
        self.assertEqual(self.t.snapshot(), [])

    def test_telling_speakers_apart_is_a_part_of_transcribing(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1500"), summarize=True, diarize=True)
        t.begin(i)
        kids = lambda: t.snapshot()[0]["steps"][1]["children"]
        self.assertEqual([c["label"] for c in kids()], ["Your mic", "System audio", "Speakers"])
        t.feed(i, progress.transcribing("Me", 1.0))
        t.feed(i, progress.transcribing("Others", 1.0))
        t.feed(i, progress.diarizing(40))
        self.assertEqual([(c["state"], c["sub"]) for c in kids()], [("done", ""), ("done", ""), ("now", "40%")])
        p = t.snapshot()[0]["progress"]
        t.feed(i, progress.speakers_found("Others", 3))
        self.assertEqual(kids()[2]["state"], "done")
        self.assertGreater(t.snapshot()[0]["progress"], p)
        # off: no extra line
        j = t.add(Path("/m/2026-10-20_1600"), summarize=True)
        t.begin(j)  # (queued behind the first one, but begin() works on any job)
        self.assertEqual(len(t.snapshot()[1]["steps"][1]["children"]), 2)

    def test_downloading_the_speech_model_comes_first(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1800"), summarize=True)
        t.begin(i)
        kids = lambda: t.snapshot()[0]["steps"][1]["children"]
        self.assertEqual(reading(progress.downloading_whisper(412), ["Me", "Others"]), {"kind": "whisper", "mb": 412})
        t.feed(i, progress.downloading_whisper(0))
        t.feed(i, progress.downloading_whisper(412))
        self.assertEqual([(c["label"], c["state"], c["sub"]) for c in kids()],
                         [("Downloading model", "now", "412 MB"), ("Your mic", "todo", "Waiting"), ("System audio", "todo", "Waiting")])
        self.assertEqual(t.snapshot()[0]["progress"], 0.0)  # the download does not move the ring
        t.feed(i, progress.transcribing("Me", 0.5))
        self.assertEqual([(c["state"], c["sub"]) for c in kids()], [("done", ""), ("now", "50%"), ("todo", "Waiting")])

    def test_reading_documents_and_the_summary_lines(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1700"), summarize=True, notes=4, documents=3, reading=True)
        steps = t.snapshot()[0]["steps"]
        self.assertEqual([s["key"] for s in steps], ["recorded", "readdocs", "transcribe", "summarize", "save"])
        self.assertEqual(next(s for s in steps if s["key"] == "summarize")["detail"], "with your notes (4 lines)\nand 3 documents")
        t.begin(i)
        self.assertEqual(t.snapshot()[0]["stage"], "reading")
        t.feed(i, progress.reading_documents(2, 5))
        self.assertEqual(t.snapshot()[0]["steps"][1]["sub"], "2 of 5")
        t.feed(i, progress.transcribing("Me", bursts=2))
        self.assertEqual((t.snapshot()[0]["steps"][1]["state"], t.snapshot()[0]["stage"]), ("done", "transcribing"))
        j = t.add(Path("/m/2026-10-20_1800"), summarize=True, documents=1)
        self.assertEqual(next(s for s in t.snapshot()[1]["steps"] if s["key"] == "summarize")["detail"], "with 1 document")

    def test_failure_and_unknown_messages(self):
        self.t.begin(self.id)
        self.t.feed(self.id, "Something else entirely")  # ignored
        self.t.fail(self.id, "boom")
        j = self.job()
        self.assertEqual((j["state"], j["error"]), ("failed", "boom"))

    def test_without_summary(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1500"), summarize=False)
        t.begin(i)
        self.assertEqual([s["key"] for s in t.snapshot()[0]["steps"]], ["recorded", "transcribe", "save"])

    def test_naming_the_speakers_is_a_step_between_transcribing_and_summarizing(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1500"), summarize=True, naming=True)
        self.assertEqual([s["key"] for s in t.snapshot()[0]["steps"]], ["recorded", "transcribe", "naming", "summarize", "save"])
        t.begin(i)
        t.feed(i, progress.transcribing("Me", 0.5))
        self.assertEqual(reading(progress.NAMING, ["Me", "Others"]), {"kind": "naming"})
        t.feed(i, progress.NAMING)
        snap = t.snapshot()[0]
        self.assertEqual((snap["stage"], [s["state"] for s in snap["steps"]]), ("naming", ["done", "done", "now", "todo", "todo"]))
        t.feed(i, progress.SUMMARIZING)
        self.assertEqual(t.snapshot()[0]["stage"], "summarizing")

    def test_a_run_that_names_the_speakers_without_having_the_step_does_not_finish_the_job_early(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1500"), summarize=True, transcribe=False, recorded=False, mode="summarize")
        t.begin(i)
        t.feed(i, progress.NAMING)
        self.assertEqual([s["state"] for s in t.snapshot()[0]["steps"]], ["now", "todo"])

    def test_a_naming_only_job_is_one_step(self):
        t = Tracker(("Me", "Others"))
        i = t.add(Path("/m/2026-10-20_1500"), summarize=False, transcribe=False, recorded=False, mode="name", naming=True)
        t.begin(i)
        self.assertEqual([s["key"] for s in t.snapshot()[0]["steps"]], ["naming"])
        t.finish(i, Path("/m/2026-10-20_1500"), Path("/m/2026-10-20_1500/transcript.md"))
        self.assertEqual(t.snapshot()[0]["state"], "done")


class StateTable(unittest.TestCase):
    """A job's state changes only along jobs.NEXT; a request that comes too late (the job moved on) is refused, not applied."""

    def setUp(self):
        self.t = Tracker(("Me", "Others"))
        self.id = self.t.add(Path("/m/2026-10-20_1402"), summarize=False)

    def state(self):
        return self.t.job(self.id)["state"]

    def test_the_normal_path(self):
        self.assertTrue(self.t.begin(self.id))
        self.assertTrue(self.t.pause(self.id))
        self.assertTrue(self.t.resume(self.id))
        self.assertEqual(self.state(), "queued")
        self.assertTrue(self.t.begin(self.id))
        self.assertTrue(self.t.finish(self.id, Path("/m/2026-10-20_1402"), Path("/m/x.docx")))
        self.assertEqual(self.state(), "done")

    def test_late_requests_are_refused_and_change_nothing(self):
        with self.assertLogs("meeting_transcriber.processing.jobs", "WARNING"):
            self.assertFalse(self.t.pause(self.id))  # not running yet
        self.assertEqual(self.state(), "queued")
        self.t.begin(self.id)
        self.t.finish(self.id, Path("/m/2026-10-20_1402"), Path("/m/x.docx"))
        for late in (lambda: self.t.cancel(self.id), lambda: self.t.fail(self.id, "x"), lambda: self.t.begin(self.id),
                     lambda: self.t.resume(self.id)):
            with self.assertLogs("meeting_transcriber.processing.jobs", "WARNING"):
                self.assertFalse(late())
            self.assertEqual(self.state(), "done")

    def test_a_cancelled_job_cannot_start(self):
        self.assertTrue(self.t.cancel(self.id))
        with self.assertLogs("meeting_transcriber.processing.jobs", "WARNING"):
            self.assertFalse(self.t.begin(self.id))
        self.assertEqual(self.state(), "cancelled")

    def test_every_state_is_in_the_table(self):
        from meeting_transcriber.processing.jobs import NEXT, JobState

        self.assertEqual(set(NEXT), set(JobState))
        self.assertTrue(all(to <= set(JobState) for to in NEXT.values()))


class EachJobKeepsItsLabels(unittest.TestCase):
    """A job reads its progress reports with the speaker labels it was queued with, even when another job (or a change in
    Settings) uses other labels meanwhile."""

    def test_two_jobs_with_different_labels(self):
        t = Tracker(("Me", "Others"))
        first = t.add(Path("/m/2026-10-20_1402"), summarize=False, labels=("Saya", "Lainnya"))
        second = t.add(Path("/m/2026-10-21_0900"), summarize=False, labels=("Me", "Others"))
        t.begin(first)
        t.feed(first, progress.transcribing("Saya", 1.0))
        t.feed(first, progress.transcribing("Lainnya", 0.5))
        job = next(j for j in t.snapshot() if j["id"] == first)
        kids = job["steps"][1]["children"]
        self.assertEqual([(c["key"], c["label"], c["state"], c["sub"]) for c in kids],
                         [("Saya", "Your mic", "done", ""), ("Lainnya", "System audio", "now", "50%")])
        t.begin(second)
        t.feed(second, progress.transcribing("Me", 0.25))
        job = next(j for j in t.snapshot() if j["id"] == second)
        self.assertEqual([(c["key"], c["sub"]) for c in job["steps"][1]["children"]], [("Me", "25%"), ("Others", "Waiting")])

    def test_a_job_added_without_labels_uses_the_list_default(self):
        t = Tracker(("Me", "Others"))
        job = t.add(Path("/m/2026-10-20_1402"), summarize=False)
        t.begin(job)
        t.feed(job, progress.transcribing("Me", 0.4))
        self.assertEqual(t.snapshot()[0]["steps"][1]["children"][0]["sub"], "40%")


if __name__ == "__main__":
    unittest.main()
