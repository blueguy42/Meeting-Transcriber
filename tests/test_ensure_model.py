import hashlib
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.core import control
from meeting_transcriber.transcription import models


def fake_downloader(script: str, *args: str):
    """A stand-in for models._spawn_download: a real child process running `script` (Python) with `args`, so the parent
    side (progress, pause and cancel, reading the answer) is the real one and nothing is downloaded."""
    def spawn(model, errors):
        return subprocess.Popen([sys.executable, "-c", textwrap.dedent(script), model, *args], stdout=subprocess.PIPE, stderr=errors)
    return spawn


class EnsureModel(unittest.TestCase):
    def test_a_local_folder_with_weights_passes(self):
        d = Path(tempfile.mkdtemp())
        (d / "weights.npz").write_bytes(b"x")
        models.ensure_model(str(d))

    def test_a_local_folder_without_weights_or_with_empty_ones_is_refused(self):
        d = Path(tempfile.mkdtemp())
        with self.assertRaises(RuntimeError):
            models.ensure_model(str(d))
        (d / "weights.safetensors").write_bytes(b"")
        with self.assertRaises(RuntimeError):
            models.ensure_model(str(d))


class ModelDownloadProgress(unittest.TestCase):
    """while the Whisper model downloads, the progress loop lists the cache's blob files and then asks each one's
    size. The downloader renames `<hash>.incomplete` to `<hash>` when a file is done; a rename between the two steps raised
    FileNotFoundError out of ensure_model, and the meeting's processing failed although the download was fine."""

    def test_a_file_renamed_by_the_downloader_does_not_fail_the_download(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            model = "owner/whisper-test"
            blobs = t / "hub" / ("models--" + model.replace("/", "--")) / "blobs"
            snapshot, raced = t / "snapshot", t / "raced"
            child = fake_downloader("""
                import json, sys, time
                from pathlib import Path
                blobs, snapshot, raced = map(Path, sys.argv[2:5])
                blobs.mkdir(parents=True)
                (blobs / "abc.incomplete").write_bytes(b"x" * 1024)
                for _ in range(500):  # stay "downloading" until the progress loop has hit the rename
                    if raced.exists():
                        break
                    time.sleep(0.02)
                snapshot.mkdir()
                (snapshot / "weights.npz").write_bytes(b"w")
                print(json.dumps({"path": str(snapshot)}))
            """, str(blobs), str(snapshot), str(raced))

            def not_cached(name, local_files_only=False):
                raise FileNotFoundError("not in the cache yet")

            real_stat = Path.stat

            def stat(self, *a, **kw):
                if self.name == "abc.incomplete":  # the downloader finishes this file right now
                    os.replace(self, self.with_name("abc"))
                    raced.touch()
                return real_stat(self, *a, **kw)

            import huggingface_hub
            from huggingface_hub import constants

            with mock.patch.object(huggingface_hub, "snapshot_download", not_cached), mock.patch.object(models, "_spawn_download", child), \
                    mock.patch.object(models, "POLL_S", 0.05), mock.patch.object(constants, "HF_HUB_CACHE", str(t / "hub")), \
                    mock.patch.object(Path, "stat", stat):
                models.ensure_model(model)  # must not raise
            self.assertTrue(raced.exists() and (snapshot / "weights.npz").exists())


class DownloadedFilesAreChecked(unittest.TestCase):
    """The hub names each cached file by its hash; a file whose content does not match is not used."""

    def snapshot(self, files: dict) -> Path:
        repo = Path(tempfile.mkdtemp())
        (repo / "blobs").mkdir()
        snap = repo / "snapshots" / "abc"
        snap.mkdir(parents=True)
        for name, (data, kind) in files.items():
            digest = (hashlib.sha256(data) if kind == "sha256" else hashlib.sha1(b"blob %d\0" % len(data) + data)).hexdigest()
            (repo / "blobs" / digest).write_bytes(data)
            (snap / name).symlink_to(Path("../../blobs") / digest)
        return snap

    def test_files_that_match_their_recorded_hash_pass(self):
        snap = self.snapshot({"weights.npz": (b"weights" * 1000, "sha256"), "config.json": (b'{"n_mels": 128}', "sha1")})
        models.verify_download(snap)
        self.assertTrue((snap / "weights.npz").exists())

    def test_a_damaged_file_is_refused_and_deleted_so_it_is_fetched_again(self):
        for name, kind in (("weights.npz", "sha256"), ("config.json", "sha1")):
            snap = self.snapshot({name: (b"original content", kind)})
            (snap / name).resolve().write_bytes(b"something else!!")  # changed after the hub recorded its hash
            with self.assertRaisesRegex(RuntimeError, f"{name} is damaged or not the published one"):
                models.verify_download(snap)
            self.assertFalse((snap / name).exists())
            self.assertEqual(list((snap.parents[1] / "blobs").iterdir()), [])

    def test_a_fresh_download_is_checked(self):
        snap = self.snapshot({"weights.npz": (b"weights", "sha256")})
        (snap / "weights.npz").resolve().write_bytes(b"tampered")
        calls, spawned = [], []

        def cached_only(name, local_files_only=False):
            calls.append(local_files_only)
            raise FileNotFoundError(name)

        child = fake_downloader("""
            import json, sys
            print(json.dumps({"path": sys.argv[2]}))
        """, str(snap))

        def spawn(model, errors):
            spawned.append(model)
            return child(model, errors)

        import huggingface_hub
        with mock.patch.object(huggingface_hub, "snapshot_download", cached_only), mock.patch.object(models, "_spawn_download", spawn), \
                mock.patch.object(huggingface_hub.constants, "HF_HUB_CACHE", str(snap.parents[2])):
            with self.assertRaisesRegex(RuntimeError, "damaged"):
                models.ensure_model("someone/whisper-tiny")
        self.assertEqual((calls, spawned), ([True], ["someone/whisper-tiny"]))  # the cache first, then one download



class TheDownloadIsAProcessOfItsOwn(unittest.TestCase):
    def setUp(self):
        import huggingface_hub

        self.hub = tempfile.mkdtemp()

        def not_cached(name, local_files_only=False):
            raise FileNotFoundError(name)

        for p in (mock.patch.object(huggingface_hub, "snapshot_download", not_cached), mock.patch.object(models, "POLL_S", 0.05),
                  mock.patch.object(huggingface_hub.constants, "HF_HUB_CACHE", self.hub)):
            p.start()
            self.addCleanup(p.stop)

    def test_a_cancel_ends_the_download_at_once(self):
        pid_file = Path(self.hub) / "pid"
        child = fake_downloader("""
            import os, sys, time
            open(sys.argv[2], "w").write(str(os.getpid()))
            time.sleep(60)
        """, str(pid_file))
        ctrl = control.JobControl()
        control.bind(ctrl)
        try:
            threading.Timer(0.5, lambda: ctrl.stop("cancel")).start()
            t0 = time.monotonic()
            with mock.patch.object(models, "_spawn_download", child), self.assertRaises(control.Stopped):
                models.ensure_model("someone/whisper-big")
            self.assertLess(time.monotonic() - t0, 5)
        finally:
            control.bind(None)
        pid = int(pid_file.read_text())
        with self.assertRaises(ProcessLookupError):  # (gone: killed and waited for, not left downloading)
            os.kill(pid, 0)

    def test_a_failed_download_says_why(self):
        child = fake_downloader("""
            import json
            print(json.dumps({"error": "403 Forbidden", "kind": "HTTPError"}))
            raise SystemExit(1)
        """)
        with mock.patch.object(models, "_spawn_download", child), \
                self.assertRaisesRegex(RuntimeError, r"Could not download the Whisper model someone/x \(HTTPError\): 403 Forbidden"):
            models.ensure_model("someone/x")

    def test_a_downloader_that_dies_says_what_it_printed_last(self):
        child = fake_downloader("""
            import sys
            sys.stderr.write("Traceback...\\nMemoryError: out of memory\\n")
            raise SystemExit(3)
        """)
        with mock.patch.object(models, "_spawn_download", child), \
                self.assertRaisesRegex(RuntimeError, r"\(exit 3\): MemoryError: out of memory"):
            models.ensure_model("someone/x")

    def test_the_real_downloader_module_runs(self):
        out = subprocess.run([sys.executable, "-c", "import meeting_transcriber.transcription.model_download as m; print(m.main.__name__)"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "main", out.stderr)


if __name__ == "__main__":
    unittest.main()
