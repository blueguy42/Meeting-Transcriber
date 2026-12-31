"""Run the AI's command-line program so that a pause or cancel can stop it at once."""

import logging
import subprocess
import time
from pathlib import Path

from .. import platforms
from ..core import control

log = logging.getLogger(__name__)


def run(cmd, stdin, cwd, env, timeout: float, product: str) -> subprocess.CompletedProcess:
    """Run `cmd` as a process tree of its own, waiting in short steps so a pause or cancel (see control.py) can stop it
    at once, it and everything it started. `product` names it in the messages ("Claude Code", "Codex")."""
    try:
        proc = platforms.run_isolated(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", cwd=cwd, env=env)
    except OSError as e:
        what = "the meeting folder is missing" if not Path(cwd).is_dir() else f"{e.strerror or e}: {cmd[0]}"
        raise RuntimeError(f"{product} could not be started ({what}).") from e
    deadline, first = time.monotonic() + timeout, True
    while True:
        try:
            out, err = proc.communicate(input=stdin if first else None, timeout=0.3)
            return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
        except subprocess.TimeoutExpired:
            first = False
            try:
                control.check()
                if time.monotonic() > deadline:
                    raise subprocess.TimeoutExpired(cmd, timeout)
            except BaseException as stopped:
                platforms.current().processes.terminate_tree(proc)  # the program and anything it started
                try:
                    proc.communicate(timeout=5)
                except Exception:
                    log.debug("%s did not exit after it was stopped; killing it", product, exc_info=True)
                    proc.kill()
                if isinstance(stopped, subprocess.TimeoutExpired):
                    minutes = max(1, round(timeout / 60))
                    raise RuntimeError(f"{product} did not finish within {minutes} minute{'' if minutes == 1 else 's'}, so it was stopped. Try again.") from stopped
                raise
