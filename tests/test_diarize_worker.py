"""The speaker models run in a process of their own: what it reports is passed on, and it can be stopped at any moment."""

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from meeting_transcriber.core import control
from meeting_transcriber.core.progress import diarizing, MATCHING_VOICES
from meeting_transcriber.transcription import diarize

AUDIO = np.linspace(-1, 1, 16000 * 30, dtype=np.float32)  # more than a pipe holds at once

# stands in for diarize_worker: the first argument says how it behaves
STUB = """
import json, os, sys, time
how = sys.argv[1]
def say(m):
    print(json.dumps(m), flush=True)
if how == "silent":
    open(sys.argv[2], "w").write(str(os.getpid()))
    time.sleep(60)
data = sys.stdin.buffer.read()
if how == "crash":
    sys.stderr.write("boom in native code\\n"); os._exit(7)
if how == "error":
    say({"error": "the speaker models could not be loaded"}); sys.exit(1)
say({"percent": 40}); say({"matching": True})
say({"turns": [[0.0, float(len(data) // 4) / 16000, 3]], "prints": [[3, [1.0, 0.0], 30.0]]})
"""


class Worker(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "stub_worker.py").write_text(STUB)
        for patch in (mock.patch.object(diarize, "WORKER", "stub_worker"), mock.patch.dict(os.environ, {"PYTHONPATH": str(self.tmp)})):
            patch.start()
            self.addCleanup(patch.stop)

    def run_stub(self, how, other="x", progress=lambda m: None):
        return diarize.separate(AUDIO, how, other, 1, progress)

    def test_all_the_audio_goes_in_and_progress_and_results_come_out(self):
        said = []
        turns, prints = self.run_stub("ok", progress=said.append)
        self.assertEqual(said, [diarizing(40), MATCHING_VOICES])
        self.assertEqual(turns, [(0.0, 30.0, 3)])
        self.assertEqual((list(prints), prints[3][0].tolist(), prints[3][1]), ([3], [1.0, 0.0], 30.0))

    def test_its_errors_and_a_crash_become_errors_here(self):
        with self.assertRaisesRegex(RuntimeError, "could not be loaded"):
            self.run_stub("error")
        with self.assertRaisesRegex(RuntimeError, "exit 7: boom in native code"):
            self.run_stub("crash")

    def test_a_pause_ends_it_even_while_it_reports_nothing(self):
        ctrl, mark = control.JobControl(), self.tmp / "pid"
        control.bind(ctrl)
        self.addCleanup(control.bind, None)
        threading.Timer(0.8, ctrl.stop, ["pause"]).start()
        began = time.time()
        with self.assertRaises(control.Stopped):
            self.run_stub("silent", str(mark))
        self.assertLess(time.time() - began, 5)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(mark.read_text()), 0)  # the process is gone

    def test_a_stop_raised_by_the_progress_report_goes_on_up(self):
        def stop(_message):
            raise control.Stopped("cancel")

        with self.assertRaises(control.Stopped):
            self.run_stub("ok", progress=stop)


@unittest.skipUnless(diarize.available(), "sherpa-onnx is not installed")
class RealWorker(unittest.TestCase):
    def test_the_real_worker_starts_and_says_why_it_cannot_load_a_model(self):
        with self.assertRaisesRegex(RuntimeError, "speaker models"):
            diarize.separate(AUDIO, Path("/nonexistent/seg.onnx"), Path("/nonexistent/emb.onnx"), 1, lambda m: None)

    def test_the_real_models_answer_with_turns_and_voice_prints(self):
        """The whole worker with the real speaker models, on two synthetic voices taking turns (when the models are
        installed: the app downloads them on first use, so a fresh machine skips this)."""
        seg, emb = diarize.models_dir() / diarize.SEG_FILE, diarize.models_dir() / diarize.EMB_FILE
        if not (seg.exists() and emb.exists()):
            self.skipTest("the speaker models are not downloaded on this machine")
        sr, t = 16000, np.arange(16000 * 24) / 16000
        syllables = 0.5 * (1 + np.sin(2 * np.pi * 4 * t))
        low = sum(np.sin(2 * np.pi * 120 * k * t) / k for k in range(1, 8))
        high = sum(np.sin(2 * np.pi * 260 * k * t) / k for k in range(1, 8))
        turn = (t // 4).astype(int) % 2  # a new speaker every 4 seconds
        audio = (np.where(turn == 0, low, high) * syllables * 0.2).astype(np.float32)
        said = []
        turns, prints = diarize.separate(audio, seg, emb, 2, said.append)
        for start, end, speaker in turns:
            self.assertLessEqual(0.0, start)
            self.assertLess(start, end)
            self.assertLessEqual(end, len(audio) / sr + 0.1)
            self.assertIsInstance(speaker, int)
        for speaker, (vector, weight) in prints.items():
            self.assertGreater(len(vector), 0)
            self.assertGreater(weight, 0)
        self.assertTrue(said, "no progress was reported")


if __name__ == "__main__":
    unittest.main()
