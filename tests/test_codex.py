"""Codex as the AI: what it is allowed to do, how its answer and its failures are read, and choosing it in Settings."""

import asyncio
import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.core import codex_errors, progress
from meeting_transcriber.integrations import meeting_files_server
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.processing import pipeline
from meeting_transcriber.settings import api, codex_models, config, rules
from meeting_transcriber.settings.model import Settings
from meeting_transcriber.summary import codex, name_speakers, summarize

FAKE = r'''import json, os, sys
args = sys.argv[1:]
if args[:2] == ["debug", "models"]:
    print(json.dumps({"models": [{"slug": "m-1", "apply_patch_tool_type": "freeform", "shell_type": "shell_command"}]}))
    sys.exit()
if args[:1] == ["app-server"]:
    for line in sys.stdin:
        m = json.loads(line)
        if m.get("method") == "model/list":
            more = not m["params"].get("cursor")
            data = [{"model": "m-1", "displayName": "M 1", "isDefault": True}] if more else [{"model": "m-2", "displayName": "M 2"}, {"model": "x", "hidden": True}]
            print(json.dumps({"id": m["id"], "result": {"data": data, "nextCursor": "p2" if more else None}}), flush=True)
    sys.exit()
catalog = next(a.split("=", 1)[1] for a in args if a.startswith("model_catalog_json="))
json.dump({"args": args, "stdin": sys.stdin.read(), "catalog": json.load(open(json.loads(catalog)))}, open(os.environ["MT_FAKE_CODEX_LOG"], "w"))
exec(os.environ.get("MT_FAKE_CODEX_DOES", "open(args[args.index('-o') + 1], 'w').write('# Title\\n\\nDone.\\n')"))
'''


class FakeCodex(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.exe = self.tmp / "codex"
        self.exe.write_text(f"#!{sys.executable}\n{FAKE}")
        self.exe.chmod(0o755)
        self.log = self.tmp / "log.json"
        home = self.tmp / "codex-home"
        home.mkdir()
        (home / "config.toml").write_text('model = "m-own"\nmodel_reasoning_effort = "high"\n[mcp_servers.work]\ncommand = "work"\n')
        env = mock.patch.dict(os.environ, {"MT_FAKE_CODEX_LOG": str(self.log), "CODEX_HOME": str(home)})
        env.start()
        self.addCleanup(env.stop)
        styles = mock.patch.object(config, "prompts_dir", return_value=config.RESOURCES / "prompts")  # (not this Mac's own)
        styles.start()
        self.addCleanup(styles.stop)
        self.folder = self.tmp / "meetings" / "2026-10-29_1000"
        self.folder.mkdir(parents=True)
        self.meeting = Meeting(self.folder)
        (self.folder / "transcript.md").write_text("[00:00:01] Others 1: Hi, Dina here.\n[00:00:05] Me: Thanks Dina.\n")
        self.cfg = Settings(meetings_dir=self.folder.parent, ai_provider="codex", codex_path=str(self.exe))

    def ran(self):
        return json.loads(self.log.read_text())

    def settings_given(self, args):
        return tomllib.loads("\n".join(args[i + 1] for i, a in enumerate(args) if a == "-c"))


class WhatCodexMayDo(FakeCodex):
    def test_a_summary_runs_with_every_other_tool_switched_off(self):
        (self.folder / "shots").mkdir()
        (self.folder / "shots" / "shot_00005.jpg").write_bytes(b"jpg")
        out = summarize.summarize_meeting(self.meeting, self.cfg)
        self.assertEqual(out.read_text(), "# Title\n\nDone.\n")
        ran = self.ran()
        args = ran["args"]
        for flag in ("--ignore-user-config", "--ignore-rules", "--ephemeral", "--strict-config", "--no-subagents"):
            self.assertIn(flag, args)
        off = {args[i + 1] for i, a in enumerate(args) if a == "--disable"}
        self.assertLessEqual({"shell_tool", "unified_exec", "apps", "plugins", "hooks", "computer_use", "browser_use", "multi_agent"}, off)
        self.assertEqual(args[args.index("--web-search") + 1], "disabled")
        self.assertNotIn("--sandbox", args)  # (it would replace the permission profile below)
        given = self.settings_given(args)
        self.assertEqual(given["approval_policy"], "never")
        self.assertEqual(given["project_doc_max_bytes"], 0)
        self.assertEqual(given["permissions"][given["default_permissions"]]["filesystem"], {":minimal": "read"})
        server = given["mcp_servers"]
        self.assertEqual(list(server), ["meeting"])  # your own servers are not there
        self.assertEqual(server["meeting"]["enabled_tools"], ["view_screenshot"])
        self.assertEqual(server["meeting"]["args"], ["-I", "-B", str(codex.FILES_SERVER), str(self.folder)])
        self.assertTrue(codex.FILES_SERVER.is_file())
        self.assertEqual([ran["catalog"]["models"][0][k] for k in ("apply_patch_tool_type", "shell_type")], [None, "disabled"])
        self.assertIn("view_screenshot", ran["stdin"])
        self.assertNotIn("Read tool", ran["stdin"])

    def test_naming_gets_no_tool_at_all(self):
        answer = {"speakers": [{"label": "Others 1", "name": "Dina", "evidence": ["Hi, Dina here"]}], "same": [], "people": ["Dina"]}
        with mock.patch.dict(os.environ, {"MT_FAKE_CODEX_DOES": f"open(args[args.index('-o') + 1], 'w').write({json.dumps(json.dumps(answer))})"}):
            named = name_speakers.name_speakers(self.meeting, self.cfg)
        self.assertEqual([x["name"] for x in named.values()], ["Dina"])
        self.assertNotIn("mcp_servers", self.settings_given(self.ran()["args"]))

    def test_your_model_and_effort_are_kept_and_one_picked_in_the_app_wins(self):
        summarize.summarize_meeting(self.meeting, self.cfg)
        args = self.ran()["args"]
        self.assertEqual((args[args.index("--model") + 1], args[args.index("--effort") + 1]), ("m-own", "high"))
        summarize.summarize_meeting(self.meeting, Settings(meetings_dir=self.folder.parent, ai_provider="codex", codex_path=str(self.exe), codex_model="m-2"))
        args = self.ran()["args"]
        self.assertEqual(args[args.index("--model") + 1], "m-2")
        self.assertNotIn("--effort", args)

    def test_an_answer_after_a_command_ran_is_thrown_away(self):
        does = "print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution'}})); open(args[args.index('-o') + 1], 'w').write('x')"
        with mock.patch.dict(os.environ, {"MT_FAKE_CODEX_DOES": does}), self.assertRaisesRegex(RuntimeError, "thrown away"):
            summarize.summarize_meeting(self.meeting, self.cfg)
        self.assertEqual(self.meeting.summaries(), [])

    def test_the_file_tools_stay_inside_the_meeting(self):
        (self.folder / "documents" / "extracted").mkdir(parents=True)
        (self.folder / "documents" / "extracted" / "a.pdf.txt").write_text("agenda")
        (self.tmp / "secret.txt").write_text("secret")
        (self.folder / "documents" / "extracted" / "link.txt").symlink_to(self.tmp / "secret.txt")
        server = meeting_files_server.server(self.folder)
        read = lambda name: str(asyncio.run(server.call_tool("read_document", {"name": name})))
        self.assertIn("agenda", read("a.pdf.txt"))
        for name in ("link.txt", "../../../secret.txt", str(self.tmp / "secret.txt"), ".."):
            with self.assertRaises(Exception, msg=name):
                read(name)


class WhyItFailed(FakeCodex):
    def test_the_reason_is_codexs_own_and_never_the_meeting(self):
        event = lambda message: json.dumps({"type": "turn.failed", "error": {"message": message}})
        spoken = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "Budi said: not logged in"}})
        for stdout, stderr, expected in (
                (event("You’ve hit your usage limit. Try again later."), "", "usage limit"),
                ("", "Error: Not logged in. Run `codex login` or set CODEX_API_KEY.", "sign in again"),
                (event("stream disconnected before completion: error sending request"), "", "could not reach OpenAI"),
                (event("The 'x' model is not supported when using Codex with a ChatGPT account."), "", "Pick another one"),
                ("", "error: unexpected argument '--no-subagents' found", "does not know --no-subagents"),
                (event(json.dumps({"status": 400, "error": {"message": "bad input: Budi said"}})), "", "rejected the request (HTTP 400)"),
                (spoken, "user\nBudi said the budget is 5\n2026-01-01T00:00:00Z ERROR Budi said", "exit code 1")):
            message = codex_errors.failure(1, stdout, stderr)
            self.assertIn(expected, message)
            self.assertNotIn("Budi", message)

    def test_a_failed_run_says_so(self):
        does = "print(json.dumps({'type': 'turn.failed', 'error': {'message': 'Rate limit exceeded'}})); sys.exit(1)"
        with mock.patch.dict(os.environ, {"MT_FAKE_CODEX_DOES": does}), self.assertRaisesRegex(RuntimeError, "Codex is busy"):
            summarize.summarize_meeting(self.meeting, self.cfg)
        with mock.patch.dict(os.environ, {"MT_FAKE_CODEX_DOES": "pass"}), self.assertRaisesRegex(RuntimeError, "empty answer"):
            summarize.summarize_meeting(self.meeting, self.cfg)


class ChoosingCodex(FakeCodex):
    def test_the_model_list_is_codexs_own(self):
        got = codex_models.choices(codex_models.ask(str(self.exe)))
        self.assertEqual(([m["value"] for m in got["models"]], got["default"]), (["m-1", "m-2"], "M 1"))
        self.assertEqual(codex_models.choices([{"model": "m-1", "isDefault": True}], "m-own")["default"], "m-own")
        with self.assertRaisesRegex(RuntimeError, "could not be started"):
            codex_models.ask("/nowhere/codex")

    def test_claude_is_the_ai_until_you_choose_and_a_missing_one_is_not_swapped(self):
        self.assertEqual(Settings().ai_provider, "claude")
        gone = Settings(meetings_dir=self.tmp, codex_path=str(self.exe), claude_path="/nowhere/claude")
        self.assertIsNone(config.find_ai(gone))
        self.assertEqual(config.find_ai(self.cfg), str(self.exe))
        with self.assertRaises(ValueError):
            rules.check("ai_provider", "other")
        self.assertFalse(pipeline.naming_possible(Settings(meetings_dir=self.tmp, ai_provider="codex", codex_path="/nowhere/codex")))
        self.assertEqual(progress.summarizing("Codex").text, "Summarizing with Codex…")

    def test_settings_shows_what_was_found(self):
        with mock.patch.object(api.config, "load_or_defaults", return_value=(self.cfg, None)):
            snap = api.snapshot()
            self.assertEqual((snap["codex_found"], snap["codex_default"], snap["values"]["ai_provider"]), (str(self.exe), "m-own", "codex"))
            self.assertEqual(api.models()["default"], "m-own")


if __name__ == "__main__":
    unittest.main()
