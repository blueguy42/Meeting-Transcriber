"""What notifications call a meeting and say about it."""

import sys
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber import platforms
from meeting_transcriber.app.app import warning_title
from meeting_transcriber.app.processing_controller import done_title
from meeting_transcriber.core import progress
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.recording.mic import MIC_BACK, MIC_STUCK, MicCapture


class MeetingNames(unittest.TestCase):
    def test_a_titled_meeting_is_called_by_its_title(self):
        self.assertEqual(Meeting("/m/2026-10-07_1030 - Budget review").display_name, "Budget review")
        self.assertEqual(Meeting("/m/2026-10-07_1030-2 - Budget review").display_name, "Budget review")

    def test_an_untitled_meeting_is_called_by_its_date_and_time(self):
        self.assertEqual(Meeting("/m/2026-10-07_1030").display_name, "7 Oct, 10:30")

    def test_any_other_folder_keeps_its_name(self):
        for name in ("Interview", "2026-13-40_9999"):
            self.assertEqual(Meeting("/m/" + name).display_name, name)


class Done(unittest.TestCase):
    meeting = Meeting("/m/2026-10-07_1030")

    def title(self, out, missed=(), name_only=False):
        return done_title(self.meeting, Path(out), name_only, set(missed))

    def test_says_what_is_ready(self):
        self.assertEqual(self.title("summary.docx"), "Summary ready")
        self.assertEqual(self.title(self.meeting.transcript_file), "Transcript ready")
        self.assertEqual(self.title(self.meeting.transcript_file, name_only=True), "Speakers ready to review")

    def test_says_what_was_skipped(self):
        self.assertEqual(self.title("summary.md", [progress.WordExportFailed]), "Summary ready, no Word file")
        self.assertEqual(self.title("summary.docx", [progress.NamingSkipped]), "Summary ready, speakers not named")


class Warnings(unittest.TestCase):
    def test_are_headed_by_what_they_are_about(self):
        self.assertEqual(warning_title(MIC_STUCK), "Microphone problem")
        self.assertEqual(warning_title(MIC_BACK), "Microphone reconnected")
        self.assertEqual(warning_title("The system audio helper is missing, so only your voice is being recorded."),
                         "System audio problem")


class NoMicrophone(unittest.TestCase):
    def test_an_outage_is_told_once_not_on_every_retry(self):
        sounddevice = mock.MagicMock()
        sounddevice.InputStream.side_effect = OSError("no input device")
        said = []
        mic = MicCapture(paused=lambda: False, muted=lambda: False, rel=lambda t, o: t - o, on_first=lambda t: None,
                         on_device_change=lambda t, n: None, warn=said.append)
        with mock.patch.dict(sys.modules, {"sounddevice": sounddevice}), mock.patch.object(platforms, "current"):
            self.assertFalse(mic.open())
            mic._lost = True  # (what the watcher notes before it tries again)
            self.assertFalse(mic.open())
        self.assertEqual(len(said), 1)


if __name__ == "__main__":
    unittest.main()
