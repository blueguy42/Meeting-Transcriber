"""Notifications are handed to the launcher (the process macOS knows as Meeting Transcriber) as one JSON line each on
stdout; without the launcher they are only logged."""

import json
import os
import subprocess
import sys
import unittest

SEND = """
from meeting_transcriber.desktop import macos
macos.notify("Summary ready", "Budget review", "/Meetings/2026-10-07_1030 - Budget review")
macos.notify("Screenshot failed", "é ⚠ " + "x" * 5000)
"""


@unittest.skipUnless(sys.platform == "darwin", "the launcher and its notifications are macOS")
class HandedToTheLauncher(unittest.TestCase):
    def run_app(self, launcher: bool) -> list[str]:
        env = {k: v for k, v in os.environ.items() if k != "MT_NOTIFICATIONS"}
        if launcher:
            env["MT_NOTIFICATIONS"] = "launcher"
        r = subprocess.run([sys.executable, "-c", SEND], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return r.stdout.splitlines()

    def test_each_notification_is_one_json_line_the_launcher_can_read(self):
        lines = self.run_app(launcher=True)
        self.assertEqual(len(lines), 2)
        first, second = (json.loads(l)["notification"] for l in lines)
        self.assertEqual(first, {"title": "Summary ready", "body": "Budget review",
                                 "folder": "/Meetings/2026-10-07_1030 - Budget review"})
        self.assertNotIn("folder", second)
        self.assertTrue(second["body"].startswith("é ⚠ x"))
        self.assertEqual(len(second["body"]), 600)  # long text is cut, so a line is always written in one piece
        self.assertTrue(all(l.isascii() and len(l.encode()) + 1 < 4096 for l in lines))

    def test_without_the_launcher_nothing_is_written(self):
        self.assertEqual(self.run_app(launcher=False), [])


if __name__ == "__main__":
    unittest.main()
