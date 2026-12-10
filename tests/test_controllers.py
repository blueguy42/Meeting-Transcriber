"""Each controller built on its own, from only what it uses (no App): what it does with those collaborators."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from meeting_transcriber.settings.model import Settings


class Permissions(unittest.TestCase):
    def make(self, recording=False, busy=0):
        from meeting_transcriber.app import permission_controller as pc

        for p in (mock.patch.object(pc, "permissions"), mock.patch.object(pc, "threading")):
            p.start()
            self.addCleanup(p.stop)
        pc.permissions.missing.return_value = []
        self.quit = mock.Mock()
        return pc, pc.PermissionController(recording=lambda: recording, busy=lambda: busy, quit=self.quit)

    def test_a_restart_while_recording_says_to_stop_first_and_does_not_quit(self):
        pc, ctl = self.make(recording=True)
        with mock.patch.object(pc, "notify") as said, mock.patch.object(pc.subprocess, "Popen") as again:
            ctl.restart()
        said.assert_called_once()
        self.assertEqual((again.call_count, self.quit.call_count), (0, 0))

    def test_a_restart_while_processing_is_refused_with_cancel(self):
        pc, ctl = self.make(busy=2)
        with mock.patch.object(pc, "alert", return_value=False) as asked, mock.patch.object(pc, "bring_to_front"), \
                mock.patch.object(pc.subprocess, "Popen") as again:
            ctl.restart()
        asked.assert_called_once()
        self.assertEqual((again.call_count, self.quit.call_count), (0, 0))

    def test_a_restart_with_nothing_going_on_relaunches_and_quits(self):
        pc, ctl = self.make()
        with mock.patch.object(pc.subprocess, "Popen") as again:
            ctl.restart()
        self.assertEqual((again.call_count, self.quit.call_count), (1, 1))


class Speakers(unittest.TestCase):
    def test_summarize_again_and_name_speakers_replace_the_tab_with_a_new_job(self):
        from meeting_transcriber.app.speaker_controller import SpeakerController

        dismissed, queued = [], []
        ctl = SpeakerController(settings=lambda: Settings(), bar=lambda: None, dismiss_job=dismissed.append,
                                run_pipeline=lambda meeting, **how: queued.append((meeting.folder.name, how)))
        folder = str(Path(tempfile.mkdtemp()) / "2026-12-10_1000")
        ctl.act("resummarize", {"id": 4, "folder": folder}, None)
        ctl.act("namespeakers", {"id": 5, "folder": folder}, None)
        self.assertEqual(dismissed, [4, 5])
        self.assertEqual(queued, [("2026-12-10_1000", {"summarize_only": True}), ("2026-12-10_1000", {"name_only": True})])


class Recording(unittest.TestCase):
    def make(self, recording: bool, bar):
        from meeting_transcriber.app.recording_controller import RecordingController

        self.refreshed = mock.Mock()
        return RecordingController(SimpleNamespace(recording=recording), mock.Mock(), settings=lambda: Settings(),
                                   reload_settings=lambda: Settings(), bar=lambda: bar, status=mock.Mock(), refresh_bar=self.refreshed,
                                   process=mock.Mock(), fix_permissions=mock.Mock())

    def test_the_notes_panel_opens_only_while_recording_with_a_bar(self):
        bar = mock.Mock()
        self.make(recording=False, bar=bar).toggle_notes()
        self.make(recording=True, bar=None).toggle_notes()
        self.assertEqual((bar.toggle_notes.call_count, self.refreshed.call_count), (0, 0))
        self.make(recording=True, bar=bar).toggle_notes()
        self.assertEqual((bar.toggle_notes.call_count, self.refreshed.call_count), (1, 1))


class Presenter(unittest.TestCase):
    def make(self):
        from meeting_transcriber.app.bar_presenter import BarPresenter

        self.calls = mock.Mock()
        return BarPresenter(SimpleNamespace(recording=False), mock.Mock(), recording=self.calls.recording, processing=self.calls.processing,
                            speakers=self.calls.speakers, permissions=self.calls.permissions, settings=lambda: Settings(),
                            bar=lambda: None, refresh_bar=self.calls.refresh, toggle_word_group=self.calls.words,
                            choose_prompt=self.calls.prompt, open_settings=self.calls.settings, confirm_quit=self.calls.quit)

    def test_a_bar_button_goes_to_its_controller_then_the_bar_redraws(self):
        p = self.make()
        p.overlay_action("quit")
        p.overlay_action("perm")
        p.overlay_action("shot")
        self.assertEqual([c[0] for c in self.calls.mock_calls],
                         ["quit", "refresh", "permissions.fix", "refresh", "recording.shot", "refresh"])

    def test_menu_items_reach_what_the_app_gave_the_presenter(self):
        p = self.make()
        p.overlay_menu_click("settings")
        p.overlay_menu_click("style:Default")
        p.overlay_menu_click("words:1")
        p.overlay_menu_click("summarize")
        self.calls.settings.assert_called_once_with()
        self.calls.prompt.assert_called_once_with("Default")
        self.calls.words.assert_called_once_with(1)
        self.calls.processing.summarize_chosen.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
