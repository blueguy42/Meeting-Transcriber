"""Pausing and cancelling the processing of a meeting.

The worker thread that processes a meeting is bound to a JobControl. The pipeline reports progress all the time, and the
app's progress callback calls check(), which raises Stopped as soon as a pause or cancel was asked for. So a step stops
at its next progress report (after the speech burst that is running, at the next speaker-separation tick...), and the code
that knows how to keep its place (the transcription checkpoint) catches Stopped, saves, and lets it go on up. Code that
cannot report progress (the Claude call) calls check() itself while it waits.
"""

import enum
import threading


class Stopped(Exception):
    """The meeting's processing was paused ("pause") or cancelled ("cancel")."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Phase(enum.Enum):
    RUNNING = "running"    # working: pause and cancel are possible
    STOPPING = "stopping"  # pause or cancel was asked for: the step stops at its next check()
    SAVING = "saving"      # writing the result files: too late to stop, it finishes


# What may follow what. Everything else is refused, so "asked to stop" and "started saving" can never both win.
_NEXT = {
    Phase.RUNNING: {Phase.STOPPING, Phase.SAVING},
    Phase.STOPPING: {Phase.STOPPING},  # (a pause can still become a cancel)
    Phase.SAVING: set(),
}


class JobControl:
    """The pause / cancel switch of one job. Changed from two threads (the UI asks to stop, the worker starts saving), so
    every change goes through _move, under a lock, and only along _NEXT."""

    def __init__(self):
        self._lock = threading.Lock()
        self._phase = Phase.RUNNING
        self._reason: str | None = None  # "pause" | "cancel" once asked for

    @property
    def phase(self) -> Phase:
        return self._phase

    @property
    def reason(self) -> str | None:
        return self._reason

    @property
    def locked(self) -> bool:
        """Saving the files: too late to pause or cancel."""
        return self._phase is Phase.SAVING

    def _move(self, to: Phase) -> bool:
        if to not in _NEXT[self._phase]:
            return False
        self._phase = to
        return True

    def stop(self, reason: str) -> bool:
        """Ask the job to stop. False if it is too late (it is saving the files)."""
        if reason not in ("pause", "cancel"):
            raise ValueError(f"unknown stop reason: {reason}")
        with self._lock:
            if not self._move(Phase.STOPPING):
                return False
            self._reason = reason
            return True

    def start_saving(self) -> bool:
        """The worker is about to write the result files. False if a stop was asked for first: then check() raises."""
        with self._lock:
            return self._move(Phase.SAVING)

    def check(self) -> None:
        with self._lock:
            if self._phase is Phase.STOPPING:
                raise Stopped(self._reason)


_local = threading.local()


def bind(ctrl: JobControl | None) -> None:
    _local.ctrl = ctrl


def check() -> None:
    """Raise Stopped if the job running on this thread was asked to stop. Does nothing outside a job."""
    ctrl = getattr(_local, "ctrl", None)
    if ctrl is not None:
        ctrl.check()
