"""Requests that come many times a second run at most once per interval, and the last one is never lost."""

import unittest

from meeting_transcriber.core.throttle import Throttle


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Throttling(unittest.TestCase):
    def setUp(self):
        self.clock, self.runs, self.scheduled = Clock(), [], []
        self.t = Throttle(lambda: self.runs.append(self.clock.now), lambda delay, fn: self.scheduled.append((delay, fn)), 0.1, self.clock)

    def fire_next(self):
        delay, fn = self.scheduled.pop(0)
        self.clock.now += delay
        fn()

    def test_the_first_request_runs_at_once_and_a_burst_becomes_one_run(self):
        for _ in range(90):
            self.t.request()
        self.assertEqual([d for d, _ in self.scheduled], [0.0])  # 90 requests, one scheduled run
        self.fire_next()
        self.assertEqual(self.runs, [100.0])

    def test_runs_are_at_least_an_interval_apart(self):
        self.t.request()
        self.fire_next()
        self.clock.now += 0.03
        self.t.request()
        self.assertAlmostEqual(self.scheduled[0][0], 0.07)  # waits for the rest of the interval
        self.fire_next()
        self.assertAlmostEqual(self.runs[1] - self.runs[0], 0.1)

    def test_a_request_while_it_runs_is_not_lost(self):
        def run():
            self.runs.append(self.clock.now)
            if len(self.runs) == 1:
                self.t.request()  # (a worker reported something while the bar was being drawn)

        self.t._run = run
        self.t.request()
        self.fire_next()
        self.assertEqual(len(self.scheduled), 1)
        self.fire_next()
        self.assertEqual(len(self.runs), 2)

    def test_from_many_threads_every_burst_ends_in_a_run(self):
        import threading

        for _ in range(20):
            threads = [threading.Thread(target=lambda: [self.t.request() for _ in range(50)]) for _ in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertEqual(len(self.scheduled), 1)
            self.fire_next()
        self.assertEqual(len(self.runs), 20)


if __name__ == "__main__":
    unittest.main()
