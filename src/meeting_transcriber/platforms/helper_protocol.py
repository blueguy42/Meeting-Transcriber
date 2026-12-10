"""The contract between the recorder and a native system-audio helper (on macOS the Swift `sck-audio`).

Written down in one place and typed, so that a helper for another platform only has to speak it too. Version 2 only adds
lines, so either side still works with a version 1 partner:

  start     <helper> <output.wav> [--muted]       (--muted: start writing silence, so there is no gap before a MUTE)
  stdin     "MUTE\\n" / "UNMUTE\\n"                  one command per line; the helper applies them in order
  stdout    "HELLO <version>"                      (2) the first line: the protocol version the helper speaks
            "MUTED" / "UNMUTED"                    (2) a MUTE / UNMUTE has been applied (in order with the audio)
            "FIRST <unix time>"                    the first audio buffer arrived (once)
            "ERROR <message>"                       something failed (capture keeps going if it can)
            "RESTARTED"                             the capture stream died and was replaced; the file stays aligned
  stderr    free text                               kept in a temporary file and written to the app's log when it stops
  stop      SIGINT (or SIGTERM, or closing stdin)   the helper finalises the WAV header and exits 0
            no exit within STOP_TIMEOUT_S           the caller kills it (a WAV without a final header still loads)

A version 1 helper says no HELLO, so no answer to a command is expected from it. From a version 2 helper, a command that
is not answered within CONFIRM_TIMEOUT_S is reported (for a mute: what you said may still be recorded).
"""

from __future__ import annotations

import enum
import logging
import queue
import signal
import subprocess
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

VERSION = 2  # the newest protocol this side speaks
STOP_TIMEOUT_S = 8.0
CONFIRM_TIMEOUT_S = 2.0


class Command(enum.Enum):
    MUTE = "MUTE"
    UNMUTE = "UNMUTE"

    @classmethod
    def for_muted(cls, muted: bool) -> Command:
        return cls.MUTE if muted else cls.UNMUTE

    @property
    def answer(self) -> EventKind:
        return EventKind.MUTED if self is Command.MUTE else EventKind.UNMUTED


class EventKind(enum.Enum):
    HELLO = "HELLO"
    MUTED = "MUTED"
    UNMUTED = "UNMUTED"
    FIRST = "FIRST"
    ERROR = "ERROR"
    RESTARTED = "RESTARTED"
    UNKNOWN = "UNKNOWN"  # a line this version does not know: ignored, so a newer helper never breaks an older app


@dataclass(frozen=True)
class Event:
    kind: EventKind
    at: float | None = None  # FIRST: unix time of the first sample
    message: str = ""  # ERROR: what failed; UNKNOWN: the line itself
    version: int | None = None  # HELLO: the protocol version of the helper


def parse(line: str) -> Event:
    """One line of helper output -> Event. Never raises: a malformed line is UNKNOWN."""
    text = line.strip()
    head, _, rest = text.partition(" ")
    if head == "FIRST":
        try:
            return Event(EventKind.FIRST, at=float(rest))
        except ValueError:
            return Event(EventKind.UNKNOWN, message=text)
    if head == "HELLO":
        try:
            return Event(EventKind.HELLO, version=int(rest))
        except ValueError:
            return Event(EventKind.UNKNOWN, message=text)
    if text in ("MUTED", "UNMUTED"):
        return Event(EventKind(text))
    if head == "ERROR":
        return Event(EventKind.ERROR, message=rest.strip())
    if text == "RESTARTED":
        return Event(EventKind.RESTARTED)
    return Event(EventKind.UNKNOWN, message=text)


def argv(executable: Path, out: Path, muted: bool) -> list[str]:
    return [str(executable), str(out), *(["--muted"] if muted else [])]


class HelperProcess:
    """One running helper: owns the process, its pipes and how it is stopped. `stdout` yields its lines; whoever reads them
    passes each event to `observe()`, which follows the version and the answers to commands.

    Commands are written by a thread of its own: `send()` never waits on the pipe, so a helper that stops reading cannot
    hold up the caller (who may hold a lock the interface needs)."""

    def __init__(self, executable: Path, out: Path, muted: bool, on_unconfirmed: Callable[[Command], None] | None = None,
                 confirm_timeout: float = CONFIRM_TIMEOUT_S):
        self._errors = tempfile.TemporaryFile()  # its stderr, for the log (a pipe nobody reads could fill and block it)
        self.proc = subprocess.Popen(
            argv(executable, out, muted),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._errors,
            text=True,
        )
        self.version = 1  # until it says HELLO
        self.on_unconfirmed = on_unconfirmed
        self.confirm_timeout = confirm_timeout
        self._lock = threading.Lock()
        self._waiting: list[Command] = []  # commands sent to a version 2 helper and not answered yet, oldest first
        self._broken = False  # writing to it failed: it has gone
        self._commands: queue.Queue = queue.Queue()
        self._writer = threading.Thread(target=self._write_loop, name="helper-commands", daemon=True)
        self._writer.start()

    @property
    def stdout(self):
        return self.proc.stdout

    def _write_loop(self) -> None:
        while (command := self._commands.get()) is not None:
            try:
                self.proc.stdin.write(command.value + "\n")
                self.proc.stdin.flush()
            except (AttributeError, OSError, ValueError):
                self._broken = True
                log.warning("Could not send %s to the system audio helper: it has stopped", command.value)
                return

    def send(self, command: Command) -> bool:
        """Queue one command. False if the helper has gone (it exited, or a write to it failed)."""
        if self._broken or self.proc.poll() is not None:
            return False
        if self.version >= 2:
            with self._lock:
                self._waiting.append(command)
            timer = threading.Timer(self.confirm_timeout, self._check, args=(command,))
            timer.daemon = True
            timer.start()
        self._commands.put(command)
        return True

    def observe(self, event: Event) -> None:
        """Follow what the helper said: its version, and which commands it has applied."""
        if event.kind is EventKind.HELLO and event.version:
            self.version = event.version
        elif event.kind in (EventKind.MUTED, EventKind.UNMUTED):
            with self._lock:
                answered = next((c for c in self._waiting if c.answer is event.kind), None)
                if answered is None:
                    log.warning("The system audio helper said %s, which nothing asked for", event.kind.value)
                    return
                self._waiting.remove(answered)

    def _check(self, command: Command) -> None:
        with self._lock:
            if command not in self._waiting:
                return
            self._waiting.remove(command)
        if self.proc.poll() is not None:
            return  # it stopped: that is reported where the recording ends
        log.warning("The system audio helper did not confirm %s within %.0f s", command.value, self.confirm_timeout)
        if self.on_unconfirmed is not None:
            try:
                self.on_unconfirmed(command)
            except Exception:
                log.warning("Reporting an unconfirmed command failed", exc_info=True)

    def unanswered(self) -> list[Command]:
        with self._lock:
            return list(self._waiting)

    def stop(self, timeout: float | None = None) -> int | None:
        """Ask the helper to finish the file and exit; kill it if it does not within `timeout` (STOP_TIMEOUT_S). Returns its
        exit code (None if killed)."""
        self._commands.put(None)
        try:
            self.proc.send_signal(signal.SIGINT)
            return self.proc.wait(timeout=STOP_TIMEOUT_S if timeout is None else timeout)
        except Exception:
            log.warning("The audio helper did not stop when asked; killing it", exc_info=True)
            self.proc.kill()
            try:
                self.proc.wait(timeout=2)
            except Exception:
                log.debug("The killed audio helper did not exit in time", exc_info=True)
            return None
        finally:
            try:  # (stdout stays open: the reader thread drains it to EOF and ends on its own)
                if self.proc.stdin is not None:
                    self.proc.stdin.close()
            except OSError:
                pass
            self._log_errors()

    def _log_errors(self) -> None:
        """What the helper wrote to stderr, into the app's log (once, when it has stopped)."""
        try:
            self._errors.seek(0)
            text = self._errors.read().decode("utf-8", "replace").strip()
            self._errors.close()
        except (OSError, ValueError):
            return
        for line in text.splitlines()[-50:]:  # (the end is what explains an exit)
            log.info("sck-audio: %s", line)
