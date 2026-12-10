"""Races between the recorder's threads and the system-audio helper. Each test puts the threads in the one order that goes
wrong, using events at the racy moment, never sleeps, and runs it many times."""

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.recording import Recorder
from meeting_transcriber.settings.model import Settings

REPEAT = 50  # each scenario is run this many times: a fix must hold every time, not once


def helper_output(lines):
    """A helper process as the reader sees it: its output lines, and where it reports what it heard."""
    return SimpleNamespace(stdout=lines, observe=lambda event: None)


class StaleHelperOutput(unittest.TestCase):
    """the thread reading the system-audio helper's output read `self._proc` once and then wrote whatever it heard
    into the Recorder. A "FIRST <time>" that was still in the pipe when the recording stopped could be read after the next
    recording had started, and became the new recording's start of system audio: wrong offsets, and pauses cut out of the
    wrong place in system.wav."""

    def run_once(self):
        r = Recorder(Settings(meetings_dir=Path(tempfile.mkdtemp())), on_warning=lambda m: None)
        reading, release = threading.Event(), threading.Event()

        def old_helper_output():
            reading.set()  # the reader is waiting on the old helper's pipe
            release.wait(5)  # ...until the next recording has started
            yield "FIRST 111.0\n"

        r.meeting = Meeting(Path(tempfile.mkdtemp()) / "old")
        old = r.system._current = object()  # (what SystemAudioTrack.start does for each recording)
        reader = threading.Thread(target=r.system._read, args=(helper_output(old_helper_output()), old), daemon=True)
        reader.start()
        self.assertTrue(reading.wait(5))
        # the recording stops and the next one starts: a new meeting, a new helper, no system audio yet
        r.system._current = object()
        r.meeting = Meeting(Path(tempfile.mkdtemp()) / "new")
        r.sys_first = None
        release.set()
        reader.join(5)
        self.assertFalse(reader.is_alive())
        return r

    def test_the_old_helpers_first_line_is_not_given_to_the_next_recording(self):
        for _ in range(REPEAT):
            self.assertIsNone(self.run_once().sys_first)

    def test_the_current_helpers_first_line_still_counts(self):
        r = Recorder(Settings(meetings_dir=Path(tempfile.mkdtemp())), on_warning=lambda m: None)
        r.meeting = Meeting(Path(tempfile.mkdtemp()) / "m")
        current = r.system._current = object()
        r.system._read(helper_output(iter(["FIRST 123.5\n"])), current)
        self.assertEqual(r.sys_first, 123.5)


class StopHasTheLastWord(unittest.TestCase):
    """stop() wrote the final meta.json ("complete": true) under the meta lock, but let go of the meeting only after
    releasing it. A save waiting for the lock in that gap (the background saver, if its join timed out) wrote "complete":
    false over the final file, and the finished recording looked like a crashed one. Found by the stress run of the existing
    test_recorder_flow test; here the competing save is put in exactly that gap."""

    def test_a_save_in_the_gap_after_the_final_one_writes_nothing(self):
        for _ in range(REPEAT):
            r = Recorder(Settings(meetings_dir=Path(tempfile.mkdtemp())), on_warning=lambda m: None)
            r._start_capture = lambda m: None
            meeting = r.start()
            real_save = r._save_meta

            def save(end, complete):
                real_save(end, complete)
                if complete:  # the saver thread gets the lock the moment the final save lets go of it
                    real_save(end + 1, complete=False)

            r._save_meta = save
            self.assertIs(r.stop(), meeting)
            self.assertTrue(meeting.read_meta()["complete"])
            self.assertIsNone(r.meeting)


if __name__ == "__main__":
    unittest.main()
