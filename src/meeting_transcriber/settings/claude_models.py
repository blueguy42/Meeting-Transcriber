"""The models Claude Code offers on this Mac, asked from Claude Code itself.

Starting it in stream-json mode and sending the `initialize` request (what the Claude Agent SDK does)
returns the model list. No prompt is sent, so nothing is asked of a model.
"""

import json
import subprocess
import tempfile

from .. import platforms
from ..core import claude_errors

TIMEOUT = 30
ARGS = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
        "--no-session-persistence", "--setting-sources", "user"]  # (the options the summary relies on: an old Claude Code fails here)
REQUEST = {"type": "control_request", "request_id": "models", "request": {"subtype": "initialize"}}


def ask(claude: str, timeout: float = TIMEOUT) -> list[dict]:
    """Claude Code's own entries (value, resolvedModel, displayName, description), in its order; RuntimeError says why not."""
    env = platforms.tool_env()
    with tempfile.TemporaryDirectory() as folder:  # no project's own Claude settings apply
        try:
            proc = platforms.run_isolated([claude, *ARGS], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          text=True, encoding="utf-8", cwd=folder, env=env)
        except OSError as e:
            raise RuntimeError(f"Claude Code could not be started ({e.strerror}).") from e
        try:
            out, err = proc.communicate(json.dumps(REQUEST) + "\n", timeout=timeout)
        except subprocess.TimeoutExpired as e:
            platforms.current().processes.terminate_tree(proc, force=True)  # claude and anything it started
            proc.communicate()
            raise RuntimeError("Claude Code took too long to answer.") from e
    models = parse(out)
    if models:
        return models
    if proc.returncode and (err or "").strip():
        raise RuntimeError(claude_errors.failure(proc.returncode, "", err))
    raise RuntimeError("This Claude Code does not list its models; updating it may help.")


def parse(output: str) -> list[dict]:
    for line in output.splitlines():
        try:
            found = json.loads(line)["response"]["response"]["models"]
        except (ValueError, KeyError, TypeError):
            continue
        if isinstance(found, list):
            return [m for m in found if isinstance(m, dict) and isinstance(m.get("value"), str) and m["value"]]
    return []


def choices(entries: list[dict], named: str = "") -> dict:
    """What the Settings list shows. `named` is the model your Claude Code settings ask for, if any."""
    def name(m):
        return str(m.get("displayName") or m["value"])

    models = [{"value": m["value"], "name": name(m), "description": str(m.get("description") or "")} for m in entries if m["value"] != "default"]
    if named:
        match = next((m for m in entries if m["value"] != "default" and named in (m["value"], m.get("resolvedModel"))), None)
        return {"models": models, "default": name(match) if match else named}
    own = next((m for m in entries if m["value"] == "default"), None)
    if not own:
        return {"models": models, "default": ""}
    same = next((m for m in entries if m is not own and own.get("resolvedModel") and m.get("resolvedModel") == own["resolvedModel"]), None)
    return {"models": models, "default": name(same) if same else str(own.get("description") or "").split(" · ")[0]}
