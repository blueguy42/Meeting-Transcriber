"""When Claude Code fails, the message (shown to the user, written to the log and to speakers.json) says why, but never
carries the meeting content Claude may have printed as its answer."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.core import claude_errors
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.settings import config
from meeting_transcriber.settings.model import Settings

SUMMARY = "# Budget review\n\n- Budi will move the launch to March\n- Salaries are confidential\n" * 5


class Failure(unittest.TestCase):
    def test_stderr_is_the_reason(self):
        self.assertEqual(claude_errors.failure(1, SUMMARY, "Error: Settings file not found: /x.json\n"), "Error: Settings file not found: /x.json")

    def test_an_answer_on_stdout_is_never_used(self):
        for out in (SUMMARY, "Budi will move the launch to March.\nSalaries are confidential.", "x" * 400):
            msg = claude_errors.failure(1, out, "")
            self.assertEqual(msg, "Claude Code stopped (exit code 1) without saying why.")

    def test_a_short_one_line_error_on_stdout_is_kept(self):
        self.assertEqual(claude_errors.failure(1, "Something odd happened\n", ""), "Something odd happened")

    def test_an_expired_sign_in_says_to_sign_in_again(self):
        expired = ("Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` to sign in "
                   "again, or use `claude setup-token` and set CLAUDE_CODE_OAUTH_TOKEN for unattended jobs\n")
        for out, err in ((expired, ""), ("", expired), ("Invalid API key · Please run /login\n", "")):
            self.assertEqual(claude_errors.failure(1, out, err), claude_errors.SIGN_IN)

    def test_the_failures_that_have_a_fix_say_what_to_do(self):
        cases = {
            "API Error: Repeated 529 Overloaded errors. The API is at capacity": "Claude is busy",
            "API Error: Request rejected (429) · this may be a temporary capacity issue": "Claude is busy",
            "You've hit your session limit · resets 3:45pm": "usage limit has been reached",
            "API Error: Connection refused — a firewall or proxy may be blocking it (ECONNREFUSED)": "could not reach Anthropic",
            "Request timed out": "could not reach Anthropic",
            "Prompt is too long": "too long",
            "Your ANTHROPIC_API_KEY belongs to a disabled organization · Unset the environment variable": "organization does not allow",
        }
        for text, expected in cases.items():
            for out, err in ((text, ""), ("", text)):
                self.assertIn(expected, claude_errors.failure(1, out, err), text)

    def test_a_bad_model_is_the_stdout_line_not_the_stderr_debug_tag(self):
        out = "There's an issue with the selected model (nope). It may not exist or you may not have access to it.\n"
        err = "Warning: unrecognized model, assuming a 1m context window\n[claude-code:unrecognized_model] {\"model\":\"nope\"}\n"
        self.assertIn("Pick another one in Settings", claude_errors.failure(1, out, err))

    def test_debug_tags_and_warnings_are_skipped_and_the_reason_line_is_preferred(self):
        err = "Warning: something minor\nError: the real reason\nNode.js v22.1.0\n[claude-code:x] {}\n"
        self.assertEqual(claude_errors.failure(1, "", err), "Error: the real reason")
        self.assertEqual(claude_errors.failure(1, "Something went wrong\n", "Warning: minor\n"), "Something went wrong")

    def test_an_empty_answer_is_said_so(self):
        self.assertEqual(claude_errors.failure(0, "  \n", ""), "Claude Code gave an empty answer.")

    def test_an_old_claude_code_is_named_as_too_old(self):
        for option in ("--tools", "--strict-mcp-config", "--setting-sources"):
            msg = claude_errors.failure(1, "", f"error: unknown option '{option}'\n")
            self.assertEqual(msg, f"Claude Code is too old for this app (it does not know {option}). Update Claude Code, then try again.")
        self.assertEqual(claude_errors.failure(1, "", "error: unknown option '--frobnicate'"), "error: unknown option '--frobnicate'")

    def test_a_long_stderr_is_cut_to_its_last_line(self):
        self.assertEqual(claude_errors.failure(1, "", "trace line\n" * 40 + "Error: the real reason"), "Error: the real reason")


class InTheApp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        settings = self.tmp / "settings"
        (settings / "prompts").mkdir(parents=True)
        (settings / "prompts" / "default.md").write_text("Summarize.\n", encoding="utf-8")
        p = mock.patch.object(config, "settings_dir", lambda: settings)
        p.start()
        self.addCleanup(p.stop)
        self.meeting = Meeting(self.tmp / "m")
        self.meeting.folder.mkdir()
        self.meeting.transcript_file.write_text("# Transcript\n\n[00:00:01.000] Others 1: Hello, I am Budi.\n", encoding="utf-8")
        claude = self.tmp / "claude"
        claude.write_text("#!/bin/sh\n", encoding="utf-8")
        claude.chmod(0o755)
        self.cfg = Settings(meetings_dir=self.tmp, claude_path=str(claude))

    def failing(self, stdout, stderr="", code=1):
        return lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, code, stdout, stderr)

    def test_a_failed_summary_does_not_carry_the_summary(self):
        from meeting_transcriber.summary import summarize

        with mock.patch.object(summarize, "_run_claude", self.failing(SUMMARY)):
            with self.assertRaises(RuntimeError) as e:
                summarize.summarize_meeting(self.meeting, self.cfg, "default")
        self.assertNotIn("Budi", str(e.exception))
        self.assertIn("exit code 1", str(e.exception))

    def test_an_empty_answer_has_no_exit_code_in_front_of_it(self):
        from meeting_transcriber.summary import summarize

        with mock.patch.object(summarize, "_run_claude", self.failing("", code=0)):
            with self.assertRaises(RuntimeError) as e:
                summarize.summarize_meeting(self.meeting, self.cfg, "default")
        self.assertEqual(str(e.exception), "Claude Code gave an empty answer.")

    def test_a_summary_that_cannot_be_saved_says_so(self):
        from meeting_transcriber.summary import summarize

        with mock.patch.object(summarize, "_run_claude", self.failing("# Summary\n", code=0)), \
                mock.patch.object(summarize.fileio, "write_text", side_effect=OSError(28, "No space left on device")):
            with self.assertRaisesRegex(RuntimeError, r"could not be saved \(No space left on device\)"):
                summarize.summarize_meeting(self.meeting, self.cfg, "default")

    def test_a_naming_failure_is_still_told_when_it_cannot_be_recorded(self):
        from meeting_transcriber.meetings import speakers
        from meeting_transcriber.summary import name_speakers

        with mock.patch.object(name_speakers, "_run_claude", self.failing("", "error: unknown option '--tools'")), \
                mock.patch.object(speakers, "note_failure", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(RuntimeError, "Claude Code is too old for this app"):
                name_speakers.name_speakers(self.meeting, self.cfg)

    def test_a_failed_naming_keeps_names_out_of_the_error_and_out_of_speakers_json(self):
        from meeting_transcriber.summary import name_speakers

        reply = '{"speakers": [{"label": "Others 1", "name": "Budi Santoso", "evidence": "I am Budi"}]}\n' * 3
        with mock.patch.object(name_speakers, "_run_claude", self.failing(reply)):
            with self.assertRaises(RuntimeError) as e:
                name_speakers.name_speakers(self.meeting, self.cfg)
        self.assertNotIn("Budi", str(e.exception))
        written = "".join(p.read_text(encoding="utf-8") for p in self.meeting.folder.rglob("*.json"))
        self.assertNotIn("Budi Santoso", written)

    def test_a_run_that_takes_too_long_is_stopped_and_says_so(self):
        from meeting_transcriber.summary import summarize

        with self.assertRaisesRegex(RuntimeError, r"did not finish within 1 minute, so it was stopped"):
            summarize._run_claude(["sleep", "30"], "", self.tmp, {}, timeout=0.5)

    def test_a_claude_path_that_is_gone_is_not_found_and_a_home_path_is_expanded(self):
        gone = Settings(meetings_dir=self.tmp, claude_path=str(self.tmp / "nowhere" / "claude"))
        self.assertIsNone(config.find_claude(gone))
        with mock.patch.dict("os.environ", {"HOME": str(self.tmp)}):
            self.assertEqual(config.find_claude(Settings(meetings_dir=self.tmp, claude_path="~/claude")), str(self.tmp / "claude"))

    def test_a_summary_without_claude_points_to_settings(self):
        from meeting_transcriber.summary import summarize

        gone = Settings(meetings_dir=self.tmp, claude_path=str(self.tmp / "nowhere" / "claude"))
        with self.assertRaisesRegex(RuntimeError, "set its location in Settings"):
            summarize.summarize_meeting(self.meeting, gone, "default")

    def test_a_claude_that_cannot_be_started_or_a_missing_folder_is_said_plainly(self):
        from meeting_transcriber.summary import summarize

        with self.assertRaisesRegex(RuntimeError, r"could not be started \(.*nope"):
            summarize._run_claude([str(self.tmp / "nope")], "", self.tmp, {})
        with self.assertRaisesRegex(RuntimeError, r"the meeting folder is missing"):
            summarize._run_claude([str(self.tmp / "claude")], "", self.tmp / "gone", {})

    def test_the_settings_check_says_claude_code_is_too_old(self):
        from meeting_transcriber.settings import claude_models

        old = self.tmp / "old-claude"
        old.write_text("#!/bin/sh\necho \"error: unknown option '--setting-sources'\" >&2\nexit 1\n", encoding="utf-8")
        old.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, "Claude Code is too old for this app"):
            claude_models.ask(str(old))


if __name__ == "__main__":
    unittest.main()
