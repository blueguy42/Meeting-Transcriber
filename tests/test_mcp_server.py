"""The MCP server that lets Claude Desktop read your meetings: it reads only meeting folders inside the meetings folder,
whatever ids, styles and file names it is given (they come from a language model, so treat them as untrusted)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.integrations import mcp_server


class MeetingsFolderOnly(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.root = self.tmp / "Meetings"
        self.meeting = self.root / "2026-12-10_0900 - Weekly"
        (self.meeting / "shots").mkdir(parents=True)
        (self.meeting / "transcript.md").write_text("# Transcript\n[00:00:01.000] Me: hello\n", encoding="utf-8")
        (self.meeting / "summary-default.md").write_text("Decisions: ship in January", encoding="utf-8")
        (self.meeting / "shots" / "shot_00012.jpg").write_bytes(b"\xff\xd8\xff\xd9")
        (self.tmp / "secret.md").write_text("not a meeting", encoding="utf-8")  # next to the meetings folder
        (self.root / "notes.txt").write_text("a file, not a meeting", encoding="utf-8")
        os.symlink(self.tmp, self.root / "escape")  # a link inside the meetings folder that points out of it
        patcher = mock.patch.object(mcp_server, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_meeting_inside_the_folder_is_read(self):
        self.assertIn("hello", mcp_server.get_transcript(self.meeting.name))
        self.assertEqual(mcp_server.get_summary(self.meeting.name), "Decisions: ship in January")
        self.assertEqual(mcp_server.get_summary(self.meeting.name, "default"), "Decisions: ship in January")

    def test_ids_that_leave_the_meetings_folder_are_refused(self):
        for bad in ("..", "../Meetings/..", "../secret.md", str(self.tmp), "/etc", ".", "", "escape", "notes.txt", "missing"):
            with self.subTest(meeting_id=bad), self.assertRaises(ValueError):
                mcp_server._meeting(bad)

    def test_a_style_cannot_point_outside_the_meeting(self):
        (self.root / "summary-x").mkdir()  # even when a folder that would make "summary-../.." resolvable exists
        for style in ("../../secret", "../../../secret", "/etc/passwd", "x/../../secret"):
            with self.subTest(style=style):
                path = mcp_server._meeting(self.meeting.name).summary_file(style)
                self.assertEqual(path.parent, self.meeting)
                with self.assertRaises(FileNotFoundError):
                    mcp_server.get_summary(self.meeting.name, style)

    def test_a_screenshot_name_is_only_ever_a_file_in_shots(self):
        img = mcp_server.get_screenshot(self.meeting.name, "../../../secret.md")
        self.assertEqual(Path(img.path), self.meeting / "shots" / "secret.md")
        self.assertEqual(Path(mcp_server.get_screenshot(self.meeting.name, "shot_00012.jpg").path).name, "shot_00012.jpg")

    def test_the_list_has_every_meeting_folder_and_what_it_holds(self):
        listed = mcp_server.list_meetings()
        weekly = next(m for m in listed if m["id"] == self.meeting.name)
        self.assertEqual(weekly, {"id": self.meeting.name, "transcript": True, "summary": True, "screenshots": 1})
        self.assertNotIn("notes.txt", [m["id"] for m in listed])  # (files are not meetings)

    def test_a_missing_summary_says_so(self):
        (self.meeting / "summary-default.md").unlink()
        with self.assertRaises(ValueError):
            mcp_server.get_summary(self.meeting.name)


if __name__ == "__main__":
    unittest.main()
