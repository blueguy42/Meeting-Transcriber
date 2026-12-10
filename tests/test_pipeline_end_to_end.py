"""A recorded meeting folder goes through the real pipeline: speech found on both tracks, transcribed, summarized,
exported to Word, the folder renamed after the summary's title, and the audio compressed. Only the outside pieces are
stand-ins: Whisper (a fake `mlx_whisper` module), the model download, and Claude (a small local program)."""

import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.processing import pipeline
from meeting_transcriber.settings import config
from meeting_transcriber.settings.model import Settings
from meeting_transcriber.transcription import engine, transcribe

SR = 16000
SENTENCES = [" I will finish the migration script by Friday.", " Thanks everyone, let us ship on the fifteenth."]
FAKE_CLAUDE = """#!{python}
import sys
sys.stdin.read()
print("# Billing launch\\n\\n## Decisions\\n\\n- Ship on 15 January.")
"""


def speech_like(path: Path, seconds: float, talk: tuple[float, float], pitch: float) -> None:
    """Quiet noise with a loud voiced stretch (a harmonic tone that rises and falls) between talk[0] and talk[1]."""
    rng = np.random.default_rng(1)
    t = np.arange(int(seconds * SR)) / SR
    audio = rng.normal(0, 0.002, t.size)
    on = (t >= talk[0]) & (t < talk[1])
    syllables = 0.5 * (1 + np.sin(2 * np.pi * 4 * t))  # ~4 syllables a second
    voice = sum(np.sin(2 * np.pi * pitch * k * t) / k for k in range(1, 6)) * 0.25 * syllables
    audio[on] += voice[on]
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


class ProcessARecordedMeeting(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        settings = self.tmp / "settings"
        (settings / "prompts").mkdir(parents=True)
        (settings / "prompts" / "default.md").write_text("Summarize this meeting.\n", encoding="utf-8")
        claude = self.tmp / "claude"
        claude.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
        claude.chmod(0o755)

        self.meeting = Meeting(self.tmp / "Meetings" / "2026-12-10_0900")
        self.meeting.create()
        speech_like(self.meeting.recordings_dir / "mic.wav", 8, (1.0, 3.5), 140)
        speech_like(self.meeting.recordings_dir / "system.wav", 8, (4.5, 7.0), 220)
        self.meeting.write_meta({"started": "2026-12-10T09:00:00", "duration": 8.0, "mic_offset": 0.0, "system_offset": 0.0,
                                 "mic_muted": [], "system_muted": [], "complete": True})

        self.calls = []

        def fake_whisper(audio, **kw):
            self.calls.append(len(audio) / SR)
            return {"language": "en", "segments": [{"start": 0.0, "end": min(2.0, len(audio) / SR),
                                                     "text": SENTENCES[(len(self.calls) - 1) % 2], "avg_logprob": -0.2,
                                                     "no_speech_prob": 0.0, "compression_ratio": 1.2}]}

        self.cfg = Settings(meetings_dir=self.meeting.folder.parent, claude_path=str(claude), model="fake/whisper",
                            language="en", allowed_languages=["en"], vocabulary=[], diarize=False, name_speakers=False,
                            auto_summarize=True, compress_audio="aac" if sys.platform == "darwin" else "none")
        for p in (mock.patch.object(config, "settings_dir", lambda: settings),
                  mock.patch.dict(sys.modules, {"mlx_whisper": SimpleNamespace(transcribe=fake_whisper)}),
                  # mlx-whisper (faked above) on every system, and its model taken as already downloaded
                  mock.patch.object(transcribe, "engine_for", lambda cfg: engine.MlxWhisperEngine(cfg.model)),
                  mock.patch.object(engine.MlxWhisperEngine, "ensure_model", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_whole_pipeline(self):
        progress = []
        meeting, best = pipeline.process(self.meeting, self.cfg, progress=progress.append)

        self.assertEqual(meeting.folder.name, "2026-12-10_0900 - Billing launch")  # renamed after the summary's title
        self.assertFalse(self.meeting.folder.exists())
        self.assertEqual(best, meeting.folder / "summary.docx")
        self.assertTrue(best.exists() and best.stat().st_size > 0)

        transcript = meeting.transcript_file.read_text(encoding="utf-8")
        lines = [line for line in transcript.splitlines() if line.startswith("[")]
        self.assertEqual(len(lines), 2, transcript)
        # (the two tracks get different sentences: nearly the same words on both would be taken as the speakers' echo in your mic)
        self.assertRegex(lines[0], r"^\[00:00:0[01]\.\d{3}\] Me: I will finish the migration script by Friday\.$")  # your track, first
        self.assertRegex(lines[1], r"^\[00:00:0[45]\.\d{3}\] Others: Thanks everyone, let us ship on the fifteenth\.$")
        self.assertEqual(len(self.calls), 2)

        self.assertIn("Ship on 15 January.", meeting.summary_file("default").read_text(encoding="utf-8"))
        if sys.platform == "darwin":
            self.assertEqual(sorted(p.name for p in meeting.recordings_dir.iterdir()), ["mic.m4a", "system.m4a"])
        self.assertTrue(any("Summarizing" in str(p) for p in progress), progress)

    def test_processing_again_gives_the_same_result(self):
        meeting, _ = pipeline.process(self.meeting, self.cfg, progress=lambda m: None)
        first = meeting.transcript_file.read_text(encoding="utf-8").splitlines()[1:]
        meeting2, best = pipeline.process(meeting, self.cfg, progress=lambda m: None)  # from the compressed audio this time
        self.assertEqual(meeting2.folder, meeting.folder)  # not renamed twice
        self.assertEqual(len([l for l in meeting2.transcript_file.read_text(encoding="utf-8").splitlines() if l.startswith("[")]),
                         len([l for l in first if l.startswith("[")]))
        self.assertTrue(best.exists())


if __name__ == "__main__":
    unittest.main()
