import unittest

from types import SimpleNamespace

from meeting_transcriber import platforms
from meeting_transcriber.recording.device_watcher import DeviceWatcher


class Watcher(unittest.TestCase):
    def setUp(self):
        self.ids = {"in": 1, "out": 10}
        names = {1: "MacBook Mic", 2: "AirPods", 10: "Speakers", 11: "AirPods"}
        devices = SimpleNamespace(default_input=lambda: self.ids["in"], default_output=lambda: self.ids["out"], name=names.get)
        p = platforms.use(audio_devices=devices)  # (the platform layer's devices, replaced: no CoreAudio in a test)
        p.__enter__()
        self.addCleanup(p.__exit__, None, None, None)
        self.seen = []
        self.recording = False
        self.watcher = DeviceWatcher(lambda track, name: self.seen.append((track, name)), active=lambda: not self.recording)

    def test_nothing_is_reported_until_a_device_changes(self):
        self.watcher.poll()
        self.assertEqual(self.seen, [])

    def test_a_switch_is_reported_once_with_the_new_name(self):
        self.ids["in"] = 2
        self.watcher.poll()
        self.watcher.poll()
        self.assertEqual(self.seen, [("mic", "AirPods")])
        self.ids["out"] = 11
        self.watcher.poll()
        self.assertEqual(self.seen[-1], ("system", "AirPods"))

    def test_while_recording_the_recorder_reports_so_this_stays_quiet_and_does_not_report_late(self):
        self.recording = True
        self.ids["in"] = 2
        self.watcher.poll()
        self.recording = False
        self.watcher.poll()  # the switch happened during the recording: not news any more
        self.assertEqual(self.seen, [])

    def test_a_device_that_disappears_is_not_a_switch(self):
        self.ids["in"] = None
        self.watcher.poll()
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()
