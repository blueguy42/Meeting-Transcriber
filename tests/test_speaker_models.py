"""Downloading the speaker models: only the exact files the app was tuned on are used, and only over HTTPS. `curl` is
replaced by a stand-in, so nothing is downloaded."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.transcription import diarize

GOOD = {diarize.SEG_FILE: b"segmentation model", diarize.EMB_FILE: b"embedding model"}
PINNED_REAL = dict(diarize.MODELS)  # (taken before the tests replace them)
PINNED = {name: (f"https://example.test/{name}", hashlib.sha256(data).hexdigest()) for name, data in GOOD.items()}


class SpeakerModels(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.served = dict(GOOD)  # what the stand-in "downloads", by file name
        self.commands = []
        for p in (mock.patch.object(diarize, "MODELS", PINNED), mock.patch.object(diarize, "models_dir", lambda: self.dir),
                  mock.patch.object(diarize.subprocess, "run", self.curl)):
            p.start()
            self.addCleanup(p.stop)

    def curl(self, cmd, **kwargs):
        self.commands.append(cmd)
        out = Path(cmd[cmd.index("-o") + 1])
        name = next(n for n, (url, _) in PINNED.items() if url == cmd[-1])
        out.write_bytes(self.served[name])

    def test_first_use_downloads_both_over_https_only(self):
        said = []
        seg, emb = diarize.ensure_models(said.append)
        self.assertEqual((seg.read_bytes(), emb.read_bytes()), (GOOD[diarize.SEG_FILE], GOOD[diarize.EMB_FILE]))
        self.assertEqual(len(said), 2)
        for cmd in self.commands:
            self.assertEqual(cmd[cmd.index("--proto") + 1], "=https")
            self.assertEqual(cmd[cmd.index("--proto-redir") + 1], "=https")

    def test_models_already_here_are_not_downloaded_again(self):
        diarize.ensure_models()
        self.commands.clear()
        diarize.ensure_models()
        self.assertEqual(self.commands, [])

    def test_a_changed_or_truncated_file_is_downloaded_again(self):
        diarize.ensure_models()
        (self.dir / diarize.EMB_FILE).write_bytes(b"embedding mod")  # cut short
        self.commands.clear()
        diarize.ensure_models()
        self.assertEqual(len(self.commands), 1)
        self.assertEqual((self.dir / diarize.EMB_FILE).read_bytes(), GOOD[diarize.EMB_FILE])

    def test_a_download_that_is_not_the_expected_file_is_refused_and_not_kept(self):
        self.served[diarize.EMB_FILE] = b"a different model with the same name"
        with self.assertRaisesRegex(RuntimeError, "not the expected file"):
            diarize.ensure_models()
        self.assertTrue((self.dir / diarize.SEG_FILE).exists())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [diarize.SEG_FILE])  # no model and no .part left

    def test_a_failed_download_says_to_check_the_connection_and_leaves_nothing(self):
        def offline(cmd, **kwargs):
            Path(cmd[cmd.index("-o") + 1]).write_bytes(b"half")
            raise diarize.subprocess.CalledProcessError(6, cmd)

        with mock.patch.object(diarize.subprocess, "run", offline):
            with self.assertRaisesRegex(RuntimeError, "internet connection"):
                diarize.ensure_models()
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_the_pinned_files_are_the_ones_on_this_mac_when_they_are_installed(self):
        """The real pins against models the app downloaded earlier (skipped on a machine without them)."""
        real = diarize.config.settings_dir() / "models"
        for name, (url, sha256) in PINNED_REAL.items():
            self.assertTrue(url.startswith("https://huggingface.co/") and "/resolve/" in url)
            path = real / name
            if not path.exists():
                self.skipTest("the speaker models are not downloaded on this machine")
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), sha256)


if __name__ == "__main__":
    unittest.main()
