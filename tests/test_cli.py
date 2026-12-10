"""The command line (`python -m meeting_transcriber.cli`): what each command runs. Each case runs in a child process with
an empty home folder, because running the CLI sets up the app's logging for the whole process."""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Replaces the pipeline before the CLI imports it, and prints what the CLI asked for.
RUN = textwrap.dedent("""
    import sys
    from pathlib import Path
    from meeting_transcriber.processing import pipeline
    from meeting_transcriber.summary import summarize
    pipeline.process = lambda m, cfg, *a, **k: (print("PROCESS", m.folder.name), (m, m.folder / "summary.docx"))[1]
    pipeline.finish = lambda m, cfg, s, *a, **k: (print("FINISH", m.folder.name, s.name), (m, m.folder / "summary.docx"))[1]
    summarize.summarize_meeting = lambda m, cfg, prompt=None: (print("SUMMARIZE", prompt), m.folder / "summary-x.md")[1]
    sys.argv = ["cli", *sys.argv[1:]]
    from meeting_transcriber import cli
    sys.exit(cli.main())
""")


class Commands(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.meeting = self.home / "2026-12-10_0900"
        self.meeting.mkdir()
        (self.meeting / "meta.json").write_text("{}", encoding="utf-8")  # recorded by the app

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "HOME": str(self.home), "PYTHONPATH": str(ROOT / "src")}
        return subprocess.run([sys.executable, "-c", RUN, *args], capture_output=True, text=True, env=env, timeout=120)

    def lines(self, r: subprocess.CompletedProcess) -> list[str]:
        return [l for l in r.stdout.splitlines() if l.split(" ")[0] in ("PROCESS", "FINISH", "SUMMARIZE", "Done:")]

    def test_no_command_prints_the_help(self):
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        for command in ("record", "process", "summarize"):
            self.assertIn(command, r.stdout)

    def test_a_usage_mistake_is_one_line_and_no_traceback(self):
        missing = str(self.home / "nowhere")
        empty = self.home / "empty"
        empty.mkdir()
        for args, says in ((("bogus",), "invalid choice: 'bogus'"), (("process",), "required: folder"),
                           (("process", missing), f"{missing} is not a folder"),
                           (("summarize", str(empty)), "is not a meeting folder")):
            with self.subTest(args=args):
                r = self.cli(*args)
                self.assertEqual(r.returncode, 2)
                self.assertIn(says, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(self.lines(r), [])  # nothing ran

    def test_a_failure_in_the_pipeline_is_one_line_and_exit_code_1(self):
        code = RUN.replace('print("PROCESS", m.folder.name), (m, m.folder / "summary.docx"))[1]',
                           '(_ for _ in ()).throw(RuntimeError("Claude Code was not found.")))')
        env = {**os.environ, "HOME": str(self.home), "PYTHONPATH": str(ROOT / "src")}
        r = subprocess.run([sys.executable, "-c", code, "process", str(self.meeting)], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Error: Claude Code was not found.", r.stderr.splitlines())
        self.assertNotIn("Traceback", r.stderr)

    def test_a_settings_file_with_an_error_is_a_warning_and_the_defaults_are_used(self):
        settings = self.home / "Library" / "Application Support" / "MeetingTranscriber"
        settings.mkdir(parents=True)
        (settings / "config.toml").write_text('my_label = "Me\n', encoding="utf-8")
        r = self.cli("process", str(self.meeting))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Warning: config.toml has an error, line 1", r.stderr)
        self.assertEqual(self.lines(r)[0], "PROCESS 2026-12-10_0900")

    def test_process_runs_the_whole_pipeline_on_the_folder(self):
        r = self.cli("process", str(self.meeting))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lines(r), ["PROCESS 2026-12-10_0900", f"Done: {self.meeting / 'summary.docx'}"])

    def test_summarize_uses_the_prompt_given_and_finishes(self):
        r = self.cli("summarize", str(self.meeting), "action-items-only")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lines(r)[:2], ["SUMMARIZE action-items-only", "FINISH 2026-12-10_0900 summary-x.md"])
        r = self.cli("summarize", str(self.meeting))
        self.assertEqual(self.lines(r)[0], "SUMMARIZE None")  # (the default prompt from the settings)

    @unittest.skipUnless(sys.platform == "darwin", "the settings folder checked here is the macOS one")
    def test_first_run_creates_the_settings_and_the_prompts(self):
        settings = self.home / "Library" / "Application Support" / "MeetingTranscriber"
        self.cli()
        self.assertFalse(settings.exists())  # asking for help changes nothing
        self.cli("process", str(self.meeting))
        settings = self.home / "Library" / "Application Support" / "MeetingTranscriber"
        self.assertTrue((settings / "config.toml").is_file())
        self.assertTrue((settings / "prompts" / "default.md").is_file())


class Importing(unittest.TestCase):
    def test_importing_the_cli_or_the_app_leaves_logging_and_stderr_alone(self):
        """Logging is set up when the app or the CLI runs, not when a test or a tool imports them."""
        code = textwrap.dedent("""
            import logging, sys
            before = (sys.stderr, list(logging.getLogger().handlers), sys.excepthook)
            import meeting_transcriber.cli, meeting_transcriber.app.app
            print(before == (sys.stderr, list(logging.getLogger().handlers), sys.excepthook))
        """)
        env = {**os.environ, "HOME": tempfile.mkdtemp(), "PYTHONPATH": str(ROOT / "src")}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.stdout.strip(), "True", r.stderr)


if __name__ == "__main__":
    unittest.main()
