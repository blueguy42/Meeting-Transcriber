"""Running something at most a few times a second however often it is asked for (e.g. redrawing the bar while a worker
reports progress many times a second), without ever dropping the last request."""

import threading
import time
from collections.abc import Callable


class Throttle:
    """request() from any thread: `run` happens soon, at most once per `interval` seconds, and always after the last request.

    Requests that arrive while one is already waiting are folded into it. `schedule(delay, fn)` must call fn after `delay`
    seconds on the thread `run` belongs on (for the bar: the main thread)."""

    def __init__(self, run: Callable[[], None], schedule: Callable[[float, Callable[[], None]], None], interval: float = 0.1,
                 clock: Callable[[], float] = time.monotonic):
        self._run, self._schedule, self._interval, self._clock = run, schedule, interval, clock
        self._lock = threading.Lock()
        self._waiting = False
        self._last = float("-inf")

    def request(self) -> None:
        with self._lock:
            if self._waiting:
                return  # (the one that is waiting will show this change too: it reads the state when it runs)
            self._waiting = True
            delay = max(0.0, self._last + self._interval - self._clock())
        self._schedule(delay, self._fire)

    def _fire(self) -> None:
        with self._lock:
            self._waiting = False  # (cleared before running: a request made while it runs is not lost)
            self._last = self._clock()
        self._run()
