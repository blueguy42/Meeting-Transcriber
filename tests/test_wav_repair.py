"""A WAV whose writer was stopped before it finished the header still says how much audio it holds after repair_header."""

import tempfile
import unittest
import wave
from pathlib import Path

from meeting_transcriber.core.wav import load_wav, repair_header


def write(path: Path, frames: int, after: bytes = b"") -> bytes:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(bytes(range(256)) * (frames * 2 // 256) + bytes(frames * 2 % 256))
    with path.open("ab") as f:
        f.write(after)
    return path.read_bytes()


def set_sizes(path: Path, riff: int | None = None, data: int | None = None) -> None:
    raw = bytearray(path.read_bytes())
    if riff is not None:
        raw[4:8] = riff.to_bytes(4, "little")
    if data is not None:
        raw[40:44] = data.to_bytes(4, "little")  # (the data chunk's size field, in a file the wave module wrote)
    path.write_bytes(bytes(raw))


class Repair(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "system.wav"

    def frames(self) -> int:
        with wave.open(str(self.path)) as w:
            return w.getnframes()

    def test_a_finished_file_is_left_alone(self):
        before = write(self.path, 1600)
        self.assertFalse(repair_header(self.path))
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_header_that_says_no_audio_is_repaired_and_the_samples_are_untouched(self):
        before = write(self.path, 1600)
        set_sizes(self.path, riff=36, data=0)
        self.assertEqual(self.frames(), 0)
        self.assertTrue(repair_header(self.path))
        self.assertEqual(self.frames(), 1600)
        self.assertEqual(self.path.read_bytes(), before)  # exactly what a finished writer would have written

    def test_a_header_that_says_less_than_the_file_holds_is_repaired(self):
        write(self.path, 1600)
        set_sizes(self.path, riff=36 + 800, data=800)
        self.assertTrue(repair_header(self.path))
        self.assertEqual(self.frames(), 1600)

    def test_a_header_that_says_more_than_the_file_holds_is_repaired(self):
        write(self.path, 1600)
        set_sizes(self.path, riff=0xFFFFFFF0, data=0xFFFFFFFF - 44)
        self.assertTrue(repair_header(self.path))
        self.assertEqual(self.frames(), 1600)

    def test_a_half_written_last_frame_is_not_counted(self):
        write(self.path, 1600, after=b"\x01")  # one byte of a sample that was never finished
        set_sizes(self.path, data=0)
        self.assertTrue(repair_header(self.path))
        self.assertEqual(self.frames(), 1600)

    def test_a_chunk_after_the_audio_is_kept_and_only_the_riff_size_is_fixed(self):
        write(self.path, 1600, after=b"LIST" + (4).to_bytes(4, "little") + b"INFO")
        set_sizes(self.path, riff=36)
        self.assertTrue(repair_header(self.path))
        self.assertEqual(self.frames(), 1600)
        self.assertEqual(self.path.read_bytes()[-12:-8], b"LIST")

    def test_a_file_that_is_not_a_wav_is_left_alone(self):
        self.path.write_bytes(b"not a wav file at all")
        self.assertFalse(repair_header(self.path))
        self.assertEqual(self.path.read_bytes(), b"not a wav file at all")

    def test_the_loader_reads_the_same_audio_before_and_after(self):
        write(self.path, 1600)
        set_sizes(self.path, riff=36, data=0)
        before = load_wav(self.path)
        repair_header(self.path)
        self.assertEqual(before.tolist(), load_wav(self.path).tolist())


if __name__ == "__main__":
    unittest.main()
