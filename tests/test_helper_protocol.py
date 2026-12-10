"""The Python side of the system-audio helper protocol (platforms/helper_protocol.py), spoken to real child processes:
a fake helper written in Python, and optionally the real Swift sck-audio."""

import os
import signal
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from meeting_transcriber import platforms
from meeting_transcriber.recording import Recorder
from meeting_transcriber.platforms import helper_protocol as hp
from meeting_transcriber.settings.model import Settings

ON_MAC = sys.platform == "darwin"


class HelperProtocol(unittest.TestCase):
    def test_lines_parse_into_typed_events_and_never_raise(self):
        self.assertEqual(hp.parse("FIRST 1796870962.82\n"), hp.Event(hp.EventKind.FIRST, at=1796870962.82))
        self.assertEqual(hp.parse("ERROR no permission\n"), hp.Event(hp.EventKind.ERROR, message="no permission"))
        self.assertEqual(hp.parse("RESTARTED\n").kind, hp.EventKind.RESTARTED)
        self.assertEqual(hp.parse("HELLO 2\n"), hp.Event(hp.EventKind.HELLO, version=2))
        self.assertEqual(hp.parse("MUTED\n").kind, hp.EventKind.MUTED)
        self.assertEqual(hp.parse("UNMUTED\n").kind, hp.EventKind.UNMUTED)
        for odd in ("", "FIRST", "FIRST soon", "HELLO", "HELLO two", "MUTED now", "first 1"):
            self.assertEqual(hp.parse(odd).kind, hp.EventKind.UNKNOWN, odd)

    def test_commands_and_arguments(self):
        self.assertEqual(hp.Command.for_muted(True).value, "MUTE")
        self.assertEqual(hp.Command.for_muted(False).value, "UNMUTE")
        self.assertEqual(hp.argv(Path("/h"), Path("/o.wav"), True), ["/h", "/o.wav", "--muted"])
        self.assertEqual(hp.argv(Path("/h"), Path("/o.wav"), False), ["/h", "/o.wav"])


FAKE_HELPER = '''#!{python}
"""Speaks helper_protocol like sck-audio: writes a WAV of silence, says FIRST, logs commands, finishes on SIGINT.
Its behaviour comes from the test: which version it speaks, whether it answers commands, whether it ever stops."""
import signal, sys, time, wave
out, log = sys.argv[1], sys.argv[1] + ".commands"
VERSION, ANSWER, IGNORE_SIGINT, HANG_UNFINISHED = {version}, {answer}, {ignore_sigint}, {hang_unfinished}

def finish(*_):
    w = wave.open(out, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes(16000 * 2)); w.close()
    sys.exit(0)

signal.signal(signal.SIGINT, signal.SIG_IGN if IGNORE_SIGINT or HANG_UNFINISHED else finish)
if HANG_UNFINISHED:  # a WAV whose header was never finished (says 0 bytes of audio), with half a second of audio after it
    w = wave.open(out, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b""); w._file.flush()
    w._file.write(bytes(8000 * 2)); w._file.flush()
sys.stderr.write("fake helper: starting\\n"); sys.stderr.flush()
if VERSION >= 2:
    print("HELLO %d" % VERSION, flush=True)
print("FIRST %f" % time.time(), flush=True)
print("RESTARTED", flush=True)
for line in sys.stdin:
    open(log, "a").write(line)
    if VERSION >= 2 and ANSWER and line.strip() in ("MUTE", "UNMUTE"):
        print(line.strip() + "D", flush=True)
time.sleep(60)
'''


def fake_helper(folder: Path, ignore_sigint: bool = False, version: int = 2, answer: bool = True, hang_unfinished: bool = False) -> Path:
    p = folder / "fake-helper"
    p.write_text(FAKE_HELPER.format(python=sys.executable, version=version, answer=answer, ignore_sigint=ignore_sigint,
                                    hang_unfinished=hang_unfinished), encoding="utf-8")
    p.chmod(0o755)
    return p


def lines_until(proc, kind, limit: int = 10):
    """Read the helper's lines, passing each to observe(), until one of `kind` (returned)."""
    for _ in range(limit):
        event = hp.parse(proc.stdout.readline())
        proc.observe(event)
        if event.kind is kind:
            return event
    raise AssertionError(f"no {kind} line")


class FakeCapture:
    """A SystemAudioCapture backed by the fake helper: the recorder sees exactly what it would see from sck-audio."""

    def __init__(self, exe: Path):
        self.exe = exe

    def available(self) -> bool:
        return True

    def start(self, out: Path, muted: bool) -> hp.HelperProcess:
        return hp.HelperProcess(self.exe, out, muted)


class PythonSwiftBoundary(unittest.TestCase):
    """The helper protocol against a real child process (the fake helper), and the Recorder talking to it through the
    platform layer (dependency injection)."""

    def test_a_helper_process_is_started_commanded_and_stopped(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            proc = hp.HelperProcess(fake_helper(t), t / "system.wav", muted=True)
            self.addCleanup(proc.stdout.close)
            self.assertEqual(hp.parse(proc.stdout.readline()), hp.Event(hp.EventKind.HELLO, version=2))
            self.assertEqual(hp.parse(proc.stdout.readline()).kind, hp.EventKind.FIRST)
            self.assertTrue(proc.send(hp.Command.UNMUTE))
            self.assertEqual(proc.stop(timeout=10), 0)  # finished the file on SIGINT
            self.assertEqual(wave.open(str(t / "system.wav")).getnframes(), 16000)
            self.assertFalse(proc.send(hp.Command.MUTE))  # gone: reported, not raised

    def test_a_helper_that_ignores_sigint_is_killed_after_the_timeout(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            proc = hp.HelperProcess(fake_helper(t, ignore_sigint=True), t / "system.wav", muted=False)
            self.addCleanup(proc.stdout.close)
            proc.stdout.readline()
            started = time.monotonic()
            self.assertIsNone(proc.stop(timeout=0.5))
            self.assertLess(time.monotonic() - started, 5)
            self.assertIsNotNone(proc.proc.poll())

    def test_a_version_2_helper_confirms_each_command(self):
        with tempfile.TemporaryDirectory() as t:
            t, unconfirmed = Path(t), []
            proc = hp.HelperProcess(fake_helper(t), t / "system.wav", muted=False, on_unconfirmed=unconfirmed.append, confirm_timeout=0.5)
            self.addCleanup(proc.stdout.close)
            lines_until(proc, hp.EventKind.FIRST)
            self.assertEqual(proc.version, 2)
            self.assertTrue(proc.send(hp.Command.MUTE))
            self.assertTrue(proc.send(hp.Command.UNMUTE))
            lines_until(proc, hp.EventKind.MUTED)
            lines_until(proc, hp.EventKind.UNMUTED)
            self.assertEqual(proc.unanswered(), [])
            time.sleep(0.8)  # (past the timeout: nothing is reported for answered commands)
            proc.stop(timeout=10)
            self.assertEqual(unconfirmed, [])

    def test_a_version_2_helper_that_does_not_answer_is_reported(self):
        with tempfile.TemporaryDirectory() as t:
            t, unconfirmed = Path(t), []
            proc = hp.HelperProcess(fake_helper(t, answer=False), t / "system.wav", muted=False, on_unconfirmed=unconfirmed.append,
                                    confirm_timeout=0.3)
            self.addCleanup(proc.stdout.close)
            lines_until(proc, hp.EventKind.FIRST)
            self.assertTrue(proc.send(hp.Command.MUTE))
            deadline = time.monotonic() + 5
            while not unconfirmed and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(unconfirmed, [hp.Command.MUTE])
            proc.stop(timeout=10)

    def test_a_version_1_helper_is_not_expected_to_answer(self):
        with tempfile.TemporaryDirectory() as t:
            t, unconfirmed = Path(t), []
            proc = hp.HelperProcess(fake_helper(t, version=1), t / "system.wav", muted=False, on_unconfirmed=unconfirmed.append,
                                    confirm_timeout=0.2)
            self.addCleanup(proc.stdout.close)
            lines_until(proc, hp.EventKind.FIRST)
            self.assertEqual(proc.version, 1)
            self.assertTrue(proc.send(hp.Command.MUTE))
            time.sleep(0.5)
            self.assertEqual((unconfirmed, proc.unanswered()), ([], []))
            self.assertEqual(proc.stop(timeout=10), 0)

    def test_sending_never_waits_for_a_helper_that_stopped_reading(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            proc = hp.HelperProcess(fake_helper(t, ignore_sigint=True, version=1), t / "system.wav", muted=False)
            self.addCleanup(proc.stdout.close)
            proc.proc.send_signal(signal.SIGSTOP)  # frozen: it reads nothing, so the pipe fills (64 KB) and a write would block
            self.addCleanup(lambda: (proc.proc.send_signal(signal.SIGCONT), proc.stop(timeout=0.5)))
            started = time.monotonic()
            for _ in range(20000):  # ~120 KB of commands
                proc.send(hp.Command.MUTE)
            self.assertLess(time.monotonic() - started, 2.0)

    def test_what_the_helper_writes_to_stderr_goes_to_the_log(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            proc = hp.HelperProcess(fake_helper(t), t / "system.wav", muted=False)
            self.addCleanup(proc.stdout.close)
            lines_until(proc, hp.EventKind.FIRST)
            with self.assertLogs(hp.log, level="INFO") as logged:
                proc.stop(timeout=10)
            self.assertTrue(any("fake helper: starting" in line for line in logged.output), logged.output)

    def test_a_helper_that_never_exits_is_killed_and_its_unfinished_file_still_has_the_audio(self):
        with tempfile.TemporaryDirectory() as t:
            t, said = Path(t), []
            with platforms.use(system_audio=FakeCapture(fake_helper(t, hang_unfinished=True))), mock.patch.object(hp, "STOP_TIMEOUT_S", 0.5):
                r = Recorder(Settings(meetings_dir=t / "meetings"), on_warning=said.append)
                r.mic.open = lambda: False  # (no microphone in a test)
                meeting = r.start()
                deadline = time.monotonic() + 10
                while r.sys_first is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                started = time.monotonic()
                r.stop()
                self.assertLess(time.monotonic() - started, 5)
            with wave.open(str(meeting.recordings_dir / "system.wav")) as w:
                self.assertEqual(w.getnframes(), 8000)  # the header was repaired from the file size
            self.assertTrue(meeting.read_meta()["complete"])

    def test_the_recorder_records_system_audio_through_the_platform_layer(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            with platforms.use(system_audio=FakeCapture(fake_helper(t))):
                r = Recorder(Settings(meetings_dir=t / "meetings"), on_warning=lambda m: None)
                r.mic.open = lambda: False  # (no microphone in a test)
                meeting = r.start()
                deadline = time.monotonic() + 10
                while r.sys_first is None and time.monotonic() < deadline:  # the FIRST line arrives on the reader thread
                    time.sleep(0.02)
                self.assertIsNotNone(r.sys_first)
                self.assertTrue(r.set_muted("system", True))
                self.assertTrue(r.set_muted("system", False))
                log = meeting.recordings_dir / "system.wav.commands"
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and (not log.exists() or len(log.read_text(encoding="utf-8").split()) < 2):
                    time.sleep(0.02)  # (wait until the helper has read both commands; a stop right after a send can overtake it)
                r.stop()
            self.assertEqual(log.read_text(encoding="utf-8").split(), ["MUTE", "UNMUTE"])
            meta = meeting.read_meta()
            self.assertTrue(meta["complete"])
            self.assertIsNotNone(meta["system_offset"])


@unittest.skipUnless(ON_MAC and os.environ.get("MT_TEST_REAL_HELPER") == "1", "set MT_TEST_REAL_HELPER=1 to record 1 s of system audio")
class RealSwiftHelper(unittest.TestCase):
    """The real sck-audio binary speaking the protocol (needs it built and Screen Recording permission)."""

    def test_real_helper_first_mute_and_clean_stop(self):
        from meeting_transcriber.platforms.macos import helper_path

        exe = helper_path()
        if exe is None:
            self.skipTest("sck-audio is not built")
        with tempfile.TemporaryDirectory() as t:
            proc = hp.HelperProcess(exe, Path(t) / "system.wav", muted=False)
            self.addCleanup(proc.stdout.close)
            hello = hp.parse(proc.stdout.readline())
            self.assertEqual(hello, hp.Event(hp.EventKind.HELLO, version=2))  # (before anything else)
            proc.observe(hello)
            lines_until(proc, hp.EventKind.FIRST)
            self.assertTrue(proc.send(hp.Command.MUTE))
            lines_until(proc, hp.EventKind.MUTED)
            self.assertEqual(proc.unanswered(), [])
            time.sleep(1)  # (let it write a second of audio)
            self.assertEqual(proc.stop(), 0)
            self.assertGreater(wave.open(str(Path(t) / "system.wav")).getnframes(), 0)


if __name__ == "__main__":
    unittest.main()
