"""Word groups (config file, validation, the settings page), the Claude model choice and what needs a restart."""

import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from AppKit import NSApplication
from Foundation import NSDate, NSMakeRect, NSRunLoop
from WebKit import WKWebView, WKWebViewConfiguration

from meeting_transcriber import web
from meeting_transcriber.settings import api, claude_models, config
from meeting_transcriber.settings.model import Settings


GUI_TIER = unittest.skipUnless(os.environ.get("MT_GUI_TESTS") == "1",
                               "drives real windows or WebKit views; set MT_GUI_TESTS=1 to run (needs a logged-in Mac)")


class InAFolder(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(config, "settings_dir", lambda: self.dir)
        p.start()
        self.addCleanup(p.stop)
        config.ensure_settings()
        self.file = self.dir / "config.toml"


class WordGroups(InAFolder):
    def test_a_plain_list_from_before_becomes_one_ticked_group(self):
        self.file.write_text('vocabulary = ["Budi", "Dina"]\n')
        cfg = config.load()
        self.assertEqual(cfg.word_groups, ({"name": "My words", "on": True, "words": ("Budi", "Dina")},))
        self.assertEqual(cfg.vocabulary, ("Budi", "Dina"))

    def test_the_words_in_use_are_those_of_the_ticked_groups_each_once(self):
        s = Settings.from_toml({"word_groups": [{"name": "A", "on": True, "words": ["x", "y"]}, {"name": "B", "on": False, "words": ["z"]},
                                                {"name": "C", "on": True, "words": ["y", "w"]}], "vocabulary": ["old"]})
        self.assertEqual(s.vocabulary, ("x", "y", "w"))

    def test_saving_groups_writes_them_and_removes_the_old_list_even_over_several_lines(self):
        self.file.write_text('# mine\nlanguage = "en"\nvocabulary = [\n  "Budi",\n  "Dina",\n]\nmodel = "a/b"\n')
        groups = [{"name": 'Team "A"', "on": True, "words": ["Budi", "Rina"]}, {"name": "Off", "on": False, "words": []}]
        api.save_values({"word_groups": groups})
        text = self.file.read_text()
        data = tomllib.loads(text)
        self.assertNotIn("vocabulary", data)
        self.assertEqual((data["word_groups"], data["language"], data["model"]), (groups, "en", "a/b"))
        self.assertIn("# mine", text)
        self.assertEqual(config.load().vocabulary, ("Budi", "Rina"))

    def test_bad_groups_are_refused_and_words_are_tidied(self):
        ok = api._check("word_groups", [{"name": " A ", "on": True, "words": [" x ", "x", "y"]}])
        self.assertEqual(ok, [{"name": "A", "on": True, "words": ["x", "y"]}])
        for bad in ("no", [{"name": "", "on": True, "words": []}], [{"name": "A", "on": 1, "words": []}], [{"name": "A", "on": True, "words": ["a\nb"]}],
                    [{"name": "A", "on": True, "words": []}, {"name": "a", "on": True, "words": []}]):
            with self.assertRaises(ValueError, msg=bad):
                api._check("word_groups", bad)


ENTRIES = [
    {"value": "default", "resolvedModel": "claude-sonnet-5-5", "displayName": "Default (recommended)", "description": "Sonnet 5.5 · Efficient"},
    {"value": "opus", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5", "description": "For complex work"},
    {"value": "sonnet", "resolvedModel": "claude-sonnet-5-5", "displayName": "Sonnet 5.5", "description": "For simpler tasks"},
    {"value": "claude-haiku-4-5", "resolvedModel": "claude-haiku-4-5", "displayName": "Haiku 4.5", "description": "Fastest"},
]


class ClaudeChoice(InAFolder):
    def home(self, settings: str | None):
        home = Path(tempfile.mkdtemp())
        if settings is not None:
            (home / ".claude").mkdir()
            (home / ".claude" / "settings.json").write_text(settings)
        return home

    def test_the_default_model_is_read_from_claude_codes_settings(self):
        with mock.patch.object(api.Path, "home", return_value=self.home('{"model": "haiku"}')), mock.patch.dict(api.os.environ, {}, clear=True):
            self.assertEqual(api.claude_default(), "haiku")
        for text in (None, "{broken", "[]", "{}"):
            with mock.patch.object(api.Path, "home", return_value=self.home(text)), mock.patch.dict(api.os.environ, {}, clear=True):
                self.assertEqual(api.claude_default(), "", text)

    def test_the_list_is_claude_codes_own_and_the_default_gets_its_model_name(self):
        got = claude_models.choices(ENTRIES)
        self.assertEqual([m["value"] for m in got["models"]], ["opus", "sonnet", "claude-haiku-4-5"])
        self.assertEqual(got["default"], "Sonnet 5.5")
        self.assertEqual(claude_models.choices(ENTRIES, "opus")["default"], "Opus 5.5")
        self.assertEqual(claude_models.choices(ENTRIES, "claude-opus-5-5")["default"], "Opus 5.5")
        self.assertEqual(claude_models.choices(ENTRIES, "something-else")["default"], "something-else")
        self.assertEqual(claude_models.choices(ENTRIES[:1])["default"], "Sonnet 5.5")  # only in its description

    def fake(self, body: str) -> str:
        script = Path(tempfile.mkdtemp()) / "claude"
        script.write_text(f"#!{sys.executable}\nimport json, sys, time\n{body}\n")
        script.chmod(0o755)
        return str(script)

    def test_claude_code_is_asked_without_a_prompt(self):
        claude = self.fake(f"""req = json.loads(sys.stdin.read())
assert req["request"] == {{"subtype": "initialize"}}
print("not json")
print(json.dumps({{"type": "control_response", "response": {{"response": {{"models": {ENTRIES!r}}}}}}}))""")
        self.assertEqual(claude_models.ask(claude), ENTRIES)

    def test_why_there_is_no_list_is_said(self):
        for body, why in (("sys.exit('error: unknown option')", "unknown option"), ("pass", "does not list its models"),
                          ("time.sleep(30)", "too long")):
            with self.assertRaisesRegex(RuntimeError, why):
                claude_models.ask(self.fake(body), timeout=3)
        with self.assertRaisesRegex(RuntimeError, "could not be started"):
            claude_models.ask("/nowhere/claude")
        with mock.patch.object(config, "find_claude", return_value=None), self.assertRaisesRegex(RuntimeError, "not found"):
            api.models()

    def test_the_window_answers_once_claude_code_has(self):
        from meeting_transcriber.app import settings_window as window

        shown, replies = window.SettingsWindow(), []
        shown._reply = lambda *a: replies.append(a)
        with mock.patch.object(api, "models", return_value={"models": [], "default": "x"}):
            shown.handle(json.dumps({"op": "claude_models", "id": 7}))
            for _ in range(60):
                NSRunLoop.mainRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.05))
                if replies:
                    break
        self.assertEqual(replies, [(7, True, {"models": [], "default": "x"})])

    def test_the_names_with_brackets_are_accepted(self):
        api.save_values({"claude_model": "opus[1m]"})
        self.assertEqual(config.load().claude_model, "opus[1m]")


@GUI_TIER
class Page(InAFolder):
    @classmethod
    def setUpClass(cls):
        NSApplication.sharedApplication()

    def setUp(self):
        super().setUp()
        self.file.write_text('vocabulary = ["Budi", "Dina"]\nclaude_model = "claude-something-9"\n')
        self.web = WKWebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, 780, 700), WKWebViewConfiguration.alloc().init())
        self.web.loadHTMLString_baseURL_(web.load_page("settings"), None)
        self.pump(0.8)
        with mock.patch.object(api, "claude_default", return_value="haiku"):
            snap = api.snapshot()
        self.js(f"render({json.dumps(snap)})")

    def pump(self, seconds):
        NSRunLoop.mainRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))

    def js(self, code):
        out = []
        self.web.evaluateJavaScript_completionHandler_(code, lambda r, e: out.append(r if e is None else f"ERROR {e}"))
        for _ in range(40):
            self.pump(0.05)
            if out:
                break
        self.assertFalse(str(out[0] if out else "").startswith("ERROR"), out)
        return out[0] if out else None

    def collect(self):
        return json.loads(self.js("JSON.stringify(collect())"))

    def test_the_page_shows_the_groups_and_gives_back_valid_settings(self):
        self.assertEqual(self.js("document.querySelectorAll('.grp').length"), 1)
        self.assertIn("2 words", self.js("document.querySelector('.grp .n').textContent"))
        got = self.collect()
        self.assertEqual(got["word_groups"], [{"name": "My words", "on": True, "words": ["Budi", "Dina"]}])
        api.save_values(got)  # everything the page sends is accepted

    def test_a_settings_file_with_an_error_is_said_on_the_page_until_it_is_fixed(self):
        self.file.write_text('my_label = "Me\n', encoding="utf-8")
        with mock.patch.object(api, "claude_default", return_value="haiku"):
            self.js(f"render({json.dumps(api.snapshot())})")
        status = self.js("document.getElementById('status').textContent")
        self.assertIn("config.toml has an error, line 1", status)
        self.assertIn("The settings shown are the defaults", status)
        self.assertEqual(self.js("document.getElementById('status').className"), "err")
        self.assertEqual(self.collect()["my_label"], config.defaults().my_label)
        self.file.write_text('my_label = "Mine"\n', encoding="utf-8")  # fixed by hand; Settings opened again
        with mock.patch.object(api, "claude_default", return_value="haiku"):
            self.js(f"render({json.dumps(api.snapshot())})")
        self.assertEqual(self.js("document.getElementById('status').textContent"), "")
        self.assertEqual(self.collect()["my_label"], "Mine")

    def test_words_are_added_removed_and_counted_even_before_enter(self):
        self.js("document.querySelector('.gh button').click()")
        self.js("const i = document.getElementById('addWord'); i.value = 'Rina, Andi'; i.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
        self.js("document.querySelector('.ch button').click()")  # the first word goes
        self.js("document.getElementById('addWord').value = 'Zahid'")  # typed, not yet entered
        self.assertEqual(self.collect()["word_groups"][0]["words"], ["Dina", "Rina", "Andi", "Zahid"])

    def test_too_many_ticked_words_are_said_and_only_then(self):
        self.assertTrue(self.js("document.getElementById('tooMany').hidden"))
        self.js("groups[0].words = Array.from({length: 120}, (_, i) => 'Wordnumber' + i); renderGroups()")
        self.assertFalse(self.js("document.getElementById('tooMany').hidden"))
        self.assertIn("won’t help speech recognition", self.js("document.getElementById('tooMany').textContent"))

    def press(self, key):
        self.js(f"document.getElementById('dlgInput').dispatchEvent(new KeyboardEvent('keydown', {{key: '{key}', bubbles: true, cancelable: true}}))")
        self.pump(0.3)

    def test_return_in_the_new_group_box_creates_the_group(self):
        self.js("document.getElementById('newGroup').click()")
        self.js("document.getElementById('dlgInput').value = 'Marketing'")
        self.press("Enter")
        self.assertFalse(self.js("document.getElementById('dlg').open"))
        self.assertEqual([g["name"] for g in self.collect()["word_groups"]], ["My words", "Marketing"])

    def test_return_in_an_empty_box_creates_nothing_and_other_keys_leave_it_open(self):
        self.js("document.getElementById('newGroup').click()")
        self.press("a")
        self.assertTrue(self.js("document.getElementById('dlg').open"))
        self.press("Enter")
        self.assertEqual(len(self.collect()["word_groups"]), 1)

    def hint(self):
        return self.js("document.getElementById('diarizeHint').textContent")

    def test_the_speaker_hint_follows_the_word_and_the_numbering_before_saving(self):
        self.assertEqual(self.hint(), "Labels them Others 1, Others 2…")
        self.js("const s = document.getElementById('others_numbering'); s.value = 'letters'; s.dispatchEvent(new Event('change'))")
        self.assertEqual(self.hint(), "Labels them Others A, Others B…")
        self.js("const i = document.getElementById('others_label'); i.value = 'Guest'; i.dispatchEvent(new Event('input'))")
        self.js("const s2 = document.getElementById('others_numbering'); s2.value = 'roman'; s2.dispatchEvent(new Event('change'))")
        self.assertEqual(self.hint(), "Labels them Guest I, Guest II…")
        api.save_values(self.collect())
        self.assertEqual((config.load().others_label, config.load().others_numbering), ("Guest", "roman"))
        with self.assertRaises(ValueError):
            api.save_values({"others_numbering": "greek"})

    def test_options_that_need_another_are_greyed_out_and_keep_their_tick(self):
        off = lambda i: self.js(f"document.getElementById('{i}').disabled")
        self.assertFalse(off("documents_ocr"))
        self.js("document.getElementById('use_documents').click()")
        self.assertTrue(off("documents_ocr"))
        self.assertTrue(self.collect()["documents_ocr"])
        self.js("document.getElementById('diarize').click()")
        self.assertTrue(off("others_numbering"))
        self.assertFalse(off("others_label"))

    def options(self):
        return self.js("Array.from(document.getElementById('claude_model').options).map(o => o.textContent).join('|')").split("|")

    def hint_under_the_model(self):
        return self.js("document.getElementById('claudeModelHint').textContent")

    def answer(self, result):
        self.js(f"++AIS.claude.asked; showModels({json.dumps(result)})")

    def test_the_model_list_is_what_claude_code_answers(self):
        self.answer(claude_models.choices(ENTRIES))
        self.assertEqual(self.options(), ["Claude Code default (Sonnet 5.5)", "Opus 5.5", "Sonnet 5.5", "Haiku 4.5",
                                          "claude-something-9 (not in Claude Code’s list)"])
        self.assertEqual(self.collect()["claude_model"], "claude-something-9")  # a saved name is not changed behind your back
        self.js("const s = document.getElementById('claude_model'); s.value = 'opus'; s.dispatchEvent(new Event('change'))")
        self.assertEqual(self.hint_under_the_model(), "For complex work")
        self.answer(claude_models.choices(ENTRIES))  # a later answer keeps a choice not yet saved
        self.assertEqual(self.collect()["claude_model"], "opus")
        api.save_values(self.collect())

    def test_while_asking_or_without_an_answer_the_saved_model_stays(self):
        self.answer(None)
        self.assertEqual(self.options(), ["Claude Code default (haiku)", "claude-something-9"])
        self.assertIn("Asking Claude Code", self.hint_under_the_model())
        self.answer({"error": "Claude Code was not found."})
        self.assertIn("Claude Code was not found.", self.hint_under_the_model())
        self.assertEqual(self.collect()["claude_model"], "claude-something-9")

if __name__ == "__main__":
    unittest.main()
