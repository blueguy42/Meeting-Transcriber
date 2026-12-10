"""The pipeline's progress reports are typed events: what they mean is in their type and fields, and their text (what the
status line and the log show) is exactly what it was when they were plain strings."""

import unittest
from pathlib import Path

from meeting_transcriber.core import progress
from meeting_transcriber.processing.jobs import Tracker


class Texts(unittest.TestCase):
    def test_every_report_reads_as_before(self):
        for ev, text in (
            (progress.transcribing("Me", 0.62), "Transcribing Me… 62%"),
            (progress.transcribing("Others", bursts=14), "Transcribing Others (14 speech bursts)…"),
            (progress.speech_found({"Me": 3, "Others": 237}), "Speech found: Me=3; Others=237"),
            (progress.reading_documents(2, 5), "Reading documents… 2 of 5"),
            (progress.diarizing(40), "Telling speakers apart… 40%"),
            (progress.MATCHING_VOICES, "Telling speakers apart… matching voices"),
            (progress.downloading_model(2), "Downloading speaker model 2 of 2…"),
            (progress.downloading_whisper(412), "Downloading the Whisper model… 412 MB"),
            (progress.speakers_found("Others", 3), "Found 3 Others speaker(s)"),
            (progress.speakers_found("Others", 1), "Others: one speaker"),
            (progress.speakers_failed("no models"), "Speakers were not told apart: no models"),
            (progress.NAMING, "Naming speakers…"),
            (progress.naming_skipped("offline"), "Speaker names skipped: offline"),
            (progress.SUMMARIZING, "Summarizing with Claude…"),
            (progress.DOCX, "Creating Word document…"),
            (progress.audio_compression("saved 200 MB"), "Audio compression: saved 200 MB"),
        ):
            with self.subTest(text):
                self.assertEqual(str(ev), text)
                self.assertIsInstance(ev, progress.Event)


class Meaning(unittest.TestCase):
    def test_only_saving_cannot_be_stopped_and_only_audio_compression_waits_for_the_next_step(self):
        self.assertTrue(progress.DOCX.uncancellable)
        self.assertFalse(progress.audio_compression("x").may_interrupt)
        others = [progress.SUMMARIZING, progress.NAMING, progress.transcribing("Me", 0.5), progress.diarizing(3), progress.event("hello")]
        self.assertFalse(any(e.uncancellable for e in others))
        self.assertTrue(all(e.may_interrupt for e in others))

    def test_problems_are_said_by_the_event_not_found_in_its_words(self):
        self.assertTrue(progress.speakers_failed("x").problem)
        self.assertTrue(progress.Note("Word export failed", is_problem=True).problem)
        self.assertFalse(progress.event("this failed, but only in its words").problem)

    def test_a_plain_text_is_a_note(self):
        ev = progress.event("Ignored 3 mic burst(s) that were speaker echo")
        self.assertEqual((type(ev), str(ev)), (progress.Note, "Ignored 3 mic burst(s) that were speaker echo"))
        self.assertIs(progress.event(progress.NAMING), progress.NAMING)

    def test_events_cannot_be_changed(self):
        import dataclasses

        with self.assertRaises(dataclasses.FrozenInstanceError):
            progress.transcribing("Me", 0.5).fraction = 0.9


class Listeners(unittest.TestCase):
    def test_listeners_hear_every_report_and_text_moves_no_step(self):
        t = Tracker(("Me", "Others"))
        heard = []
        t.subscribe(lambda job, ev: heard.append((job, ev)))
        i = t.add(Path("/m/2026-10-20_1402"), summarize=True)
        t.begin(i)
        t.feed(i, "Summarizing with Claude…")  # the words of a step, as text: shown, nothing more
        self.assertNotEqual(t.snapshot()[0]["stage"], "summarizing")
        t.feed(i, progress.SUMMARIZING)
        self.assertEqual(t.snapshot()[0]["stage"], "summarizing")
        self.assertEqual([(j, str(e)) for j, e in heard], [(i, "Summarizing with Claude…"), (i, "Summarizing with Claude…")])
        self.assertEqual([type(e) for _, e in heard], [progress.Note, progress.Summarizing])

    def test_a_listener_that_fails_does_not_stop_the_job(self):
        t = Tracker(("Me", "Others"))
        t.subscribe(lambda job, ev: 1 / 0)
        i = t.add(Path("/m/2026-10-20_1402"), summarize=True)
        t.begin(i)
        with self.assertLogs("meeting_transcriber.processing.jobs", "ERROR"):
            t.feed(i, progress.SUMMARIZING)
        self.assertEqual(t.snapshot()[0]["stage"], "summarizing")


if __name__ == "__main__":
    unittest.main()
