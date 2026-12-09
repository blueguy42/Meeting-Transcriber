"""Plays a short stretch of an audio file (a sample of one speaker's voice), through the Mac's speakers. Main thread only."""

import logging

from Foundation import NSURL

log = logging.getLogger(__name__)

TICK = 0.06  # seconds between looking at how far the sample has got


class SamplePlayer:
    """One sample at a time: starting another stops the first. It can be paused, and moved within the stretch."""

    def __init__(self):
        self._player = None
        self._timer = None
        self._on_end = None
        self._on_tick = None
        self._start = 0.0
        self._length = 0.0
        self.paused = False
        self.finished = False  # the last sample played to its end (rather than being stopped)

    @property
    def playing(self) -> bool:
        """A sample is loaded: playing, or paused part way."""
        return self._player is not None

    @property
    def elapsed(self) -> float:
        """Seconds into the stretch."""
        if self._player is None:
            return 0.0
        return min(max(float(self._player.currentTime()) - self._start, 0.0), self._length)

    def play(self, path, start: float, seconds: float, on_end=lambda: None, on_tick=lambda elapsed: None) -> bool:
        """Play `seconds` of the file from `start`. on_tick(elapsed) is called a few times a second while it plays; on_end() when it stops
        (`finished` says whether it got to the end). -> False if it cannot be played."""
        from AVFoundation import AVAudioPlayer
        from Foundation import NSRunLoop, NSRunLoopCommonModes, NSTimer

        self.stop()
        player, error = AVAudioPlayer.alloc().initWithContentsOfURL_error_(NSURL.fileURLWithPath_(str(path)), None)
        if player is None:
            log.warning("Could not open %s for playback: %s", path, error)
            return False
        start = max(0.0, min(start, player.duration() - 0.1))
        player.setCurrentTime_(start)
        if not player.play():
            return False
        self._player, self._on_end, self._on_tick = player, on_end, on_tick
        self._start, self._length, self.paused, self.finished = start, max(0.1, min(seconds, player.duration() - start)), False, False
        # (a timer rather than the player's delegate: the sample ends before the file does)
        self._timer = NSTimer.timerWithTimeInterval_repeats_block_(TICK, True, lambda _t: self._tick())
        NSRunLoop.mainRunLoop().addTimer_forMode_(self._timer, NSRunLoopCommonModes)
        return True

    def _tick(self) -> None:
        if self._player is None or self.paused:
            return
        done = self.elapsed >= self._length - 0.02 or not self._player.isPlaying()
        if not done:
            self._on_tick(self.elapsed)
            return
        self.stop(finished=True)

    def pause(self) -> None:
        if self._player is not None and not self.paused:
            self._player.pause()
            self.paused = True

    def resume(self) -> None:
        if self._player is not None and self.paused and self._player.play():
            self.paused = False

    def seek(self, seconds: float) -> None:
        """Move to this many seconds into the stretch (it stays paused if it was)."""
        if self._player is not None:
            self._player.setCurrentTime_(self._start + max(0.0, min(seconds, self._length - 0.05)))
            self._on_tick(self.elapsed)

    def stop(self, finished: bool = False) -> None:
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
        player, on_end, self._player, self._on_end, self._on_tick = self._player, self._on_end, None, None, None
        self.paused = False
        if player is not None:
            self.finished = finished
            player.stop()
            if on_end:
                on_end()
