"""A paused transcription's saved progress (partial.json): a file that is damaged, or not what this version writes,
means starting the track again, never a crash."""

import json
import tempfile
import unittest
from pathlib import Path

from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.transcription.checkpoint import Checkpoint


class SavedProgress(unittest.TestCase):
    def setUp(self):
        self.meeting = Meeting(Path(tempfile.mkdtemp()) / "m")
        self.meeting.create()

    def saved(self, text: str) -> Checkpoint:
        self.meeting.partial_file.write_text(text, encoding="utf-8")
        return Checkpoint(self.meeting)

    def test_progress_saved_by_the_app_is_picked_up(self):
        cp = Checkpoint(self.meeting)
        cp.update("Me", "fp1", 3, [{"text": "hello"}], {"lang": "en"})
        cp.save()
        self.assertEqual(Checkpoint(self.meeting).resume("Me", "fp1"), (3, [{"text": "hello"}], {"lang": "en"}))
        self.assertEqual(Checkpoint(self.meeting).resume("Me", "another fingerprint"), (0, [], {}))

    def test_anything_else_starts_over(self):
        for text in ("[1, 2, 3]", '"text"', "42", "null", "{not json", '{"tracks": [1]}', '{"tracks": {"Me": 5}}',
                     '{"tracks": {"Me": {"fp": "fp1", "done": "three", "out": [], "state": {}}}}',
                     '{"tracks": {"Me": {"fp": "fp1"}}}',
                     '{"tracks": {"Me": {"fp": "fp1", "done": 1, "out": 7, "state": {}}}}'):
            with self.subTest(text=text):
                self.assertEqual(self.saved(text).resume("Me", "fp1"), (0, [], {}))

    def test_a_damaged_entry_does_not_lose_the_good_one_beside_it(self):
        good = {"fp": "fp1", "done": 2, "out": [], "state": {}}
        cp = self.saved(json.dumps({"tracks": {"Me": good, "Others": "garbage"}}))
        self.assertEqual(cp.resume("Me", "fp1"), (2, [], {}))
        self.assertEqual(cp.resume("Others", "fp1"), (0, [], {}))


if __name__ == "__main__":
    unittest.main()
