"""The overall percentage of a job: each part gets the share of the time it is expected to take."""

import unittest
from pathlib import Path

from meeting_transcriber.core import progress
from meeting_transcriber.processing import estimate
from meeting_transcriber.processing.jobs import CREEP_LIMIT, Tracker

LABELS = ("Me", "Others")


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Shares(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.t = Tracker(LABELS, clock=self.clock)

    def start(self, **kw):
        options = {"summarize": True, "diarize": True, "naming": True, "audio": 2700.0} | kw
        self.id = self.t.add(Path("/m/2026-10-20_1500"), **options)
        self.t.begin(self.id)

    def feed(self, *messages):
        for m in messages:
            self.t.feed(self.id, m)

    def shown(self):
        return self.t.snapshot()[0]["progress"]

    def test_the_speech_found_is_read_back(self):
        from meeting_transcriber.processing.jobs import reading

        self.assertEqual(reading(progress.speech_found({"Me": 0, "Others": 237}), list(LABELS)), {"kind": "speech", "bursts": {"Me": 0, "Others": 237}})

    def test_a_muted_microphone_gets_no_share(self):
        self.start()
        self.feed(progress.speech_found({"Me": 0, "Others": 158}), progress.transcribing("Me", 1.0), progress.transcribing("Others", 0.5))
        s = estimate.expected(2700.0, {"mic": 0, "system": 158})
        total = sum(v for k, v in s.items() if k != "readdocs")
        self.assertAlmostEqual(self.shown(), (s["load"] + s["system"] / 2) / total, places=2)
        self.assertGreater(self.shown(), 0.3)

    def test_a_longer_meeting_gives_transcribing_more_of_the_whole(self):
        def at_naming(seconds):
            t = Tracker(LABELS, clock=Clock())
            i = t.add(Path("/m/2026-10-20_1500"), summarize=True, diarize=True, naming=True, audio=seconds)
            t.begin(i)
            t.feed(i, progress.NAMING)
            return t.snapshot()[0]["progress"]

        self.assertLess(at_naming(600.0), at_naming(5400.0))
        self.assertGreater(at_naming(5400.0), 0.9)

    def test_a_part_that_says_nothing_creeps_with_time_and_waits_near_its_end(self):
        self.start(transcribe=False, recorded=False, summarize=False, mode="name")
        self.assertEqual(self.shown(), 0.0)
        self.clock.now += estimate.NAMING / 2
        self.assertAlmostEqual(self.shown(), 0.5, places=2)
        self.clock.now += 600
        self.assertEqual(self.shown(), CREEP_LIMIT)

    def test_a_summary_alone_has_the_whole_percentage(self):
        self.start(transcribe=False, recorded=False, naming=False, mode="summarize")
        self.clock.now += estimate.expected(2700.0)["summarize"] / 2
        self.assertTrue(0.45 < self.shown() < 0.5, self.shown())
        self.feed(progress.DOCX)
        self.assertGreater(self.shown(), 0.95)

    def test_finding_the_speakers_creeps_until_the_voices_report(self):
        self.start()
        self.feed(progress.speech_found({"Me": 20, "Others": 100}), progress.transcribing("Me", 1.0), progress.transcribing("Others", 1.0))
        before = self.shown()
        self.clock.now += 20
        waiting = self.shown()
        self.assertGreater(waiting, before)
        self.feed(progress.transcribing("Others", 1.0))  # said twice: it does not start the wait over
        self.assertEqual(self.shown(), waiting)
        self.feed(progress.diarizing(50))
        self.assertGreater(self.shown(), waiting)
        self.feed(progress.MATCHING_VOICES, progress.speakers_found("Others", 3))
        self.assertEqual(self.t.snapshot()[0]["steps"][1]["state"], "now")

    def test_it_stands_still_while_paused_and_never_goes_back_on_resuming(self):
        self.start(transcribe=False, recorded=False, naming=False, mode="summarize")
        self.clock.now += 30
        self.t.pause(self.id)
        paused = self.shown()
        self.assertGreater(paused, 0.3)
        self.clock.now += 500
        self.assertEqual(self.shown(), paused)
        self.t.resume(self.id)
        self.t.begin(self.id)
        self.assertEqual(self.shown(), paused)  # the summary starts again: wait until it has caught up
        self.clock.now += 45
        self.assertGreater(self.shown(), paused)

    def test_downloading_a_model_does_not_move_it(self):
        self.start()
        self.feed(progress.downloading_whisper(10))
        self.clock.now += 300
        self.assertEqual(self.shown(), 0.0)


if __name__ == "__main__":
    unittest.main()
