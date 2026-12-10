"""The App puts its parts together: build it with the system pieces (hotkeys, microphone, threads, timers) stubbed out, and
check that what the bar asks for and what its buttons do reach the right part."""

import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from meeting_transcriber.app import app as app_module
from meeting_transcriber.app import recording_controller as recording_module
from meeting_transcriber.core import progress
from meeting_transcriber.meetings import documents
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.settings import config
from meeting_transcriber.settings.model import Settings


class Wiring(unittest.TestCase):
    def setUp(self):
        cfg = Settings(meetings_dir=Path(tempfile.mkdtemp()))
        patches = [
            mock.patch.object(config, "ensure_settings"),
            mock.patch.object(config, "load", return_value=cfg),
            mock.patch.object(app_module, "Hotkeys"),
            mock.patch.object(app_module, "every"),
            mock.patch.object(app_module, "on_main"),
            mock.patch.object(app_module, "AppHelper"),
            mock.patch.object(app_module, "permissions"),
            mock.patch("meeting_transcriber.app.permission_controller.permissions"),
            mock.patch("meeting_transcriber.app.permission_controller.threading"),
        ]
        mocks = []
        for p in patches:
            mocks.append(p.start())
            self.addCleanup(p.stop)
        app_module.permissions.missing.return_value = []
        mocks[7].missing.return_value = []  # the permission controller's own view of the permissions
        self.app = app_module.App()

    def test_the_controllers_share_what_the_app_owns(self):
        a = self.app
        self.assertIs(a.recording.rec, a.rec)
        self.assertIs(a.recording.docs, a.docs)
        self.assertIs(a.processing.jobs, a.jobs)
        self.assertIs(a.presenter.rec, a.rec)
        for part in (a.permissions, a.recording, a.processing, a.speakers, a.presenter):  # each gets what it uses, not the whole app
            self.assertFalse(any(v is a for v in vars(part).values()), type(part).__name__)

    def test_quitting_waits_for_the_bar_to_leave_then_stops_the_recording_and_ends_once(self):
        app, order = self.app, []
        app.bar = mock.Mock()
        app.rec = mock.Mock(recording=True, mic_stuck=False)
        app.rec.stop.side_effect = lambda: order.append("stop")
        app.quit()
        app.quit()  # a second click while it leaves
        (done,), _ = app.bar.leave.call_args
        self.assertEqual((app.bar.leave.call_count, order), (1, []))  # still recording while it is on its way
        done()
        self.assertEqual(order, ["stop"])
        app_module.AppHelper.callLater.assert_called_with(0.4, app._terminate)

    def test_ending_stops_the_workers_in_order_first(self):
        app, order = self.app, []
        app.rec = mock.Mock(mic_stuck=False)
        app.processing.shutdown = lambda timeout: order.append(("processing", timeout))
        app.docs.shutdown = lambda timeout: order.append(("documents", timeout))
        with mock.patch("AppKit.NSApp") as nsapp:
            nsapp.terminate_.side_effect = lambda _: order.append("terminate")
            app._terminate()
        self.assertEqual(order, [("processing", 10.0), ("documents", 5.0), "terminate"])

    def test_a_worker_that_fails_to_stop_does_not_keep_the_app_open(self):
        app = self.app
        app.rec = mock.Mock(mic_stuck=False)
        app.processing.shutdown = mock.Mock(side_effect=RuntimeError("stuck"))
        with mock.patch("AppKit.NSApp") as nsapp, self.assertLogs("meeting_transcriber.app.app", "ERROR"):
            app._terminate()
        nsapp.terminate_.assert_called_once()

    def test_a_quit_that_fails_brings_the_bar_back(self):
        app = self.app
        app.bar = mock.Mock()
        app.rec = mock.Mock(recording=True)
        app.rec.stop.side_effect = OSError("disk full")
        app.quit()
        (done,), _ = app.bar.leave.call_args
        with self.assertRaises(OSError):
            done()
        app.bar.show.assert_called_once()
        self.assertFalse(app._quitting)

    def test_the_bar_asks_whether_to_show_in_captures(self):
        self.assertIs(self.app.presenter.overlay_in_captures(), False)
        self.app.cfg = self.app.cfg.replace(overlay_in_captures=True)
        self.assertIs(self.app.presenter.overlay_in_captures(), True)

    def test_the_bar_state_is_built_from_every_part(self):
        state = self.app.presenter.state()
        self.assertEqual((state["recording"], state["paused"], state["busy"], state["perm"], state["restart"]), (False, False, 0, False, False))
        self.assertIsNone(state["job"])

    def test_tips_menu_and_status_come_from_the_presenter(self):
        p = self.app.presenter
        self.assertEqual(p.overlay_tip("rec")["text"], "Start recording")
        self.assertEqual(p.overlay_tip("notes")["text"], "Take notes (while recording)")
        self.assertEqual(p.overlay_status(), {"jobs": [], "canRecord": True})
        self.assertEqual(p.overlay_docs(), {"docs": [], "shots": [], "paused": False, "addKey": "⌃⌥D", "shotKey": "⌃⌥S"})
        self.assertEqual(p.overlay_tip("doclist")["text"], "Documents & screenshots (while recording)")
        self.assertIn("settings", [i.get("id") for i in p.overlay_menu()])

    def recording_with_screenshots(self, *seconds):
        """Make the app think it is recording into a folder that holds a screenshot taken at each of `seconds`."""
        rec = self.app.rec
        meeting = Meeting(Path(tempfile.mkdtemp()))
        meeting.shots_dir.mkdir()
        for n in seconds:
            Image.new("RGB", (590, 320), "white").save(meeting.shot_file(n))
        rec.meeting, rec.shot_count = meeting, len(seconds)
        rec.clock.start(1000.0)
        rec.mic_first = rec.sys_first = None
        return meeting

    def test_the_list_names_each_screenshot_and_deletes_it_for_good(self):
        p, meeting = self.app.presenter, self.recording_with_screenshots(250, 3725)
        shots = p.overlay_docs()["shots"]
        self.assertEqual([(s["id"], s["name"], s["meta"]) for s in shots],
                         [("shot_00250.jpg", "Screenshot at 04:10", "590 × 320"), ("shot_03725.jpg", "Screenshot at 1:02:05", "590 × 320")])
        self.assertTrue(shots[0]["src"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(p.state()["shotsCount"], 2)
        self.assertEqual(p.overlay_tip("doclist")["text"], "Documents & screenshots · 2")
        self.assertEqual(p.overlay_docs_file("shots", "shot_00250.jpg"), meeting.shot_file(250))
        self.assertIsNone(p.overlay_docs_file("shots", "../meta.json"))  # only what is listed
        with mock.patch.object(self.app, "refresh_bar"):
            p.overlay_docs_action("delete_shot", "shot_00250.jpg")
        self.assertEqual(meeting.shot_files(), [meeting.shot_file(3725)])
        self.assertEqual(self.app.rec.shot_count, 1)

    def test_a_thumbnail_keeps_the_shape_of_its_screenshot(self):
        meeting = self.recording_with_screenshots()
        for n, size in enumerate([(1600, 900), (300, 600), (900, 100), (30, 20)]):
            Image.new("RGB", size, "white").save(meeting.shot_file(n))
        sizes = [Image.open(io.BytesIO(base64.b64decode(s["src"].split(",")[1]))).size for s in self.app.presenter.overlay_docs()["shots"]]
        self.assertEqual(sizes, [(192, 108), (54, 108), (216, 24), (162, 108)])  # as tall as the slot, unless that would be too wide

    def test_a_screenshot_is_named_by_the_time_the_transcript_will_give_it(self):
        self.recording_with_screenshots(250)
        self.app.rec.mic_first = 1002.0  # the first sound came two seconds after record was pressed
        self.assertEqual(self.app.presenter.overlay_docs()["shots"][0]["name"], "Screenshot at 04:08")

    def test_a_document_still_waiting_to_be_copied_is_previewed_from_the_original(self):
        meeting = self.recording_with_screenshots()
        source = Path(tempfile.mkdtemp()) / "Agenda.txt"
        source.write_text("one")
        new, _ = documents.add(meeting, [source], 5, False)
        p = self.app.presenter
        self.assertEqual(p.overlay_docs_file("docs", new[0]["id"]), source)
        self.assertEqual(p.overlay_tip("doclist")["text"], "Documents & screenshots · 0 of 1 document ready")

    def test_the_buttons_under_the_list_ask_for_the_list_to_come_back(self):
        p, a = self.app.presenter, self.app
        with mock.patch.object(a.recording, "shot") as shot, mock.patch.object(a.recording, "add_documents") as add, mock.patch.object(a, "refresh_bar"):
            p.overlay_docs_action("shot")
            p.overlay_docs_action("add")
        shot.assert_called_once_with(from_list=True)
        add.assert_called_once_with(from_list=True)

    def test_a_screenshot_taken_from_the_list_brings_it_back_even_when_cancelled(self):
        a = self.app
        self.recording_with_screenshots()
        a.rec.clock = mock.Mock(paused=False, **{"elapsed.return_value": 12.0})
        a.bar = mock.Mock()
        with mock.patch.object(a.rec, "require_screen_access"), mock.patch.object(recording_module, "screenshot") as screen:
            a.recording.shot(from_list=True)
            done = screen.AreaSelector.call_args.args[2]
            a.bar.docs.open.assert_not_called()  # not while you are choosing
            done(None)
        a.bar.docs.open.assert_called_once_with("shots", None)

    def test_a_button_reaches_its_controller(self):
        p, a = self.app.presenter, self.app
        with mock.patch.object(a.recording, "toggle") as toggle, mock.patch.object(a, "refresh_bar") as refresh:
            p.overlay_action("toggle")
        toggle.assert_called_once_with()
        refresh.assert_called_once_with()
        with mock.patch.object(a.permissions, "fix") as fix:
            p.overlay_action("perm")
        fix.assert_called_once_with()

    def test_menu_clicks_and_job_buttons_reach_the_processing_controller(self):
        p, a = self.app.presenter, self.app
        with mock.patch.object(a.processing, "summarize_chosen") as summarize:
            p.overlay_menu_click("summarize")
        summarize.assert_called_once_with()
        with mock.patch.object(a, "choose_prompt") as choose:
            p.overlay_menu_click("style:action-items-only")
        choose.assert_called_once_with("action-items-only")
        job = a.jobs.add(Path("/m/2026-10-29_1000"), summarize=True)
        with mock.patch.object(a.processing, "pause_job") as pause:
            a.jobs.begin(job)
            p.overlay_status_action("pause", job)
        pause.assert_called_once_with(job)

    def test_notes_typed_in_the_panel_are_kept_by_the_recording_controller(self):
        self.assertIsNone(self.app.presenter.overlay_notes_save("[00:10] a note"))
        self.assertEqual(self.app.recording.notes_text, "[00:10] a note")

    def test_the_hotkeys_are_the_recording_controllers(self):
        mapping = self.app._hotkeys.set.call_args[0][0]
        self.assertIn(self.app.recording.toggle, mapping.values())
        self.assertIn(self.app.recording.shot, mapping.values())

    def make_meeting(self):
        from meeting_transcriber.meetings.meeting import Meeting

        m = Meeting(self.app.cfg.meetings_dir / "2026-10-29_1000 - Weekly sync")
        m.create()
        m.write_meta({"started": "2026-10-29T10:00:00", "duration": 100.0})
        m.new_transcript_file.write_text("# T\n\n[00:00:03] Me: hi\n[00:00:06] Others 1: Budi here, hello everyone.\n[00:00:20] Others 2: Thanks.\n")
        return m

    def test_a_finished_meeting_in_the_panel_lists_its_speakers(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)
        a.jobs.finish(job, m.folder, m.transcript_file)
        done = a.presenter.overlay_status()["jobs"][0]
        self.assertEqual([r["label"] for r in done["speakers"]], ["Others 1", "Others 2"])
        self.assertFalse(done["canPlay"])  # no recording kept in this folder
        self.assertFalse(done["speakersChecked"])

    def test_naming_a_speaker_from_the_panel_asks_for_a_name_and_updates_the_transcript_and_the_rows(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)
        a.jobs.finish(job, m.folder, m.transcript_file)
        with mock.patch("meeting_transcriber.app.speaker_controller.ask_name", return_value="Rina") as ask, mock.patch("meeting_transcriber.app.speaker_controller.bring_to_front"):
            a.presenter.overlay_status_action("rename", job, "Others 2")
        self.assertEqual(ask.call_args[0][0], "Who is Others 2?")
        self.assertIn("] Rina: Thanks.", m.transcript_file.read_text())
        rows = {r["label"]: r["name"] for r in a.presenter.overlay_status()["jobs"][0]["speakers"]}
        self.assertEqual(rows, {"Others 1": None, "Others 2": "Rina"})  # the panel's list is fresh, not cached

    def test_a_name_that_is_refused_asks_again(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)
        a.jobs.finish(job, m.folder, m.transcript_file)
        with mock.patch("meeting_transcriber.app.speaker_controller.ask_name", side_effect=["Me", "Rina"]) as ask, \
                mock.patch("meeting_transcriber.app.speaker_controller.alert") as alert, mock.patch("meeting_transcriber.app.speaker_controller.bring_to_front"):
            a.presenter.overlay_status_action("rename", job, "Others 2")
        self.assertEqual(ask.call_count, 2)
        alert.assert_called_once()
        self.assertIn("] Rina: Thanks.", m.transcript_file.read_text())

    def test_the_summary_is_updated_from_a_stale_panel_through_the_processing_controller(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)
        a.jobs.finish(job, m.folder, m.transcript_file)
        other = a.jobs.add(m.folder, summarize=False)  # (a button dismisses its tab, so the second action needs its own)
        a.jobs.begin(other)
        a.jobs.finish(other, m.folder, m.transcript_file)
        with mock.patch.object(a.processing, "run_pipeline") as run:
            a.presenter.overlay_status_action("resummarize", job)
            a.presenter.overlay_status_action("namespeakers", other)
        self.assertEqual([c.kwargs for c in run.call_args_list], [{"summarize_only": True}, {"name_only": True}])

    def finished(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)
        a.jobs.finish(job, m.folder, m.transcript_file)
        return a, m, job

    def test_a_person_folds_open_one_at_a_time_and_closing_stops_the_sound(self):
        a, m, job = self.finished()
        folder = str(m.folder)
        a.presenter.overlay_status_action("open", job, "Others 1")
        rows = {r["label"]: r for r in a.presenter.overlay_status()["jobs"][0]["speakers"]}
        self.assertIn("open", rows["Others 1"])
        self.assertNotIn("open", rows["Others 2"])
        self.assertEqual((rows["Others 1"]["count"], rows["Others 1"]["open"]["count"], rows["Others 1"]["open"]["order"]), (1, 1, "clear"))
        a.speakers.playing = (folder, "Others 1")
        with mock.patch.object(a.speakers.player, "stop") as stop:
            a.presenter.overlay_status_action("open", job, "Others 2")  # another person: the first closes
        stop.assert_called_once_with()
        rows = {r["label"]: r for r in a.presenter.overlay_status()["jobs"][0]["speakers"]}
        self.assertNotIn("open", rows["Others 1"])
        self.assertIn("open", rows["Others 2"])

    def test_playing_a_person_opens_them_and_closes_the_one_that_was_open(self):
        a, m, job = self.finished()
        a.presenter.overlay_status_action("open", job, "Others 1")
        a.presenter.overlay_status_action("play", job, "Others 2")  # (no recording kept here, so nothing plays; the row still opens)
        rows = {r["label"]: r for r in a.presenter.overlay_status()["jobs"][0]["speakers"]}
        self.assertNotIn("open", rows["Others 1"])
        self.assertIn("open", rows["Others 2"])

    def test_the_sound_stops_when_the_panel_goes_away_or_another_tab_is_shown(self):
        a, m, job = self.finished()
        a.speakers.playing = (str(m.folder), "Others 1")
        with mock.patch.object(a.speakers.player, "stop") as stop:
            a.presenter.overlay_status_action("stopsound", None)
        stop.assert_called_once_with()
        a.speakers.playing = (str(m.folder), "Others 1")
        with mock.patch.object(a.speakers.player, "stop") as stop:
            a.presenter.overlay_status_action("dismiss", job)
        stop.assert_called_once_with()

    def test_a_new_sample_plays_only_if_the_sound_was_playing(self):
        a, m, job = self.finished()
        m.new_transcript_file.write_text("# T\n\n[00:00:03] Me: hi\n[00:00:06] Others 1: Budi here, hello everyone from the finance side.\n[00:00:40] Others 1: And a longer line that is clearly the best sample here.\n[00:01:10] Others 2: Thanks.\n")
        key = (str(m.folder), "Others 1")
        a.presenter.overlay_status_action("open", job, "Others 1")
        with mock.patch.object(a.speakers, "_play", return_value=True) as play, mock.patch.object(a.speakers.player, "stop") as stop:
            a.presenter.overlay_status_action("next", job, "Others 1")  # nothing playing: nothing starts
            self.assertEqual((play.call_count, stop.call_count), (0, 0))
            a.speakers.playing, a.speakers.paused = key, False
            with mock.patch.object(type(a.speakers.player), "playing", new_callable=mock.PropertyMock, return_value=True):
                a.presenter.overlay_status_action("prev", job, "Others 1")  # playing: the new one plays
                self.assertEqual(play.call_count, 1)
                a.speakers.paused = True
                a.presenter.overlay_status_action("next", job, "Others 1")  # paused: it is let go and the new one waits
                self.assertEqual((play.call_count, stop.call_count), (1, 1))

    def test_the_arrows_move_between_samples_and_the_order_keeps_the_sample_you_are_on(self):
        a, m, job = self.finished()
        m.new_transcript_file.write_text("# T\n\n[00:00:03] Me: hi\n[00:00:06] Others 1: Budi here, hello everyone from the finance side.\n[00:00:20] Others 1: Yes.\n[00:00:40] Others 1: And a longer line that is clearly the best sample here.\n[00:00:70] Others 2: Thanks.\n".replace("00:00:70", "00:01:10"))
        a.presenter.overlay_status_action("open", job, "Others 1")
        block = lambda: {r["label"]: r for r in a.presenter.overlay_status()["jobs"][0]["speakers"]}["Others 1"]["open"]
        self.assertEqual((block()["count"], block()["pos"]), (3, 0))
        first = block()["now"]["text"]
        a.presenter.overlay_status_action("next", job, "Others 1")
        self.assertEqual(block()["pos"], 1)
        a.presenter.overlay_status_action("order", job, "Others 1\ttime")
        self.assertEqual(block()["order"], "time")
        self.assertEqual(block()["now"]["text"].startswith("Yes"), False if block()["pos"] != 1 else block()["now"]["text"].startswith("Yes"))
        a.presenter.overlay_status_action("prev", job, "Others 1")
        a.presenter.overlay_status_action("prev", job, "Others 1")  # (cannot go before the first)
        self.assertEqual(block()["pos"], 0)
        self.assertTrue(block()["now"]["text"].startswith("Budi here"))
        a.presenter.overlay_status_action("pick", job, "Others 1\t2")
        self.assertEqual(block()["pos"], 2)
        self.assertEqual(block()["now"]["text"], first)  # (in time order the last line is the long one)

    def test_a_finished_meeting_s_tab_has_the_fields_the_panel_reads(self):
        from meeting_transcriber.core import ui_contract as c

        a, m, job = self.finished()
        a.presenter.overlay_status_action("open", job, "Others 1")
        done = a.presenter.overlay_status()["jobs"][0]

        def conforms(payload, kind):
            self.assertLessEqual(set(payload), c.keys(kind), kind.__name__)
            self.assertLessEqual(c.required(kind), set(payload), kind.__name__)

        conforms(done, c.StatusJob)
        self.assertLessEqual({"speakers", "speakersStale", "speakersChecked", "canPlay", "canName"}, set(done))
        for row in done["speakers"]:
            conforms(row, c.SpeakerRow)
        block = next(r["open"] for r in done["speakers"] if "open" in r)
        conforms(block, c.OpenSpeaker)
        conforms(block["now"], c.SpeakerNow)
        for sample in block["samples"]:
            conforms(sample, c.SpeakerSample)

    def test_earlier_and_later_stretch_the_sample_up_to_three_times_and_just_the_sample_resets_it(self):
        a, m, job = self.finished()
        a.presenter.overlay_status_action("open", job, "Others 1")
        block = lambda: {r["label"]: r for r in a.presenter.overlay_status()["jobs"][0]["speakers"]}["Others 1"]["open"]
        base = block()["secs"]
        for _ in range(5):
            a.presenter.overlay_status_action("more", job, "Others 1\tbefore")
        self.assertEqual(block()["before"], 3)
        self.assertEqual(block()["secs"], round(base + 6.0, 2))  # (the line starts 6 s in: there is no more before it)
        self.assertEqual(block()["lead"], 6.0)
        a.presenter.overlay_status_action("more", job, "Others 1\treset")
        self.assertEqual((block()["before"], block()["after"], block()["secs"]), (0, 0, base))
        a.presenter.overlay_status_action("through", job, "Others 1")
        a.presenter.overlay_status_action("list", job, "Others 1")
        self.assertEqual((block()["through"], block()["listOpen"]), (True, True))

    def test_processing_reports_are_logged_and_a_problem_is_a_warning(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)
        with self.assertLogs("meeting_transcriber.app.app", "INFO") as logs:
            a.jobs.feed(job, progress.SUMMARIZING)
            a.jobs.feed(job, progress.speakers_failed("no models"))
            a.jobs.feed(job, progress.event("Audio check: nothing failed here"))  # (words alone do not make a warning)
        self.assertEqual(logs.output, ["INFO:meeting_transcriber.app.app:Summarizing with Claude…",
                                       "WARNING:meeting_transcriber.app.app:Speakers were not told apart: no models",
                                       "INFO:meeting_transcriber.app.app:Audio check: nothing failed here"])

    def test_a_click_made_on_an_older_state_is_not_acted_on(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        a.jobs.begin(job)  # it started after the panel drew it as waiting
        with mock.patch.object(a.processing, "cancel_job") as cancel, mock.patch.object(a.presenter, "open_status") as redraw:
            a.presenter.overlay_status_action("cancel", job, "queued")
        cancel.assert_not_called()
        redraw.assert_called_once()
        self.assertEqual(a.jobs.job(job)["state"], "active")

    def test_cancelling_a_waiting_meeting_that_has_just_started_asks_nothing_and_cancels_nothing(self):
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=False)
        seen = a.jobs.job(job)  # (as the panel showed it: waiting)
        a.jobs.begin(job)
        with mock.patch("meeting_transcriber.app.processing_controller.alert") as ask:
            self.assertFalse(a.processing.cancel_job(job, seen))
        ask.assert_not_called()
        self.assertEqual(a.jobs.job(job)["state"], "active")

    def paused_while_naming(self, **kind):
        """A job that was paused at the naming step, and what resuming it starts."""
        a, m = self.app, self.make_meeting()
        job = a.jobs.add(m.folder, summarize=kind.get("auto", True), naming=True, transcribe=True)
        self.queued_with = a.cfg.replace(my_label="Saya")  # (the settings when it was queued, not the ones now)
        flags = (m, self.queued_with, kind.get("summarize_only", False), kind.get("transcribe_only", False), "default", False)
        a.processing.jobargs[job] = flags
        a.jobs.begin(job)
        a.jobs.feed(job, progress.NAMING)
        a.jobs.pause(job)
        self.assertEqual(a.jobs.job(job)["paused_at"], "naming")
        with mock.patch.object(a.processing, "_start_job") as start:
            a.processing.resume_job(job)
        return start.call_args

    def test_resuming_while_naming_names_the_speakers_and_leaves_the_summary_to_the_setting(self):
        call = self.paused_while_naming()
        self.assertTrue(call.kwargs["from_transcript"])
        self.assertEqual(call.args[3:5], (False, False))  # not turned into a summary-only job: the setting decides
        self.assertIs(call.args[2], self.queued_with)  # it carries on with the settings it was queued with

    def test_resuming_a_summary_job_paused_while_naming_still_summarizes(self):
        call = self.paused_while_naming(summarize_only=True)
        self.assertTrue(call.kwargs["from_transcript"])
        self.assertTrue(call.args[3])
        self.assertIs(call.args[2], self.queued_with)

    def test_processing_again_after_cancelling_while_naming_does_the_naming(self):
        a, m = self.app, self.make_meeting()
        job = {"id": 99, "folder": str(m.folder), "mode": "full"}
        with mock.patch.object(a.processing, "run_pipeline") as run, mock.patch.object(a.jobs, "dismiss"), \
                mock.patch("meeting_transcriber.processing.pipeline.config.find_claude", return_value="/bin/claude"):
            a.processing.process_again(job)
            from meeting_transcriber.meetings import speakers

            speakers.add_claude_run(m, a.cfg, {"model": None, "proposals": [], "same": [], "people": [], "people_not_found": []})
            a.processing.process_again(job)  # already named: only the summary is left
        self.assertEqual([c.kwargs for c in run.call_args_list], [{"from_transcript": True}, {"summarize_only": True}])

    def test_a_group_of_words_can_be_switched_from_the_menu(self):
        groups = [{"name": "Team", "on": True, "words": ["Budi"]}, {"name": "Client", "on": False, "words": ["Austin"]}]
        self.app.cfg = self.app.cfg.replace(word_groups=groups)
        with mock.patch.object(config, "load", return_value=self.app.cfg):
            sub = next(i for i in self.app.presenter.overlay_menu() if i.get("id") == "words")["sub"]
            self.assertEqual([(o["label"], o["checked"]) for o in sub], [("Team", True), ("Client", False)])
            with mock.patch.object(config, "set_values") as save, mock.patch.object(self.app, "_on_settings_changed"):
                self.app.presenter.overlay_menu_click("words:1")
        self.assertEqual([g["on"] for g in save.call_args[0][0]["word_groups"]], [True, True])
        self.assertFalse(groups[1]["on"])  # the loaded settings are not edited in place

    def test_only_a_changed_start_muted_setting_needs_a_restart(self):
        opened = dict(self.app._opened_with)
        self.assertFalse(self.app.needs_restart({**opened, "screenshot_scale": 100}))
        self.assertTrue(self.app.needs_restart({**opened, "start_muted_mic": not opened["start_muted_mic"]}))

    def restart(self, busy: int, answer: bool = True):
        """Ask for a restart with `busy` meetings processing; returns the question (a mock), the relaunch and the quit."""
        self.app.rec = mock.Mock(recording=False)
        self.app.jobs = mock.Mock(busy=busy)
        where = "meeting_transcriber.app.permission_controller."
        with mock.patch(where + "alert", return_value=answer) as alert, mock.patch(where + "bring_to_front"), \
                mock.patch(where + "subprocess.Popen") as again, mock.patch.object(self.app, "quit") as quit_:
            self.app.permissions.restart()
        return alert, again, quit_

    def test_restarting_asks_first_while_a_meeting_is_processing(self):
        alert, again, quit_ = self.restart(busy=1, answer=False)
        self.assertEqual((alert.call_count, again.call_count, quit_.call_count), (1, 0, 0))
        alert, again, quit_ = self.restart(busy=1, answer=True)
        self.assertEqual((alert.call_count, again.call_count, quit_.call_count), (1, 1, 1))

    def test_restarting_does_not_ask_when_nothing_is_processing(self):
        alert, again, quit_ = self.restart(busy=0)
        self.assertEqual((alert.call_count, again.call_count, quit_.call_count), (0, 1, 1))

    def test_the_menu_can_name_the_speakers_of_any_meeting(self):
        menu = self.app.presenter.overlay_menu()
        process = next(i for i in menu if i.get("id") == "process")
        self.assertEqual([o["id"] for o in process["sub"]], ["transcribe", "speakers", "summarize"])  # one submenu, the steps in order
        self.assertNotIn("summarize", [i.get("id") for i in menu])  # (no longer loose in the main menu)
        with mock.patch.object(self.app.processing, "name_chosen") as chosen:
            self.app.presenter.overlay_menu_click("speakers")
        chosen.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
