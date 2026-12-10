"""What pyproject.toml declares can actually be started, and an installed copy needs nothing from the project folder."""

import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EntryPoints(unittest.TestCase):
    def test_every_console_script_resolves(self):
        """(In a child process: importing the app module sets up the app's logging, which must not leak into this run.)"""
        scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
        for name, target in scripts.items():
            module, _, attr = target.partition(":")
            check = f"import importlib, sys; sys.exit(0 if callable(getattr(importlib.import_module({module!r}), {attr!r}, None)) else 3)"
            r = subprocess.run([sys.executable, "-c", check], capture_output=True, text=True, timeout=120,
                               env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
            self.assertEqual(r.returncode, 0, f"{name} -> {target}: {r.stderr[-500:]}")



INSTALLED = """
import json, sys
from pathlib import Path
import meeting_transcriber
from meeting_transcriber.core import paths
from meeting_transcriber.settings import config
config.ensure_settings()
print(json.dumps({"package": meeting_transcriber.__file__, "resources": str(paths.RESOURCES),
                  "checkout": None if paths.PROJECT_DIR is None else str(paths.PROJECT_DIR),
                  "icon": (paths.RESOURCES / "icons" / "AppIcon.icns").is_file(),
                  "prompts": sorted(p.name for p in config.prompts_dir().glob("*.md")),
                  "config": (config.settings_dir() / "config.toml").is_file()}))
"""


class InstalledCopy(unittest.TestCase):
    """A wheel holds the prompts, the icon and the config template, and its copy of the app starts its first run with them
    (before, an installed copy crashed on start: the resources were outside the package)."""

    def test_a_wheel_installed_elsewhere_starts_from_its_own_files(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        source = tmp / "source"  # a copy, so building leaves nothing behind in the project folder
        shutil.copytree(ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        shutil.copy(ROOT / "pyproject.toml", source)
        run = lambda *cmd, **kw: subprocess.run(cmd, capture_output=True, text=True, timeout=300, **kw)
        r = run(sys.executable, "-m", "pip", "wheel", "-q", "--no-deps", "--no-build-isolation", "-w", str(tmp / "dist"), str(source))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        wheel, = (tmp / "dist").glob("*.whl")
        r = run(sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--target", str(tmp / "site"), str(wheel))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        home = tmp / "home"
        home.mkdir()
        # The installed copy first on the path; the dependencies come from this environment.
        env = {**os.environ, "HOME": str(home), "PYTHONPATH": str(tmp / "site")}
        r = run(sys.executable, "-c", INSTALLED, cwd=str(home), env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        got = __import__("json").loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(Path(got["package"]).is_relative_to(tmp / "site"), got["package"])
        self.assertTrue(Path(got["resources"]).is_relative_to(tmp / "site"), got["resources"])
        self.assertIsNone(got["checkout"])
        self.assertTrue(got["icon"])
        self.assertEqual(got["prompts"], sorted(p.name for p in (ROOT / "src" / "meeting_transcriber" / "resources" / "prompts").glob("*.md")))
        self.assertTrue(got["config"])
        r = run(sys.executable, "-m", "meeting_transcriber.cli", "--help", cwd=str(home), env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
