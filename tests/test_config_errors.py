"""A config.toml with an error (a typo made by hand): the app goes on with the defaults, says what is wrong and where,
once, and nothing writes into the broken file until the user fixes or resets it."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from meeting_transcriber.app import app as app_module
from meeting_transcriber.settings import api, config

BROKEN = 'model = "mlx-community/whisper-large-v3-mlx"\nmy_label = "Me\nauto_summarize = true\n'  # the string is not closed


class BrokenSettingsFile(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(config, "settings_dir", lambda: self.dir)
        p.start()
        self.addCleanup(p.stop)
        config.ensure_settings()
        self.file = self.dir / "config.toml"
        self.file.write_text(BROKEN, encoding="utf-8")

    def test_the_error_names_the_line(self):
        with self.assertRaisesRegex(config.ConfigError, r"config\.toml has an error, line 2"):
            config.load()

    def test_a_value_of_the_wrong_kind_is_an_error_too(self):
        self.file.write_text("meetings_dir = 5\n", encoding="utf-8")
        with self.assertRaisesRegex(config.ConfigError, "cannot use: meetings_dir"):
            config.load()

    def test_a_value_the_settings_page_would_refuse_is_an_error_too(self):
        for line, named in (('language = "fr"', "language"), ("screenshot_scale = 500", "screenshot_scale"),
                            ('hotkey_record = "r"', "hotkey_record"), ('my_label = "Others"', "speaker labels"),
                            ('hotkey_notes = "<ctrl>+<alt>+r"', "hotkeys must all be different")):
            with self.subTest(line):
                self.file.write_text(line + "\n", encoding="utf-8")
                with self.assertRaisesRegex(config.ConfigError, named):
                    config.load()

    def test_a_file_that_is_gone_does_not_make_the_settings_wrong(self):
        self.file.write_text('claude_path = "/nowhere/claude"\ndefault_prompt = "gone"\nmodel = "/nowhere/model"\n', encoding="utf-8")
        cfg = config.load()  # (each is noticed where it is used)
        self.assertEqual((cfg.claude_path, cfg.default_prompt, cfg.model), ("/nowhere/claude", "gone", "/nowhere/model"))

    def test_until_it_is_fixed_the_defaults_are_used(self):
        cfg, error = config.load_or_defaults()
        self.assertEqual(cfg, config.defaults())
        self.assertIn("line 2", error)
        self.file.write_text('my_label = "Me"\n', encoding="utf-8")
        self.assertEqual(config.load_or_defaults(), (config.defaults(), None))

    def test_nothing_writes_into_the_broken_file(self):
        with self.assertRaisesRegex(config.ConfigError, "Reset to defaults"):
            config.set_values({"auto_summarize": False})
        with self.assertRaises(config.ConfigError):
            api.save_values({"auto_summarize": False})
        self.assertEqual(self.file.read_text(encoding="utf-8"), BROKEN)

    def test_the_settings_page_opens_on_the_defaults_and_says_why(self):
        snap = api.snapshot()
        self.assertIn("line 2", snap["config_error"])
        self.assertEqual(snap["values"], api.snapshot()["defaults"])

    def test_reset_to_defaults_fixes_it_and_keeps_the_broken_file(self):
        api.OPS["reset_settings"]({})
        self.assertEqual(api.snapshot()["config_error"], "")
        self.assertEqual(self.file.with_suffix(".toml.bak").read_text(encoding="utf-8"), BROKEN)

    def test_a_file_that_is_not_utf8_is_reported_and_not_a_crash(self):
        self.file.write_bytes('my_label = "Jos\xe9"\n'.encode("latin-1"))
        self.assertIn("not UTF-8", config.load_or_defaults()[1])


class TheAppTellsOnce(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.told = []
        for p in (mock.patch.object(config, "settings_dir", lambda: self.dir),
                  mock.patch.object(app_module, "notify", lambda *a: self.told.append(a[1]))):
            p.start()
            self.addCleanup(p.stop)
        (self.dir / "config.toml").write_text('my_label = "Mine"\n', encoding="utf-8")
        self.app = SimpleNamespace(cfg=config.defaults(), _config_error=None, _config_read=False)

    def reload(self):
        return app_module.App.reload_cfg(self.app)

    def test_a_broken_file_at_opening_uses_the_defaults_and_says_so_once(self):
        (self.dir / "config.toml").write_text(BROKEN, encoding="utf-8")
        for _ in range(5):  # every recording and every job reloads the settings
            self.assertEqual(self.reload(), config.defaults())
        self.assertEqual(self.told, ["config.toml has an error - using the default settings"])

    def test_a_typo_made_later_keeps_the_last_good_settings(self):
        self.assertEqual(self.reload().my_label, "Mine")
        (self.dir / "config.toml").write_text(BROKEN, encoding="utf-8")
        self.assertEqual(self.reload().my_label, "Mine")
        self.reload()
        self.assertEqual(self.told, ["config.toml has an error - using the previous settings"])

    def test_once_fixed_a_new_error_is_told_again(self):
        (self.dir / "config.toml").write_text(BROKEN, encoding="utf-8")
        self.reload()
        (self.dir / "config.toml").write_text('my_label = "Mine"\n', encoding="utf-8")
        self.reload()
        (self.dir / "config.toml").write_text(BROKEN, encoding="utf-8")
        self.reload()
        self.assertEqual(len(self.told), 2)


if __name__ == "__main__":
    unittest.main()
