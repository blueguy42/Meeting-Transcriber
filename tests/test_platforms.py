"""The platform layer and the dependency rule: the core imports without macOS libraries, the right
implementations are chosen for each system, they can be replaced for a test, and a missing one says so instead of faking it."""

import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from meeting_transcriber import platforms
from meeting_transcriber.core import errors

ROOT = Path(__file__).resolve().parents[1]
ON_MAC = sys.platform == "darwin"

# The macOS UI shell: these modules are AppKit/PyObjC by nature and are replaced per platform as a whole.
UI_SHELL = ("meeting_transcriber.app.", "meeting_transcriber.bar", "meeting_transcriber.desktop.hotkeys",
            "meeting_transcriber.desktop.macos", "meeting_transcriber.desktop.player", "meeting_transcriber.recording.flash",
            "meeting_transcriber.recording.screenshot", "meeting_transcriber.app.settings_window")

BLOCKER = textwrap.dedent('''
    import builtins, ctypes, importlib, json, pkgutil, sys
    BLOCK = ("AppKit", "Foundation", "Quartz", "Vision", "AVFoundation", "WebKit", "PyObjCTools", "objc", "CoreFoundation",
             "QuickLookThumbnailing", "ApplicationServices", "CoreAudio", "ScreenCaptureKit", "mlx", "mlx_whisper")
    real_import, real_cdll = builtins.__import__, ctypes.CDLL
    def guarded(name, *a, **k):
        if name.split(".")[0] in BLOCK:
            raise ImportError(name + " is macOS-only (blocked)")
        return real_import(name, *a, **k)
    class CDLL(real_cdll):
        def __init__(self, name, *a, **k):
            if str(name).startswith(("/System/", "/usr/lib/libSystem")):
                raise OSError(str(name) + ": blocked")
            super().__init__(name, *a, **k)
    builtins.__import__, ctypes.CDLL = guarded, CDLL
    import meeting_transcriber as pkg
    failed = {}
    for m in pkgutil.walk_packages(pkg.__path__, "meeting_transcriber.", onerror=lambda n: None):
        if m.name.endswith("__main__"):
            continue
        try:
            importlib.import_module(m.name)
        except BaseException as e:
            failed[m.name] = type(e).__name__ + ": " + str(e)
    print(json.dumps(failed))
''')


class DependencyRule(unittest.TestCase):
    """The core imports without any macOS library (as it must on Windows); only the macOS UI shell may need them."""

    def test_the_core_imports_without_macos_libraries(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        r = subprocess.run([sys.executable, "-c", BLOCKER], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        import json

        failed = json.loads(r.stdout.strip().splitlines()[-1])
        core_failures = {m: e for m, e in failed.items() if not m.startswith(UI_SHELL)}
        self.assertEqual(core_failures, {})
        for must in ("meeting_transcriber.cli", "meeting_transcriber.recording", "meeting_transcriber.platforms"):
            self.assertNotIn(must, failed)

    def test_core_modules_do_not_import_the_macos_adapters(self):
        """Dependency inversion: the core asks platforms.current(); only the factory knows the macOS adapters (platforms.macos,
        platforms.quartz)."""
        src = ROOT / "src" / "meeting_transcriber"
        adapters = ("platforms.macos", "from .macos", "platforms.quartz", "from .quartz")
        offenders = [str(p.relative_to(src)) for p in src.rglob("*.py")
                     if any(a in p.read_text(encoding="utf-8") for a in adapters)]
        self.assertEqual(sorted(offenders), ["platforms/__init__.py"])


class PlatformSelection(unittest.TestCase):
    def test_macos_gets_the_native_adapters(self):
        p = platforms.for_system("darwin")
        self.assertEqual(p.name, "macos")
        self.assertIsInstance(p.processes, platforms.ProcessControl)
        self.assertIsInstance(p.audio_codec, platforms.AudioCodec)
        self.assertIsInstance(p.system_audio, platforms.SystemAudioCapture)
        for value, kind in ((p.desktop, platforms.Desktop), (p.text_recognition, platforms.TextRecognition),
                            (p.pdf, platforms.PdfDocuments), (p.screen, platforms.ScreenCapture)):
            self.assertIsInstance(value, kind)
        self.assertEqual(dict(p.audio_codec.formats), {"aac": "m4a", "flac": "flac"})

    def test_windows_says_what_is_missing_instead_of_faking_it(self):
        p = platforms.for_system("win32")
        self.assertFalse(p.system_audio.available())
        self.assertFalse(p.audio_codec.available())
        self.assertFalse(p.text_recognition.available())
        for call in (lambda: p.processes.isolated(), lambda: p.system_audio.start(Path("x.wav"), False),
                     lambda: p.audio_codec.compress(Path("a"), Path("b"), "aac"), lambda: p.desktop.open(Path("x")),
                     lambda: p.desktop.open_privacy_settings("screen"), lambda: p.processes.lower_priority(),
                     lambda: p.text_recognition.read_picture(b""), lambda: p.pdf.open(Path("x.pdf")),
                     lambda: p.screen.grab_display(0, 0)):
            with self.assertRaises(errors.PlatformNotSupportedError) as cm:
                call()
            self.assertIsInstance(cm.exception, RuntimeError)  # (handled like every other user-facing error)
            self.assertIn("win32", str(cm.exception))

    def test_current_is_chosen_once_and_use_replaces_it_only_inside_the_block(self):
        before = platforms.current()
        self.assertIs(platforms.current(), before)
        fake = platforms.for_system("win32").audio_codec
        with platforms.use(audio_codec=fake) as p:
            self.assertIs(platforms.current().audio_codec, fake)
            self.assertIs(p.processes, before.processes)  # the rest is kept
        self.assertIs(platforms.current(), before)

    def test_compression_is_skipped_where_no_codec_exists(self):
        from meeting_transcriber.meetings.audio import compress_meeting
        from meeting_transcriber.meetings.meeting import Meeting

        with tempfile.TemporaryDirectory() as t, platforms.use(platforms.for_system("win32")):
            m = Meeting(Path(t) / "m")
            m.audio_dir.mkdir(parents=True)
            (m.audio_dir / "mic.wav").write_bytes(b"RIFF")
            self.assertEqual(compress_meeting(m, "aac"), [])  # (as before on any non-Mac: the WAV is kept)
            self.assertTrue((m.audio_dir / "mic.wav").exists())


@unittest.skipUnless(ON_MAC, "macOS adapters")
class MacAdapters(unittest.TestCase):
    def test_afconvert_codec_round_trip(self):
        codec = platforms.for_system("darwin").audio_codec
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            wav = t / "mic.wav"
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes(16000 * 2 * 2))
            codec.compress(wav, t / "mic.m4a", "aac")
            self.assertAlmostEqual(codec.duration(t / "mic.m4a"), 2.0, delta=0.5)
            codec.decode(t / "mic.m4a", t / "back.wav")
            with wave.open(str(t / "back.wav")) as w:
                self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (16000, 1, 2))
            with self.assertRaises(errors.AppError):
                codec.compress(t / "missing.wav", t / "x.m4a", "aac")

    def test_terminate_tree_stops_the_child_and_its_children(self):
        with tempfile.TemporaryDirectory() as t:
            pidfile = Path(t) / "grandchild"
            script = ("import subprocess, sys, time; "
                      f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); open({str(pidfile)!r}, 'w').write(str(p.pid)); "
                      "time.sleep(60)")
            proc = platforms.run_isolated([sys.executable, "-c", script])
            deadline = time.monotonic() + 10
            while not (pidfile.exists() and pidfile.read_text()) and time.monotonic() < deadline:
                time.sleep(0.02)
            grandchild = int(pidfile.read_text())
            platforms.current().processes.terminate_tree(proc)
            proc.wait(timeout=10)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    os.kill(grandchild, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.02)
            else:
                self.fail("the grandchild outlived terminate_tree")
            platforms.current().processes.terminate_tree(proc)  # (already gone: no error)

    def test_the_desktop_hands_paths_and_settings_to_open(self):
        from meeting_transcriber.platforms import macos

        ran = []
        with mock.patch.object(macos.subprocess, "run", lambda cmd, **k: ran.append(cmd)):
            d = platforms.current().desktop
            d.open(Path("/tmp/Meetings"))
            d.reveal("/tmp/Meetings/summary.docx")
            d.open_privacy_settings("microphone")
            d.open_privacy_settings("screen")
        self.assertEqual(ran, [["open", "/tmp/Meetings"], ["open", "-R", "/tmp/Meetings/summary.docx"],
                               ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"],
                               ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"]])

    def test_lower_priority_makes_a_thread_utility_work_and_a_process_nicer(self):
        import ctypes
        import threading

        got = {}

        def worker():
            platforms.current().processes.lower_priority()
            got["qos"] = ctypes.CDLL("/usr/lib/libSystem.B.dylib").qos_class_self()

        t = threading.Thread(target=worker)
        t.start()
        t.join()
        self.assertEqual(got["qos"], 0x11)  # QOS_CLASS_UTILITY (only that thread: this one is untouched)
        check = "import os; from meeting_transcriber import platforms; platforms.current().processes.lower_priority(whole_process=True); print(os.nice(0))"
        r = subprocess.run([sys.executable, "-c", check], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(int(r.stdout.strip()), os.nice(0) + 5)

    def test_a_picture_from_the_screen_becomes_a_pillow_image(self):
        import Quartz

        cs = Quartz.CGColorSpaceCreateDeviceRGB()
        ctx = Quartz.CGBitmapContextCreate(None, 40, 20, 8, 0, cs, Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little)
        Quartz.CGContextSetRGBFillColor(ctx, 1, 0, 0, 1)
        Quartz.CGContextFillRect(ctx, ((0, 0), (40, 20)))
        img = platforms.current().screen.to_image(Quartz.CGBitmapContextCreateImage(ctx))
        self.assertEqual((img.size, img.getpixel((5, 5))), ((40, 20), (255, 0, 0)))

    def test_tool_env_adds_the_homebrew_folders(self):
        env = platforms.current().processes.tool_env({"PATH": "/usr/bin"})
        self.assertEqual(env["PATH"].split(os.pathsep), ["/usr/bin", "/opt/homebrew/bin", "/usr/local/bin"])



class HelperLookup(unittest.TestCase):
    """Which system-audio helper runs: the app's own, a checkout's build, or $MT_HELPER, and only from a checkout."""

    def setUp(self):
        from meeting_transcriber.platforms import macos

        self.macos = macos
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.app = self.tmp / "Meeting Transcriber.app"
        self.venv = self.app / "Contents" / "Resources" / "venv"
        self.checkout = self.tmp / "checkout"
        self.built = self.checkout / "native" / "sck-audio" / ".build" / "release" / "sck-audio"
        self.chosen = self.tmp / "my-helper"
        for f in (self.venv / "pyvenv.cfg", self.app / "Contents" / "Resources" / "sck-audio", self.built, self.chosen):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"")

    def lookup(self, prefix, checkout, mt_helper=None):
        env = {"MT_HELPER": str(mt_helper)} if mt_helper else {}
        with mock.patch.object(sys, "prefix", str(prefix)), mock.patch.object(self.macos, "PROJECT_DIR", checkout), \
                mock.patch.dict(os.environ, env, clear=False):
            if not mt_helper:
                os.environ.pop("MT_HELPER", None)
            return self.macos.helper_path()

    def test_the_app_is_found_from_its_python_environment(self):
        self.assertEqual(self.macos.app_bundle(str(self.venv)), self.app)
        self.assertIsNone(self.macos.app_bundle(str(self.tmp / ".venv")))
        self.assertIsNone(self.macos.app_bundle(str(self.app / "venv")))  # not under Contents/Resources: not the app's own

    def test_the_app_runs_its_own_helper_whatever_mt_helper_says(self):
        self.assertEqual(self.lookup(self.venv, self.checkout, mt_helper=self.chosen), self.app / "Contents" / "Resources" / "sck-audio")
        (self.app / "Contents" / "Resources" / "sck-audio").unlink()
        self.assertIsNone(self.lookup(self.venv, self.checkout, mt_helper=self.chosen))  # missing: none, never another one

    def test_a_checkout_uses_mt_helper_then_its_own_build(self):
        self.assertEqual(self.lookup(self.tmp / ".venv", self.checkout, mt_helper=self.chosen), self.chosen)
        self.assertEqual(self.lookup(self.tmp / ".venv", self.checkout), self.built)
        self.assertEqual(self.lookup(self.tmp / ".venv", self.checkout, mt_helper=self.tmp / "missing"), self.built)

    def test_an_installed_copy_outside_the_app_ignores_mt_helper(self):
        self.assertIsNone(self.lookup(self.tmp / ".venv", None, mt_helper=self.chosen))


if __name__ == "__main__":
    unittest.main()
