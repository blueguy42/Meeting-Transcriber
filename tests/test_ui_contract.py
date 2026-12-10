"""The pages and the app agree on what passes between them (core/ui_contract.py), checked without a window.

Messages: every message a page can post is listed for its surface, and the Python side handles it. Payloads: every field
a page reads from a payload is declared in that payload's type, and what the app builds has exactly the declared fields.
The pages are read as text: a field is found where a page reads it from a name that always holds that payload."""

import ast
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.core import ui_contract as c

PKG = Path(__file__).resolve().parents[1] / "src" / "meeting_transcriber"
WEB = PKG / "web"


def js(name: str) -> str:
    return next(WEB.rglob(name)).read_text(encoding="utf-8")


def ops(text: str) -> set[str]:
    return set(re.findall(r'op: "([a-z_]+)"(?!\s*\+)', text))  # (not "status_" + act: those are read by acts())


def acts(text: str) -> set[str]:
    """The actions a popup page names in its buttons and its helpers that make them."""
    found = set(re.findall(r'data-act="([a-z_]+)"', text))
    found |= set(re.findall(r'\b(?:btn|A|send|bin)\("([a-z_]+)"', text))
    return found


class Messages(unittest.TestCase):
    def test_the_bar_page_posts_only_bar_messages(self):
        self.assertLessEqual(ops(js("overlay.js")), c.BAR)

    def test_every_popup_page_posts_only_its_surface_s_messages(self):
        page = js("page.js")
        self.assertLessEqual(ops(page) - {"menu_click"}, c.POPUP)  # (page.js serves every popup; menu_click is the menu's)
        self.assertIn("menu_click", c.MENU)
        self.assertLessEqual({"status_" + a for a in acts(js("status.js"))} | ops(js("status.js")), c.STATUS)
        self.assertLessEqual({"ctl_" + a for a in acts(js("ctl.js"))}, c.CTL)
        self.assertLessEqual(acts(js("docs.js")), c.DOCS)
        self.assertLessEqual(ops(js("notes.js")), c.NOTES)

    def test_every_listed_panel_action_is_on_the_page(self):
        on_page = acts(js("status.js")) | {o.removeprefix("status_") for o in ops(js("status.js"))}
        self.assertEqual(c.STATUS_ACTS - on_page, set(), "listed but no page posts it")
        self.assertEqual({"ctl_" + a for a in acts(js("ctl.js"))}, c.CTL - c.POPUP)
        self.assertEqual(acts(js("docs.js")), c.DOCS - c.POPUP)

    def test_the_page_and_the_app_agree_on_the_buttons_that_carry_the_shown_state(self):
        listed = re.search(r"const JOB_ACTS = \[([^\]]*)\]", js("status.js")).group(1)
        self.assertEqual(tuple(re.findall(r'"([a-z]+)"', listed)), c.JOB_ACTS)

    def test_the_python_handlers_know_every_message(self):
        """Each message of a surface is handled by name in its handler (or through the contract's own set)."""
        bar = (PKG / "bar" / "bar.py").read_text(encoding="utf-8")
        for op in c.BAR - c.BAR_ACTIONS:
            self.assertIn(f'"{op}"', bar, op)
        for surface, handler in ((c.DOCS, "docs.py"), (c.NOTES, "notes.py"), (c.MENU, "menu.py"), (c.CTL, "stop_menu.py")):
            text = (PKG / "bar" / handler).read_text(encoding="utf-8") + (PKG / "bar" / "popup.py").read_text(encoding="utf-8")
            for op in surface - {"ready"}:  # ("ready" is the surface's own, in bar/surfaces.py)
                with self.subTest(op=op):
                    self.assertIn(f'"{op}"', text)
        self.assertIn("ui_contract.STATUS", (PKG / "bar" / "status.py").read_text(encoding="utf-8"))


# name in a page -> the payload it always holds there
READS = {
    "overlay.js": {"s": c.BarPage, "job": c.BarJob},
    "status.js": {"j": c.StatusJob, "st": c.Step, "r": c.SpeakerRow, "spec": c.StatusPayload},
    "docs.js": {"d": c.DocItem, "spec": c.DocsPayload},
    "menu.js": {"it": c.MenuItem},
}
NOT_FIELDS = {"length", "map", "find", "filter", "some", "slice", "reverse", "join", "forEach", "includes", "indexOf", "toFixed",
              "toString", "classList", "dataset", "style", "querySelector", "querySelectorAll", "textContent", "innerHTML",
              "addEventListener", "getBoundingClientRect", "closest", "offsetTop", "offsetHeight", "offsetWidth", "className",
              "scrollTop", "scrollHeight", "clientHeight"}


class Payloads(unittest.TestCase):
    def test_every_field_a_page_reads_is_declared(self):
        for page, names in READS.items():
            text = js(page)
            for name, payload in names.items():
                read = set(re.findall(rf"(?<![\w.]){name}\.([A-Za-z_]\w*)", text)) - NOT_FIELDS
                with self.subTest(page=page, name=name):
                    self.assertTrue(read, f"{page} no longer reads {name}.*: update READS")
                    self.assertEqual(read - c.keys(payload), set(), f"{page} reads {name}.<field> not declared in {payload.__name__}")

    def test_the_bar_adds_exactly_the_page_s_own_fields(self):
        tree = ast.parse((PKG / "bar" / "bar.py").read_text(encoding="utf-8"))
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "page_state")
        built = next(n for n in ast.walk(fn) if isinstance(n, ast.Dict))
        added = {k.value for k in built.keys if isinstance(k, ast.Constant)}
        self.assertEqual(added, c.keys(c.BarPage) - c.keys(c.BarState))


class WhatTheAppBuilds(unittest.TestCase):
    """The app's own payloads have the declared fields: all required ones, and no others."""

    def setUp(self):
        from meeting_transcriber.app import app as app_module
        from meeting_transcriber.settings import config
        from meeting_transcriber.settings.model import Settings

        self.root = Path(tempfile.mkdtemp())
        cfg = Settings(meetings_dir=self.root)
        for p in (mock.patch.object(config, "ensure_settings"), mock.patch.object(config, "load", return_value=cfg),
                  mock.patch.object(app_module, "Hotkeys"), mock.patch.object(app_module, "every"), mock.patch.object(app_module, "on_main"),
                  mock.patch.object(app_module, "AppHelper"), mock.patch.object(app_module, "permissions"),
                  mock.patch("meeting_transcriber.app.permission_controller.permissions"),
                  mock.patch("meeting_transcriber.app.permission_controller.threading")):
            p.start()
            self.addCleanup(p.stop)
        app_module.permissions.missing.return_value = []
        self.app = app_module.App()

    def conforms(self, payload: dict, kind: type):
        self.assertLessEqual(set(payload), c.keys(kind), f"fields {kind.__name__} does not declare")
        self.assertLessEqual(c.required(kind), set(payload), f"required fields of {kind.__name__} missing")

    def recording(self):
        from meeting_transcriber.meetings import documents
        from meeting_transcriber.meetings.meeting import Meeting

        m = Meeting(self.root / "2026-12-10_1000")
        m.create()
        src = self.root / "agenda.txt"
        src.write_text("Agenda", encoding="utf-8")
        documents.add(m, [src], 0, False)
        rec = mock.Mock(recording=True, meeting=m, paused=False, elapsed=lambda: 3.0, mic_stuck=False, shot_count=0)
        self.app.rec = self.app.presenter.rec = self.app.recording.rec = rec
        return m

    def test_the_bar_state(self):
        m = self.recording()
        job = self.app.jobs.add(m.folder, summarize=True)
        self.app.jobs.begin(job)
        state = self.app.presenter.state()
        self.assertEqual(set(state), c.keys(c.BarState))
        self.conforms(state["job"], c.BarJob)

    def test_the_jobs_and_their_steps(self):
        m = self.recording()
        job = self.app.jobs.add(m.folder, summarize=True, diarize=True, notes=2)
        self.app.jobs.begin(job)
        for j in self.app.presenter.overlay_status()["jobs"]:
            self.conforms(j, c.StatusJob)
            self.assertEqual(set(j) & c.keys(c.Job), c.keys(c.Job))
            for st in j["steps"]:
                self.conforms(st, c.Step)
                for kid in st["children"]:
                    self.conforms(kid, c.StepChild)
        self.assertEqual(set(self.app.presenter.overlay_status()) | {"kind", "side", "maxH"}, c.keys(c.StatusPayload))

    def test_the_documents_list_and_the_menu(self):
        self.recording()
        docs = self.app.presenter.overlay_docs()
        self.assertEqual(set(docs) | {"kind", "side", "maxH", "tab", "reveal", "shown"}, c.keys(c.DocsPayload))
        self.assertTrue(docs["docs"])
        for d in docs["docs"]:
            self.conforms(d, c.DocItem)

        def walk(items):
            for it in items:
                self.assertLessEqual(set(it), c.keys(c.MenuItem), it)
                walk(it.get("sub", []) if isinstance(it.get("sub"), list) else [])

        walk(self.app.presenter.overlay_menu())


if __name__ == "__main__":
    unittest.main()
