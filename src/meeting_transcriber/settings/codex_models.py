"""The models Codex offers on this Mac, asked from Codex itself, and the model its own config picks.

`codex app-server` answers `model/list` over stdin and stdout. No prompt is sent, so nothing is asked of a model.
"""

import json
import os
import queue
import subprocess
import tempfile
import threading
import time
import tomllib
from pathlib import Path

from .. import platforms

TIMEOUT = 30
_HELLO = [{"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "meeting-transcriber", "version": "1"}}},
          {"method": "initialized"}]


def own_choice() -> tuple[str, str]:
    """(model, reasoning effort) set in your Codex config.toml; "" for what it leaves to Codex."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        data = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", ""
    model, effort = data.get("model"), data.get("model_reasoning_effort")
    return (model if isinstance(model, str) else ""), (effort if isinstance(effort, str) else "")


def ask(codex: str, timeout: float = TIMEOUT) -> list[dict]:
    """Codex's own entries (model, displayName, description, isDefault), in its order; RuntimeError says why not."""
    env = platforms.tool_env()
    env["PATH"] = f"{env.get('PATH', '')}:{Path(codex).parent}"
    with tempfile.TemporaryDirectory() as folder:
        try:
            proc = platforms.run_isolated([codex, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, text=True, encoding="utf-8", cwd=folder, env=env)
        except OSError as e:
            raise RuntimeError(f"Codex could not be started ({e.strerror}).") from e
        lines: queue.Queue = queue.Queue()

        def read():
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            return _list(proc, lines, time.monotonic() + timeout)
        finally:
            platforms.current().processes.terminate_tree(proc, force=True)  # codex and anything it started
            proc.wait()
            reader.join(timeout=2)
            for pipe in (proc.stdin, proc.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass


def _list(proc, lines: queue.Queue, deadline: float) -> list[dict]:
    def send(*messages):
        try:
            proc.stdin.write("".join(json.dumps(m) + "\n" for m in messages))
            proc.stdin.flush()
        except OSError:
            pass  # it has stopped: the missing reply says so below

    models, cursor, number = [], None, 2
    send(*_HELLO)
    while True:
        send({"id": number, "method": "model/list", "params": {"cursor": cursor} if cursor else {}})
        reply = None
        while reply is None:
            try:
                line = lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise RuntimeError("Codex took too long to answer.") from None
            if line is None:
                raise RuntimeError("This Codex does not list its models; updating it may help.")
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("id") == number:
                reply = message
        try:
            found = reply["result"]["data"]
            models += [m for m in found if isinstance(m, dict) and isinstance(m.get("model"), str) and m["model"] and not m.get("hidden")]
            cursor = reply["result"].get("nextCursor")
        except (KeyError, TypeError, AttributeError):
            raise RuntimeError("This Codex does not list its models; updating it may help.") from None
        if not cursor or number > 10:
            return models
        number += 1


def choices(entries: list[dict], named: str = "") -> dict:
    """What the Settings list shows. `named` is the model your Codex config asks for, if any."""
    def name(m):
        return str(m.get("displayName") or m["model"])

    models = [{"value": m["model"], "name": name(m), "description": str(m.get("description") or "")} for m in entries]
    match = next((m for m in entries if (m["model"] == named if named else m.get("isDefault"))), None)
    return {"models": models, "default": name(match) if match else named}
