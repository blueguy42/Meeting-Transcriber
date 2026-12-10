import sys
import unittest
from unittest import mock

from meeting_transcriber.settings import config, api as settings_api
import tempfile
from pathlib import Path


class OverlayInCaptures(unittest.TestCase):
    def test_off_by_default_and_editable(self):
        self.assertIs(config.defaults().overlay_in_captures, False)
        self.assertIn("overlay_in_captures", settings_api.EDITABLE)
        self.assertIn("overlay_in_captures", settings_api._public(config.defaults()))

    def test_only_a_boolean_is_accepted(self):
        self.assertIs(settings_api._check("overlay_in_captures", True), True)
        for bad in ("yes", 1, None):
            with self.assertRaises(ValueError):
                settings_api._check("overlay_in_captures", bad)


class ClaudePathValidation(unittest.TestCase):
    """Settings accepted a folder as the Claude program (os.access(X_OK) is true for folders), so every summary
    and speaker-naming run later failed with 'Permission denied' instead of the settings page saying no."""

    def test_a_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError):
                settings_api._check("claude_path", t)

    def test_an_executable_file_and_empty_are_accepted(self):
        with tempfile.TemporaryDirectory() as t:
            exe = Path(t) / "claude"
            exe.write_text("#!/bin/sh\n")
            exe.chmod(0o755)
            self.assertEqual(settings_api._check("claude_path", str(exe)), str(exe))
            self.assertEqual(settings_api._check("claude_path", ""), "")


class RenamingAStyle(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patch = mock.patch.object(config, "settings_dir", lambda: self.dir)
        patch.start()
        self.addCleanup(patch.stop)
        config.ensure_settings()
        (config.prompts_dir() / "notes.md").write_text("Write short notes.", encoding="utf-8")
        (config.prompts_dir() / "other.md").write_text("Something else.", encoding="utf-8")

    def names(self):
        return sorted(p["name"] for p in settings_api.snapshot()["prompts"])

    def test_changing_only_the_case_of_a_name_is_allowed(self):
        settings_api.rename_prompt("notes", "Notes")
        self.assertIn("Notes", self.names())
        self.assertNotIn("notes", self.names())
        self.assertEqual((config.prompts_dir() / "Notes.md").read_text(encoding="utf-8"), "Write short notes.")

    def test_the_default_style_follows_a_rename_by_case(self):
        config.set_values({"default_prompt": "notes"})
        settings_api.rename_prompt("notes", "NOTES")
        self.assertEqual(config.load().default_prompt, "NOTES")

    def test_taking_another_styles_name_is_still_refused(self):
        with self.assertRaisesRegex(ValueError, "already exists"):
            settings_api.rename_prompt("notes", "other")
        with self.assertRaisesRegex(ValueError, "already exists"):
            settings_api.rename_prompt("notes", "OTHER")  # (on a disk that ignores case this is "other")
        self.assertEqual((config.prompts_dir() / "other.md").read_text(encoding="utf-8"), "Something else.")


@unittest.skipUnless(sys.platform == "darwin", "Finder and file packages are macOS")
class OpeningTheMeetingsFolder(unittest.TestCase):
    """The settings page asks the app to show a folder; `open` would launch an app or a document, so only folders go."""

    def setUp(self):
        from meeting_transcriber.app import settings_window as window
        self.window, self.opened = window, []
        from meeting_transcriber.platforms import macos  # (the folder is handed to Finder by the platform layer's `open`)
        patch = mock.patch.object(macos.subprocess, "run", lambda cmd, **k: self.opened.append(cmd))
        patch.start()
        self.addCleanup(patch.stop)
        self.t = Path(tempfile.mkdtemp())

    def test_a_folder_is_shown_and_a_missing_one_is_created(self):
        for folder in (self.t, self.t / "new" / "Meetings"):
            self.window.open_folder(str(folder))
            self.assertTrue(folder.is_dir())
        self.assertEqual(self.opened, [["open", str(self.t)], ["open", str(self.t / "new" / "Meetings")]])

    def test_an_app_a_bundle_or_a_file_is_refused_and_not_opened(self):
        app = self.t / "Calculator.app"
        (app / "Contents").mkdir(parents=True)
        (app / "Contents" / "Info.plist").write_text("<plist/>", encoding="utf-8")
        doc = self.t / "notes.txt"
        doc.write_text("x", encoding="utf-8")
        for path in (app, doc, "relative/folder"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    self.window.open_folder(str(path))
        self.assertEqual(self.opened, [])


if __name__ == "__main__":
    unittest.main()
