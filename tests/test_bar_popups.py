"""The floating bar and the popups beside it, built offscreen with a fake host: opening one popup closes the others, the toasts
take turns, and the panels are rebuilt when the bar is taken out of (or put back into) screenshots."""

import base64
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from AppKit import NSApplication
from Foundation import NSDate, NSRunLoop
from PIL import Image

from meeting_transcriber.bar import Bar
from meeting_transcriber.settings import config


GUI_TIER = unittest.skipUnless(os.environ.get("MT_GUI_TESTS") == "1",
                               "drives real windows or WebKit views; set MT_GUI_TESTS=1 to run (needs a logged-in Mac)")


class Host:
    def __init__(self):
        self.calls = []

    def overlay_in_captures(self): return False
    def overlay_action(self, op): self.calls.append(("action", op))
    def overlay_tip(self, tip_id): return {"text": f"tip {tip_id}", "hotkey": None}
    menu_items = [{"id": "settings", "label": "Settings…"}]
    def overlay_menu(self): return self.menu_items
    def overlay_menu_click(self, item_id): self.calls.append(("menu", item_id))
    status_jobs = [{"id": 1, "name": "Weekly sync", "state": "active", "stage": "x", "progress": 0.4, "when": "", "buttons": []}]
    def overlay_status(self): return {"jobs": self.status_jobs, "canRecord": True}
    def overlay_status_action(self, act, job_id, arg=None): self.calls.append(("status", act, job_id)); self.status_args = getattr(self, "status_args", []) + [arg]
    list_docs, list_shots, list_files = [], [], {}
    def overlay_docs(self): return {"docs": self.list_docs, "shots": self.list_shots, "paused": False, "addKey": "⌃⌥D", "shotKey": "⌃⌥S"}
    def overlay_docs_action(self, act, doc_id=None): self.calls.append(("docs", act, doc_id))
    def overlay_docs_file(self, tab, item_id): return self.list_files.get((tab, item_id))
    def overlay_notes_info(self): return {"timeKey": "<cmd>+t", "timeLabel": "⌘T"}
    def overlay_notes_save(self, text): self.calls.append(("notes", text)); return None


def pump(seconds=0.4):
    """Let the windows run for a fixed time: only where the test looks at a moment *during* an animation."""
    NSRunLoop.mainRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))


def pump_until(condition, timeout=5.0, what="the condition"):
    """Let the windows run until `condition()` is true (an animation ended, JavaScript answered); fail after `timeout`."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout} s waiting for {what}")
        pump(0.02)


@GUI_TIER
class Popups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        NSApplication.sharedApplication()

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        original = config.settings_dir
        config.settings_dir = lambda: tmp  # the bar remembers where it sits: never touch the real settings folder
        self.addCleanup(setattr, config, "settings_dir", original)
        self.host = Host()
        self.bar = Bar(self.host)
        self.bar.show()
        pump(0.8)
        self.bar.update({"recording": True, "elapsed": 5, "paused": False, "busy": 1})
        self.bar.items = [(n, 10.0, 40.0 + 50 * k, 44.0, 44.0) for k, n in enumerate(["rec", "shot", "notes", "doclist", "mic", "sys", "more"])]
        self.addCleanup(self.bar.hide)

    def wanted(self):
        return {k for k, p in self.bar.popups.items() if p.wanted}

    def test_opening_a_popup_closes_the_others(self):
        bar = self.bar
        bar.menu.toggle({"top": 340, "bottom": 384})
        self.assertEqual(self.wanted(), {"menu"})
        bar.menu.close()
        bar.status.open()
        bar.docs.open()  # the lists and the notes close the processing panel
        self.assertEqual(self.wanted(), {"docs"})
        bar.notes.open()
        self.assertEqual(self.wanted(), {"notes"})
        bar.close_popups()
        self.assertEqual(self.wanted(), set())

    def test_the_menu_closes_the_panels_and_a_click_reaches_the_host(self):
        bar = self.bar
        bar.status.open()
        bar.docs.open()
        bar.menu.toggle({"top": 340, "bottom": 384})
        self.assertEqual(self.wanted(), {"menu"})
        bar.menu.on_message({"op": "menu_click", "id": "settings"})
        self.assertEqual(self.wanted(), set())
        self.assertIn(("menu", "settings"), self.host.calls)

    def test_status_buttons_and_the_pause_bar_reach_the_host(self):
        bar = self.bar
        bar.status.on_message({"op": "status_pause", "id": 1})
        bar.ctl.open(40, 84)
        self.assertTrue(bar.ctl.wanted)
        bar.ctl.on_message({"op": "ctl_cancel"})
        self.assertFalse(bar.ctl.wanted)
        self.assertEqual(self.host.calls, [("status", "pause", 1), ("action", "cancel_rec")])

    def test_toasts_take_turns_between_two_panels(self):
        toasts = self.bar.toasts
        toasts.show([("Mic", "AirPods")], 5)
        first = toasts.cur
        toasts.show([("System", "Speakers")], 5)
        self.assertNotEqual(first, toasts.cur)
        self.assertTrue(toasts.slots[toasts.cur].wanted)
        toasts.hide()
        self.assertFalse(any(s.wanted for s in toasts.slots))

    def test_the_bar_is_rebuilt_when_it_leaves_the_screenshots(self):
        bar = self.bar
        bar.set_capturable(True)
        before = bar.surface
        bar.set_capturable(False)
        self.assertIsNot(bar.surface, before)  # new panels: macOS does not take back "visible to captures"
        self.assertTrue(bar.visible)
        bar.menu.toggle({"top": 340, "bottom": 384})
        self.assertTrue(bar.menu.wanted)

    def test_a_hidden_bar_closes_its_popups_and_comes_back(self):
        bar = self.bar
        bar.docs.open()
        bar.set_hidden(True)
        self.assertEqual(self.wanted(), set())
        self.assertTrue(bar.hidden)
        bar.set_hidden(False)
        self.assertFalse(bar.hidden)

    def widths_while(self, seconds, step=0.02):
        seen, end = [], seconds
        while end > 0:
            pump(step)
            end -= step
            seen.append(round(self.bar.frame().size.width))
        return seen

    def test_hiding_slides_a_stand_in_and_leaves_the_tab_flush_with_the_edge_and_showing_does_the_reverse(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        edge = bar.visible_frame().origin.x + bar.visible_frame().size.width
        full = (round(bar.frame().size.width), round(bar.frame().size.height))
        bar.set_hidden(True)
        slide = bar._morph
        pump(0.25)
        self.assertTrue(slide.moving)
        self.assertEqual(bar.surface.panel.alphaValue(), 0.0)  # the real bar waits, invisible, where the movement ends
        self.assertTrue(slide.stage.panel.isVisible())
        self.assertEqual(round(bar.frame().size.width), 42)
        pump_until(lambda: bar._morph is None, what="the movement to end")
        self.assertIsNone(bar._morph)
        self.assertIsNone(slide.stage)
        self.assertEqual(bar.surface.panel.alphaValue(), 1.0)
        self.assertAlmostEqual(bar.frame().origin.x + bar.frame().size.width, edge, delta=1)  # flush with the edge
        self.assertLess(bar.frame().size.height, full[1])
        bar.set_hidden(False)
        pump_until(lambda: bar._morph is None, what="the movement to end")
        self.assertEqual((round(bar.frame().size.width), round(bar.frame().size.height)), full)
        self.assertAlmostEqual(bar.frame().origin.x + bar.frame().size.width, edge - 24, delta=1)  # back at its margin

    def test_with_reduce_motion_the_bar_jumps(self):
        bar = self.bar
        bar._reduce_motion = lambda: True
        bar.set_hidden(True)
        seen = self.widths_while(0.5)
        self.assertEqual(seen[-1], 42)
        self.assertLessEqual(set(seen), {64, 42})  # the bar or the tab: nothing in between
        self.assertIsNone(bar._morph)

    def test_clicking_again_while_it_slides_turns_it_around(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        full = round(bar.frame().size.width)
        for wait in (0.0, 0.25):  # before it has started to move, and halfway
            bar.set_hidden(True)
            pump(wait)
            bar.set_hidden(False)
            seen = self.widths_while(1.0)
            self.assertEqual(seen[-1], full)
            self.assertFalse(bar.hidden)
            self.assertIsNone(bar._morph)
            self.assertEqual(bar.surface.panel.alphaValue(), 1.0)

    def test_hiding_the_whole_bar_or_asking_for_the_final_size_ends_a_slide(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        interval = sys.getswitchinterval()
        for end in (bar.hide, lambda: bar.set_hidden(True, animate=False)):
            bar.show()
            bar.set_hidden(False, animate=False)
            pump(0.2)
            bar.set_hidden(True)
            pump(0.01)
            end()
            self.assertIsNone(bar._morph)
            self.assertEqual(bar.surface.panel.alphaValue(), 1.0)
            self.assertEqual(sys.getswitchinterval(), interval)

    def drag(self, dx, dy):
        self.bar._drag({"phase": "start"})
        self.bar._drag({"phase": "move", "dx": dx, "dy": dy})
        released = self.bar.frame().origin.x
        self.bar._drag({"phase": "end"})
        return released

    def test_letting_go_of_a_drag_glides_to_the_nearer_edge(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        v = bar.visible_frame()
        for hidden, margin in ((False, 24), (True, 0)):
            bar.side = "right"
            bar.set_hidden(hidden, animate=False)
            pump(0.4)
            bar._place()
            released = self.drag(-v.size.width * 0.7, 20)  # most of the way across: the left edge is nearer
            glide = bar._morph
            pump(0.15)
            self.assertTrue(glide.moving)
            self.assertEqual((bar.side, bar.surface.panel.alphaValue()), ("left", 0.0))
            self.assertNotAlmostEqual(released, v.origin.x + margin, delta=50)
            pump_until(lambda: bar._morph is None, what="the movement to end")
            self.assertEqual(bar.surface.panel.alphaValue(), 1.0)
            self.assertAlmostEqual(bar.frame().origin.x, v.origin.x + margin, delta=1)

    def test_hiding_during_a_glide_lets_it_arrive_first(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        self.drag(-200, 0)
        glide = bar._morph
        pump(0.1)
        bar.set_hidden(True)
        self.assertTrue(glide.done)
        pump_until(lambda: bar._morph is None, what="the movement to end")
        self.assertTrue(bar.hidden)
        self.assertIsNone(bar._morph)
        self.assertEqual(round(bar.frame().size.width), 42)

    def test_with_reduce_motion_a_dropped_bar_jumps_to_the_edge(self):
        bar = self.bar
        bar._reduce_motion = lambda: True
        self.drag(-200, 0)
        self.assertIsNone(bar._morph)
        v = bar.visible_frame()
        self.assertAlmostEqual(bar.frame().origin.x + bar.frame().size.width, v.origin.x + v.size.width - 24, delta=1)

    def test_quitting_the_bar_leaves_the_screen_and_then_says_so_once(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        for hidden in (False, True):
            bar.show()
            bar.set_hidden(hidden, animate=False)
            pump(0.4)
            done = []
            if not hidden:
                bar.docs.open()  # (a list cannot be open beside the tab)
            bar.leave(lambda: done.append(True))
            self.assertEqual(self.wanted(), set())
            pump(0.15)
            bar.set_hidden(not hidden)  # too late to change anything
            self.assertEqual(done, [])
            pump_until(lambda: done, what="the bar to leave")
            self.assertEqual(bar.hidden, hidden)  # as you left it: closing up into the tab was not hiding it
            self.assertEqual(done, [True])
            self.assertFalse(bar.visible)
            self.assertIsNone(bar._morph)

    def opening(self, hidden):
        """A new bar, as the app makes one when it opens."""
        self.bar.hidden = hidden
        self.bar.save()
        self.bar.hide()
        bar = Bar(self.host)
        self.addCleanup(bar.hide)
        bar._reduce_motion = lambda: False
        bar.enter()
        bar.update({"recording": False})
        return bar

    def test_opening_the_bar_comes_onto_the_screen_as_it_was_left(self):
        for hidden, width in ((False, 64), (True, 42)):
            bar = self.opening(hidden)
            self.assertEqual(bar.surface.panel.alphaValue(), 0.0)  # not before it can move
            with self.assertNoLogs("meeting_transcriber.bar.morph", "WARNING"):
                pump_until(lambda: bar._morph is None, what="the bar to come in")
            self.assertEqual((bar.visible, bar.hidden, round(bar.frame().size.width)), (True, hidden, width))
            self.assertEqual(bar.surface.panel.alphaValue(), 1.0)
            bar.hide()

    def test_hiding_or_quitting_while_it_comes_in_is_not_lost(self):
        bar = self.opening(False)
        bar.set_hidden(True, animate=False)
        pump_until(lambda: bar._morph is None, what="the entrance to end")
        self.assertEqual((bar.hidden, bar._morph, bar.surface.panel.alphaValue()), (True, None, 1.0))
        bar = self.opening(False)
        done = []
        bar.leave(lambda: done.append(True))
        pump_until(lambda: done, what="the bar to leave")
        self.assertEqual((done, bar.visible), ([True], False))

    def test_with_reduce_motion_the_bar_just_opens(self):
        self.bar.hide()
        self.bar._reduce_motion = lambda: True
        self.bar.enter()
        self.assertEqual((self.bar.visible, self.bar._morph), (True, None))

    def test_leaving_with_nothing_to_watch_is_done_at_once(self):
        bar = self.bar
        done = []
        bar._reduce_motion = lambda: True
        bar.leave(lambda: done.append("still"))
        bar._reduce_motion = lambda: False
        bar.leave(lambda: done.append("gone already"))
        self.assertEqual(done, ["still", "gone already"])
        self.assertFalse(bar.visible)

    def test_showing_without_animation_is_immediate_for_the_panels_that_need_the_bar(self):
        bar = self.bar
        bar._reduce_motion = lambda: False
        bar.set_hidden(True, animate=False)
        pump(0.3)
        bar.set_hidden(False, animate=False)
        pump(0.3)
        self.assertEqual(round(bar.frame().size.width), 64)
        self.assertIsNone(bar._morph)

    def test_a_meeting_title_tip_is_as_wide_as_its_text_whatever_the_tip_before_it_was(self):
        tip = self.bar.tip
        tip.show_under((100, 300, "left", 400), "Mute")  # a short tip first: the window is narrow
        pump(0.4)
        tip.show_under((100, 300, "left", 400), "Quarterly planning with the finance and legal teams", "Thu, Oct 29, 2026 · 16:20")
        pump(0.4)
        out = []
        tip.surface.web.evaluateJavaScript_completionHandler_("document.querySelector('.tip').getBoundingClientRect().height", lambda r, e: out.append(r))
        pump_until(lambda: out, what="JavaScript to answer")
        self.assertLess(out[0], 80)  # two lines of title and one of date, not a tall narrow column

    def evaluate(self, js):
        out = []
        self.bar.status.surface.web.evaluateJavaScript_completionHandler_(js, lambda r, e: out.append(r if e is None else str(e)))
        pump_until(lambda: out, what="JavaScript to answer")
        return out[0] if out else None

    def open_block(self, **extra):
        samples = [{"start": 80.0 + 19 * k, "at": f"01:{20 + 19 * k - (60 if 20 + 19 * k >= 60 else 0):02d}", "clear": k != 1, "text": f"Sample line number {k}"} for k in range(3)]
        return {"order": "clear", "pos": 0, "count": 3, "total": 200.0, "before": 0, "after": 0, "lead": 0.0, "tail": 0.0, "through": False, "listOpen": False, "secs": 6.0,
                "now": {"text": "Can I add something on the vendor side?", "at": "01:20", "clear": True, "len": 6.0}, "samples": samples, "peaks": [0.2 + 0.02 * k for k in range(31)], "at": None, **extra}

    def finished_meeting(self, open_block=None, **extra):
        rows = [{"label": "Others 1", "name": "Budi", "by": "claude", "evidence": "Budi here", "at": "00:06", "lines": 2, "count": 3, "playing": False, "paused": False},
                {"label": "Others 2", "name": None, "by": None, "evidence": None, "lines": 1, "count": 3, "playing": False, "paused": False}]
        if open_block is not None:
            rows[1]["open"] = open_block
        job = {"id": 1, "name": "Weekly sync", "state": "done", "stage": "done", "progress": 1.0, "when": "", "finished": 0, "mode": "full", "out": "/x", "folder": "/x",
               "error": "", "steps": [], "speakers": rows, "speakersStale": False, "speakersChecked": True, "canPlay": True, "canName": True, **extra}
        self.host.status_jobs = [job]
        self.bar.status.open()
        pump(0.3)

    def test_a_job_button_sends_the_state_the_panel_showed(self):
        steps = [{"key": "transcribe", "label": "Transcribing", "state": "now", "sub": "", "children": []}]
        self.host.status_jobs = [{"id": 1, "name": "Weekly sync", "state": "active", "stage": "transcribing", "progress": 0.4, "when": "",
                                  "finished": 0, "mode": "full", "out": None, "folder": "/x", "error": "", "stopping": "", "steps": steps}]
        self.bar.status.open()
        pump(0.3)
        self.evaluate("document.querySelector('[data-act=\"cancel\"][data-job=\"1\"]').click()")
        pump_until(lambda: ("status", "cancel", 1) in self.host.calls, what="the Cancel click to arrive")
        self.assertEqual(self.host.status_args[-1], "active")  # (Python ignores it if the job has moved on: see bar_presenter)

    def test_a_finished_meeting_lists_its_speakers_and_the_buttons_reach_the_app(self):
        self.finished_meeting()
        self.assertEqual(self.evaluate("document.querySelector('.sph .r').textContent"), "1/2 named")
        self.assertFalse(self.evaluate("!!document.querySelector('.srow')"))  # collapsed to begin with
        self.evaluate("document.querySelector('.sph').click()")
        text = self.evaluate("document.querySelector('.spw').innerText")
        self.assertIn("Budi", text)
        self.assertIn("Who is this?", text)
        for selector, act in ((".nm.ask", "rename"), (".sp.pl", "play"), (".sp.cv", "open")):
            self.evaluate(f"document.querySelector('{selector}').click()")
        self.assertEqual([c[1] for c in self.host.calls if c[0] == "status"], ["rename", "play", "open"])
        self.assertEqual(self.host.status_args[:3], ["Others 2", "Others 1", "Others 1"])

    def test_clicking_anywhere_on_a_row_opens_the_person_but_the_name_still_renames(self):
        self.finished_meeting()
        self.evaluate("document.querySelector('.sph').click()")
        self.evaluate("document.querySelectorAll('.srow')[1].querySelector('.sl').click()")
        self.assertEqual(self.host.calls[-1][1], "open")
        self.assertEqual(self.host.status_args[-1], "Others 2")
        self.evaluate("document.querySelectorAll('.srow')[1].querySelector('.nm').click()")
        self.assertEqual(self.host.calls[-1][1], "rename")

    def test_hiding_the_panel_and_switching_tabs_tell_the_app_to_stop_the_sound(self):
        self.finished_meeting()
        self.host.calls.clear()
        self.bar.status.close()
        self.assertIn(("status", "stopsound", None), self.host.calls)

    def test_an_open_person_shows_the_sample_with_its_player_and_where_it_is_in_the_meeting(self):
        self.finished_meeting(self.open_block())
        self.evaluate("document.querySelector('.sph').click()")
        text = self.evaluate("document.querySelector('.lis').innerText")
        for part in ("Sample 1/3", "Clearest", "Can I add something on the vendor side?", "6.0s · only this voice", "All (3)", "Name…"):
            self.assertIn(part, text)
        self.assertEqual(self.evaluate("document.querySelectorAll('.lis .wv .bs:first-child i').length"), 135)
        self.assertEqual(self.evaluate("document.querySelectorAll('.lis .map i').length"), 3)
        self.assertEqual(self.evaluate("document.querySelector('.lis .mapl').textContent"), "00:006.0s · only this voice03:20")  # the times of the meeting above the strip
        self.assertEqual(self.evaluate("document.querySelector('.lis .mapn').textContent"), "01:20")  # where this sample starts, under it
        self.assertEqual(self.evaluate("document.querySelectorAll('.lis .map i.o').length"), 1)  # the amber one: someone else talks too
        self.assertEqual(self.evaluate("document.querySelectorAll('.lst').length"), 0)  # the list of all samples is folded away
        self.assertTrue(self.evaluate("document.querySelector('.lis .nav .ib2').classList.contains('off')"))  # nothing before the first sample

    def test_a_line_longer_than_two_lines_is_cut_with_show_more_and_the_choice_is_kept(self):
        long = "A fairly long sentence that goes on and on about the vendor contract and the budget. " * 6
        block = self.open_block()
        block["now"] = {**block["now"], "text": long}
        self.finished_meeting(block)
        self.evaluate("document.querySelector('.sph').click()")
        self.assertTrue(self.evaluate("document.querySelector('.lis .quote').classList.contains('clamp')"))
        self.assertEqual(self.evaluate("document.querySelector('.lis .qm').textContent"), "…Show More")
        self.evaluate("document.querySelector('.lis .qm').click()")
        pump(0.2)
        self.assertFalse(self.evaluate("document.querySelector('.lis .quote').classList.contains('clamp')"))
        self.assertEqual(self.evaluate("document.querySelector('.lis .qm').textContent"), "Show Less")
        self.host.status_jobs[0]["speakers"][1]["open"]["pos"] = 1  # another sample: still open
        self.bar.status.render_tabs()
        pump(0.3)
        self.assertFalse(self.evaluate("document.querySelector('.lis .quote').classList.contains('clamp')"))

    def test_a_short_line_has_no_show_more(self):
        self.finished_meeting(self.open_block())
        self.evaluate("document.querySelector('.sph').click()")
        self.assertFalse(self.evaluate("!!document.querySelector('.lis .qm')"))
        self.assertEqual(self.evaluate("getComputedStyle(document.querySelector('.lis .quote')).webkitMaskImage"), "none")  # nothing fades out: the whole line is shown

    def test_the_list_scrolls_to_show_the_current_sample_when_it_changes(self):
        many = [{"start": 10.0 * k, "at": f"00:{k:02d}", "clear": True, "text": f"Sample line number {k}"} for k in range(40)]
        block = self.open_block(listOpen=True, count=40, samples=many, pos=0)
        self.finished_meeting(block)
        self.evaluate("document.querySelector('.sph').click()")
        self.assertEqual(self.evaluate("document.querySelector('.lst').scrollTop"), 0)
        self.finished_meeting(self.open_block(listOpen=True, count=40, samples=many, pos=30))
        pump(0.3)
        inside = "(() => { const l = document.querySelector('.lst'), c = l.querySelector('.cur'); return c.offsetTop >= l.scrollTop && c.offsetTop + c.offsetHeight <= l.scrollTop + l.clientHeight; })()"
        self.assertTrue(self.evaluate(inside))
        self.assertGreater(self.evaluate("document.querySelector('.lst').scrollTop"), 0)

    def test_the_marker_shows_only_while_the_sample_plays(self):
        self.finished_meeting(self.open_block())
        self.evaluate("document.querySelector('.sph').click()")
        self.assertEqual(self.evaluate("getComputedStyle(document.querySelector('.lis .wv .ph')).opacity"), "0")
        self.evaluate("window.__prog(1.0, 6.0, 'Others 2')")
        self.assertEqual(self.evaluate("document.querySelector('.lis .wv').classList.contains('live')"), True)

    def test_the_player_buttons_reach_the_app_with_the_person_and_a_value(self):
        self.finished_meeting(self.open_block(listOpen=True))
        self.evaluate("document.querySelector('.sph').click()")
        for selector in ('.lis .nav .ib2:last-of-type', '.lis .pb', '.lis .cp', '.lis .lh', '.lis .rl:nth-child(2)', '.lis .b'):
            self.evaluate(f"document.querySelector('{selector}').click()")
        sent = [(c[1]) for c in self.host.calls if c[0] == "status"]
        self.assertEqual(sent, ["next", "play", "more", "list", "pick", "rename"])
        self.assertEqual(self.host.status_args[-2], "Others 2\t1")  # the second sample of the list
        self.assertEqual(self.host.status_args[2], "Others 2\tbefore")

    def test_the_order_menu_opens_in_the_page_and_chooses_the_order(self):
        self.finished_meeting(self.open_block())
        self.evaluate("document.querySelector('.sph').click()")
        self.evaluate("document.querySelector('.lis .srt').click()")
        self.assertIn("Chronological", self.evaluate("document.querySelector('.lis .menu').innerText"))
        self.evaluate("document.querySelector('.lis .mi[data-v=time]').click()")
        self.assertEqual(self.host.calls[-1][1], "order")
        self.assertEqual(self.host.status_args[-1], "Others 2\ttime")
        self.assertFalse(self.evaluate("!!document.querySelector('.lis .menu')"))

    def test_progress_moves_the_waveform_and_the_time_without_drawing_the_panel_again(self):
        self.finished_meeting(self.open_block(), canPlay=True)
        self.evaluate("document.querySelector('.sph').click()")
        self.evaluate("window.__prog(3, 6, 'Others 2')")
        self.assertEqual(self.evaluate("document.querySelector('.lis .ab').textContent"), "3.0 / 6.0s · only this voice")
        self.assertEqual(self.evaluate("document.querySelector('.lis .wv .bs.bl').style.clipPath"), "inset(0px 50% 0px 0px)")  # cut at the marker, half way
        self.assertEqual(self.evaluate("document.querySelector('.lis .wv .ph').style.left"), "50%")
        self.finished_meeting(self.open_block(at=1.5))  # the once-a-second push with an older position: the marker stays where the reports put it
        pump(0.3)
        self.assertEqual(self.evaluate("document.querySelector('.lis .wv .ph').style.left"), "50%")

    def test_a_redraw_while_it_plays_keeps_the_marker_where_the_sound_is(self):
        long = "A fairly long sentence that goes on and on about the vendor contract and the budget. " * 6
        block = self.open_block()
        block["now"] = {**block["now"], "text": long}
        self.finished_meeting(block, canPlay=True)
        self.evaluate("document.querySelector('.sph').click()")
        self.evaluate("window.__prog(4.5, 6, 'Others 2')")  # the app has not sent a new spec: only progress reports came in
        self.evaluate("document.querySelector('.lis .qbox').click()")  # Show More redraws the whole panel
        pump(0.3)
        self.assertEqual(self.evaluate("document.querySelector('.lis .wv .ph').style.left"), "75%")
        self.assertEqual(self.evaluate("document.querySelector('.lis .wv .bs.bl').style.clipPath"), "inset(0px 25% 0px 0px)")

    def test_a_push_that_only_moves_the_playing_position_does_not_draw_the_panel_again(self):
        self.finished_meeting(self.open_block(at=1.0), canPlay=True)
        self.evaluate("document.querySelector('.sph').click()")
        pump(0.5)
        self.evaluate("document.querySelector('.lis .pb').dataset.mark = 'same'")
        self.host.status_jobs[0]["speakers"][1]["open"]["at"] = 2.0  # the once-a-second push: the sound has moved on
        self.bar.status.render_tabs()
        pump(0.3)
        self.assertEqual(self.evaluate("document.querySelector('.lis .pb').dataset.mark"), "same")  # the same elements: nothing flickered

    def test_a_deleted_recording_dims_the_player_and_a_single_sample_has_no_navigation(self):
        self.finished_meeting(self.open_block(count=1, samples=self.open_block()["samples"][:1]), canPlay=False)
        self.evaluate("document.querySelector('.sph').click()")
        self.assertTrue(self.evaluate("document.querySelector('.lis .pb').classList.contains('off')"))
        self.assertEqual(self.evaluate("document.querySelectorAll('.lis .map i').length"), 1)  # the meeting strip is there too, with the one sample on it
        self.assertEqual(self.evaluate("document.querySelector('.lis .mapl').textContent"), "00:006.0s · only this voice03:20")
        self.assertFalse(self.evaluate("document.querySelector('.lis .map').classList.contains('sp')"))  # but nothing to pick on it
        self.assertFalse(self.evaluate("!!document.querySelector('.lis .lh')"))
        self.assertFalse(self.evaluate("!!document.querySelector('.lis .cp')"))  # no 3 s chips without a recording, only the dimmed play button

    def test_a_stale_summary_offers_to_be_updated_and_a_deleted_recording_dims_the_play_button(self):
        self.finished_meeting(speakersStale=True, canPlay=False)
        self.evaluate("document.querySelector('.sph').click()")
        self.assertIn("Update summary", self.evaluate("document.querySelector('.spw').innerText"))
        self.assertTrue(self.evaluate("document.querySelector('.sp.pl').classList.contains('off')"))
        self.evaluate("document.querySelector('[data-act=resummarize]').click()")
        self.assertEqual(self.host.calls[-1][1], "resummarize")

    def test_a_meeting_without_other_speakers_shows_no_speakers_section(self):
        self.finished_meeting(speakers=[])
        self.assertFalse(self.evaluate("!!document.querySelector('.spw')"))

    def open_menu_with_two_submenus(self):
        self.host.menu_items = [
            {"id": "style", "label": "Summary style", "sub": [{"id": "style:default", "label": "default", "checked": True}, {"id": "style:short", "label": "short", "checked": False}]},
            {"id": "process", "label": "Process a meeting", "sub": [{"id": "transcribe", "label": "Transcribe a meeting…"}, {"id": "speakers", "label": "Name speakers in a meeting…"}, {"id": "summarize", "label": "Summarize a meeting…"}]},
            {"divider": True},
            {"id": "settings", "label": "Settings…"},
        ]
        self.bar.menu.toggle({"top": 340, "bottom": 384})
        pump(0.4)

    def menu_js(self, js):
        out = []
        self.bar.menu.surface.web.evaluateJavaScript_completionHandler_(js, lambda r, e: out.append(r if e is None else str(e)))
        pump(0.25)
        return out[0] if out else None

    def test_the_menu_can_have_two_submenus_each_level_with_its_own_row(self):
        self.open_menu_with_two_submenus()
        self.assertEqual(self.menu_js("document.querySelectorAll('.row[data-sub]').length"), 2)
        self.assertEqual(self.menu_js("document.querySelectorAll('.sub').length"), 2)
        tops = self.menu_js("Array.from(document.querySelectorAll('.sub')).map(c => Math.round(c.getBoundingClientRect().top)).join(',')").split(",")
        rows = self.menu_js("Array.from(document.querySelectorAll('.row[data-sub]')).map(r => Math.round(r.getBoundingClientRect().top)).join(',')").split(",")
        self.assertEqual(int(tops[1]) - int(tops[0]), int(rows[1]) - int(rows[0]))  # the second sits as far below the first as its row does
        self.assertGreater(int(rows[1]) - int(rows[0]), 20)

    def test_hovering_a_row_opens_its_submenu_and_only_that_one(self):
        self.open_menu_with_two_submenus()
        shown = "Array.from(document.querySelectorAll('.sub')).map(c => c.classList.contains('on') ? 1 : 0).join('')"
        self.assertEqual(self.menu_js(shown), "00")
        self.menu_js("window.__setHoverRow(Number(document.querySelector('.row[data-sub=\"2\"]').dataset.hi))")
        self.assertEqual(self.menu_js(shown), "01")
        self.menu_js("window.__setHoverRow(Number(document.querySelector('.row[data-sub=\"1\"]').dataset.hi))")
        self.assertEqual(self.menu_js(shown), "10")
        self.menu_js("window.__setHoverRow(Number(document.querySelector('.menu .row[data-id=\"settings\"]').dataset.hi))")
        self.assertEqual(self.menu_js(shown), "00")  # another row of the menu closes it

    def test_a_row_of_a_submenu_reaches_the_app_and_the_style_still_shows_its_tick(self):
        self.open_menu_with_two_submenus()
        self.assertEqual(self.menu_js("document.querySelector('.sub[data-subid=\"1\"] .k').textContent"), "✓")
        self.assertEqual(self.menu_js("document.querySelectorAll('.sub[data-subid=\"2\"] .k').length"), 0)  # no ticks in the other one
        self.menu_js("document.querySelector('.row[data-id=\"speakers\"]').click()")
        self.assertIn(("menu", "speakers"), self.host.calls)

    def open_list(self, **kwargs):
        note = Path(tempfile.mkdtemp()) / "Agenda.txt"
        note.write_text("agenda")
        self.host.list_docs = [{"id": "d1", "name": "Agenda.txt", "kind": "txt", "meta": "Text · added 00:05", "status": {"k": "ok", "text": "Ready"}, "pct": 1}]
        self.host.list_shots = [{"id": f"shot_{n:05d}.jpg", "name": f"Screenshot {n}", "meta": "590 × 320", "src": ""} for n in range(1, 13)]
        self.host.list_files = {("docs", "d1"): note}
        self.bar.docs.open(**kwargs)
        pump(0.5)

    def list_js(self, js):
        out = []
        self.bar.docs.surface.web.evaluateJavaScript_completionHandler_(js, lambda r, e: out.append(r if e is None else str(e)))
        pump(0.25)
        return out[0] if out else None

    def test_the_list_has_a_tab_for_screenshots_and_remembers_it(self):
        self.open_list()
        self.assertEqual(self.list_js("Array.from(document.querySelectorAll('.dtab')).map(t => t.innerText.replace(/\\s+/g, ' ')).join('|')"), "Documents 1|Screenshots 12")
        self.list_js("document.querySelector('.dtab[data-id=shots]').click()")
        pump(0.3)
        self.assertEqual(self.list_js("document.querySelectorAll('.dr.s').length"), 12)
        self.list_js("document.querySelector('.dfoot .b').click()")
        self.list_js("document.querySelector('.dr .tr').click()")  # the bin deletes: it must not open the preview too
        self.assertEqual([c[1:] for c in self.host.calls if c[0] == "docs"], [("shot", None), ("delete_shot", "shot_00001.jpg")])
        self.assertIsNone(self.bar.docs.preview.key)
        self.bar.docs.close()
        self.bar.docs.open()
        self.assertEqual(self.bar.docs.tab, "shots")

    def test_a_new_screenshot_is_marked_and_scrolled_into_view(self):
        self.open_list(tab="shots", reveal="shot_00012.jpg")
        self.assertIn("just now", self.list_js("document.querySelector('.dr.new .dd').textContent"))
        self.assertTrue(self.list_js("(() => { const r = document.querySelector('.dr.new').getBoundingClientRect(), b = document.querySelector('.rows').getBoundingClientRect();"
                                     " return document.querySelector('.rows').scrollTop > 0 && r.bottom <= b.bottom + 1; })()"))

    def test_clicking_a_row_opens_its_preview_and_clicking_it_again_closes_it(self):
        self.open_list(tab="docs")
        self.addCleanup(self.bar.docs.preview.close)
        self.list_js("document.querySelector('.dr .dn').click()")
        preview = self.bar.docs.preview
        self.assertEqual(preview.key, ("docs", "d1"))
        self.assertEqual(preview.panel.title(), "Agenda.txt")
        self.assertEqual(preview.panel.sharingType(), 0)  # out of screenshots and screen shares, like the bar
        self.assertTrue(self.list_js("document.querySelector('.dr').classList.contains('shown')"))
        self.list_js("document.querySelector('.dr .dn').click()")
        self.assertIsNone(preview.key)

    def test_thumbnails_keep_their_shape_and_sit_in_the_middle_of_one_slot(self):
        def picture(w, h):
            buf = io.BytesIO()
            Image.new("RGB", (w, h), "white").save(buf, "JPEG")
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

        self.open_list()
        self.host.list_shots = [{"id": str(i), "name": "s", "meta": "", "src": picture(*size)} for i, size in enumerate([(192, 108), (54, 108), (216, 24)])]
        self.bar.docs.on_message({"op": "docs_tab", "id": "shots"})
        pump(0.5)
        boxes = json.loads(self.list_js("JSON.stringify(Array.from(document.querySelectorAll('.thumb')).map(t => { const s = t.getBoundingClientRect(), i = t.querySelector('img').getBoundingClientRect();"
                                        " return [s.width, i.width, i.height, (i.left - s.left) - (s.right - i.right)]; }))"))
        for (slot, w, h, off), ratio in zip(boxes, (192 / 108, 54 / 108, 216 / 24)):
            self.assertEqual(slot, 72)
            self.assertAlmostEqual(w / h, ratio, delta=0.1 * ratio)
            self.assertAlmostEqual(off, 0, delta=1)
        self.assertAlmostEqual(boxes[0][2], 34, delta=0.5)  # full height inside the 1 px border

    def test_the_preview_window_takes_the_shape_of_each_file(self):
        folder = Path(tempfile.mkdtemp())
        for name, size in (("wide.png", (1600, 900)), ("tall.png", (600, 900))):
            Image.new("RGB", size, "white").save(folder / name)
        self.open_list(tab="docs")
        self.host.list_docs = [{**self.host.list_docs[0], "id": n} for n in ("wide.png", "tall.png")]
        self.host.list_files = {("docs", n): folder / n for n in ("wide.png", "tall.png")}
        preview = self.bar.docs.preview
        self.addCleanup(preview.close)
        edges = []
        for name, ratio in (("wide.png", 16 / 9), ("tall.png", 2 / 3), ("wide.png", 16 / 9)):
            self.bar.docs.on_message({"op": "docs_preview", "id": name})
            pump(0.3)
            self.assertEqual(preview.key, ("docs", name))
            size = preview.view.frame().size
            self.assertAlmostEqual(size.width / size.height, ratio, delta=0.02)
            frame = preview.panel.frame()
            edges.append((round(frame.origin.x + frame.size.width), round(frame.origin.y)))
        if self.bar.side == "right":
            self.assertEqual({x for x, _ in edges}, {edges[0][0]})  # switching keeps the edge next to the list
        self.assertEqual(edges[2], edges[0])  # a tall file may sit lower to fit; the next one goes back

    def test_a_picture_or_a_text_file_can_be_zoomed_and_given_any_shape(self):
        folder = Path(tempfile.mkdtemp())
        Image.new("RGB", (1600, 900), "white").save(folder / "wide.png")
        (folder / "notes.txt").write_text("line\n" * 200)
        self.open_list(tab="docs")
        self.host.list_docs = [{**self.host.list_docs[0], "id": n} for n in ("wide.png", "notes.txt")]
        self.host.list_files = {("docs", n): folder / n for n in ("wide.png", "notes.txt")}
        preview = self.bar.docs.preview
        self.addCleanup(preview.close)
        for name in ("wide.png", "notes.txt"):
            self.bar.docs.on_message({"op": "docs_preview", "id": name})
            pump(0.3)
            self.assertTrue(preview.zoomable)
            self.assertFalse(preview.zoom_buttons[0].isHidden())
            before = preview.scroll.magnification()
            preview.zoom(1.25)
            self.assertAlmostEqual(preview.scroll.magnification(), before * 1.25, delta=0.001)
            preview.zoom(1 / 1.25 / 1.25)
            self.assertLess(preview.scroll.magnification(), before)
            preview.zoom(None)  # back to where it began
            self.assertAlmostEqual(preview.scroll.magnification(), before, delta=0.001)
            frame = preview.panel.frame()
            wide = (frame.size.width + 150) / frame.size.height  # a shape of the user's choosing: the window keeps it
            preview.panel.setContentSize_((frame.size.width + 150, frame.size.height - preview.panel.frameRectForContentRect_(((0, 0), (10, 10))).size.height + 10))
            pump(0.2)
            self.assertAlmostEqual(preview.panel.frame().size.width, frame.size.width + 150, delta=1)
            self.assertNotAlmostEqual(preview.panel.frame().size.width / preview.panel.frame().size.height, frame.size.width / frame.size.height, delta=0.02)
        self.bar.docs.on_message({"op": "docs_preview", "id": "wide.png"})
        self.bar.docs.on_message({"op": "docs_preview", "id": "wide.png"})
        self.assertIsNone(preview.key)

    def test_a_page_keeps_its_shape_and_has_no_zoom_buttons_of_ours(self):
        self.open_list(tab="docs")
        folder = Path(tempfile.mkdtemp())
        (folder / "p.pdf").write_bytes(b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF")
        self.host.list_docs = [{**self.host.list_docs[0], "id": "p.pdf"}]
        self.host.list_files = {("docs", "p.pdf"): folder / "p.pdf"}
        preview = self.bar.docs.preview
        self.addCleanup(preview.close)
        self.bar.docs.on_message({"op": "docs_preview", "id": "p.pdf"})
        pump(0.3)
        self.assertFalse(preview.zoomable)
        self.assertTrue(preview.zoom_buttons[0].isHidden())
        preview.zoom(1.25)  # nothing to do, and no harm

    def test_the_preview_goes_with_the_list_and_with_its_row(self):
        self.open_list(tab="docs")
        self.bar.docs.on_message({"op": "docs_preview", "id": "d1"})
        self.host.list_docs = []  # deleted
        self.bar.docs.render_list()
        self.assertIsNone(self.bar.docs.preview.key)
        self.open_list(tab="docs")
        self.bar.docs.on_message({"op": "docs_preview", "id": "d1"})
        self.bar.close_popups()
        self.assertIsNone(self.bar.docs.preview.key)

    def test_the_bar_grows_to_show_how_many_screenshots_and_documents_there_are(self):
        def bar_js(js):
            out = []
            self.bar.surface.web.evaluateJavaScript_completionHandler_(js, lambda r, e: out.append(r if e is None else str(e)))
            pump(0.3)
            return out[0] if out else None

        state = {"recording": True, "elapsed": 5, "paused": False, "busy": 0, "micMuted": False, "sysMuted": False}
        self.bar.update({**state, "docsCount": 0, "docsReady": 0, "shotsCount": 0})
        pump(0.4)
        before = self.bar.frame().size.height
        self.bar.update({**state, "docsCount": 4, "docsReady": 3, "shotsCount": 3})
        pump(0.4)
        self.assertEqual(bar_js("Array.from(document.querySelectorAll('.count')).map(c => c.innerText.trim()).join('|')"), "3|3/4")
        self.assertGreater(self.bar.frame().size.height, before + 15)
        self.assertEqual(bar_js("Array.from(document.querySelectorAll('.bar .btn[data-tip]')).slice(2, 6).map(b => b.id).join(',')"), "notes,shot,docadd,doclist")


if __name__ == "__main__":
    unittest.main()
