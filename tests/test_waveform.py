"""The shape of the sound drawn beside a sample."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from meeting_transcriber.meetings import waveform
from meeting_transcriber.meetings.meeting import Meeting


def meeting_with_sound(seconds=6, loud_from=3.0):
    m = Meeting(Path(tempfile.mkdtemp()) / "2026-10-29_1000")
    m.create()
    t = np.arange(int(16000 * seconds)) / 16000
    x = np.where(t >= loud_from, 0.8, 0.01) * np.sin(2 * np.pi * 220 * t)
    with wave.open(str(m.audio_dir / "system.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return m


class Waveform(unittest.TestCase):
    def test_loudness_is_read_once_per_hundredth_of_a_second(self):
        env = waveform.envelope(meeting_with_sound())
        self.assertEqual(len(env), 600)

    def test_a_quiet_start_and_a_loud_end_draw_short_then_tall_bars(self):
        bars = waveform.peaks(waveform.envelope(meeting_with_sound()), 0.0, 6.0, 10)
        self.assertEqual(len(bars), 10)
        self.assertLess(max(bars[:4]), 0.4)
        self.assertEqual(max(bars), 1.0)
        self.assertGreater(min(bars[6:]), 0.9)

    def test_silence_and_a_stretch_past_the_end_draw_flat_bars(self):
        env = waveform.envelope(meeting_with_sound())
        self.assertEqual(waveform.peaks(env, 100.0, 106.0, 5), [waveform.FLOOR] * 5)

    def test_a_recording_that_is_not_there_has_no_sound(self):
        m = Meeting(Path(tempfile.mkdtemp()) / "2026-10-29_1000")
        m.create()
        self.assertIsNone(waveform.envelope(m))


if __name__ == "__main__":
    unittest.main()
