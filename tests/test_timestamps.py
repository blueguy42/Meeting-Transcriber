"""The ways a time into the recording is written: each has readers that depend on its exact shape."""

import unittest

from meeting_transcriber.core import timestamps


class Timestamps(unittest.TestCase):
    def test_the_transcript_writes_milliseconds(self):
        self.assertEqual(timestamps.transcript(80.35), "00:01:20.350")
        self.assertEqual(timestamps.transcript(59.9996), "00:01:00.000")

    def test_notes_write_hours_only_when_there_are_some(self):
        self.assertEqual((timestamps.note(754), timestamps.note(3942), timestamps.note(-3)), ("[12:34]", "[1:05:42]", "[00:00]"))

    def test_documents_always_write_hours(self):
        self.assertEqual((timestamps.hms(65), timestamps.hms(3942), timestamps.hms(12.9)), ("00:01:05", "01:05:42", "00:00:12"))

    def test_proof_is_written_in_minutes_and_seconds(self):
        self.assertEqual((timestamps.minutes(65.7), timestamps.minutes(3942)), ("01:05", "65:42"))


if __name__ == "__main__":
    unittest.main()
