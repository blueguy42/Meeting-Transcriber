"""The transcription engine: which one each system gets, what the MLX one passes to mlx-whisper, that the burst loop uses
whichever engine it is given, and that a pause only continues with the same engine."""

import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from meeting_transcriber.core import control
from meeting_transcriber.core.errors import PlatformNotSupportedError
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.settings.model import Settings
from meeting_transcriber.transcription import checkpoint, decoding, engine


class FakeEngine:
    def __init__(self, name="fake", model_id="m"):
        self.name, self.model_id, self.calls = name, model_id, []

    def ensure_model(self, progress=lambda msg: None):
        pass

    def transcribe(self, audio, language, prompt):
        self.calls.append((len(audio), language, prompt))
        return {"language": language or "en", "segments": [
            {"start": 0.0, "end": 1.0, "text": f" sentence {len(self.calls)} from {self.name}", "avg_logprob": -0.2,
             "no_speech_prob": 0.0, "compression_ratio": 1.0}]}


class Choice(unittest.TestCase):
    def test_macos_gets_mlx_whisper_with_the_model_the_settings_name(self):
        e = engine.engine_for(Settings(model="mlx-community/whisper-x"), system="darwin")
        self.assertIsInstance(e, engine.MlxWhisperEngine)
        self.assertEqual((e.name, e.model_id), ("mlx-whisper", "mlx-community/whisper-x"))

    def test_another_system_says_there_is_no_engine_yet(self):
        e = engine.engine_for(Settings(model="m"), system="win32")
        with self.assertRaises(PlatformNotSupportedError) as cm:
            e.ensure_model()
        self.assertIn("win32", str(cm.exception))
        with self.assertRaises(PlatformNotSupportedError):
            e.transcribe(np.zeros(16000, dtype=np.float32), "en", None)


class MlxEngine(unittest.TestCase):
    def test_transcribe_passes_the_model_language_and_prompt_to_mlx_whisper(self):
        seen = {}

        def transcribe(audio, **kw):
            seen.update(kw, n=len(audio))
            return {"language": "id", "segments": []}

        with mock.patch.dict(sys.modules, {"mlx_whisper": SimpleNamespace(transcribe=transcribe)}):
            res = engine.MlxWhisperEngine("someone/whisper").transcribe(np.zeros(800, dtype=np.float32), "id", "Budi, Sari")
        self.assertEqual(res, {"language": "id", "segments": []})
        self.assertEqual(seen, {"path_or_hf_repo": "someone/whisper", "language": "id", "initial_prompt": "Budi, Sari",
                                "condition_on_previous_text": False, "verbose": None, "n": 800})

    def test_ensure_model_checks_its_own_model(self):
        with mock.patch("meeting_transcriber.transcription.models.ensure_model") as ensure:
            engine.MlxWhisperEngine("someone/whisper").ensure_model(print)
        ensure.assert_called_once_with("someone/whisper", print)


class BurstLoop(unittest.TestCase):
    def setUp(self):
        self.cfg = Settings(model="m", language="en", allowed_languages=["en"], vocabulary=["Budi"])
        self.audio = np.zeros(16000 * 60, dtype=np.float32)
        self.regions = [(i * 100, i * 100 + 50) for i in range(4)]

    def test_the_given_engine_transcribes_every_burst(self):
        fake = FakeEngine()
        out = decoding.transcribe_regions(self.audio, self.regions, self.cfg, 0.0, "Me", engine=fake)
        self.assertEqual(len(fake.calls), 4)
        self.assertTrue(all(lang == "en" and prompt and "Budi" in prompt for _n, lang, prompt in fake.calls))
        self.assertEqual([s["text"] for s in out], [f"sentence {i} from fake" for i in range(1, 5)])

    def test_a_pause_continues_only_with_the_same_engine(self):
        d = Meeting(tempfile.mkdtemp())

        def stop_at_two(f):
            if f >= 2 / 4:
                raise control.Stopped("pause")

        first = FakeEngine("one")
        with self.assertRaises(control.Stopped):
            decoding.transcribe_regions(self.audio, self.regions, self.cfg, 0.0, "Me", stop_at_two, ck=checkpoint.Checkpoint(d), engine=first)
        self.assertEqual(len(first.calls), 2)
        same = FakeEngine("one")
        decoding.transcribe_regions(self.audio, self.regions, self.cfg, 0.0, "Me", ck=checkpoint.Checkpoint(d), engine=same)
        self.assertEqual(len(same.calls), 2)  # continued after the two done bursts

        ck = checkpoint.Checkpoint(d)
        with self.assertRaises(control.Stopped):
            decoding.transcribe_regions(self.audio, self.regions, self.cfg, 0.0, "Me", stop_at_two, ck=ck, engine=FakeEngine("one"))
        other = FakeEngine("two")
        out = decoding.transcribe_regions(self.audio, self.regions, self.cfg, 0.0, "Me", ck=checkpoint.Checkpoint(d), engine=other)
        self.assertEqual(len(other.calls), 4)  # another engine: the track starts again
        self.assertTrue(all(s["text"].endswith("from two") for s in out))

    def test_the_fingerprint_names_the_engine(self):
        fp = lambda name: checkpoint.Checkpoint.fingerprint(self.cfg, self.audio, self.regions, name)
        self.assertNotEqual(fp("mlx-whisper"), fp("faster-whisper"))
        self.assertEqual(fp("mlx-whisper"), checkpoint.Checkpoint.fingerprint(self.cfg, self.audio, self.regions))


if __name__ == "__main__":
    unittest.main()
