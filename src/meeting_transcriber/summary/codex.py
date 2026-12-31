"""Run Codex for one request, allowed to do nothing but read what the request hands it.

Codex can by default run commands, edit files and browse. A sentence planted in a meeting must not be able to use any of that,
so for each run: its tools are switched off (also in the model catalog, which otherwise keeps a file-editing tool), its
sandbox can read no user file, your Codex config, MCP servers, plugins and project instructions are not loaded, and the only
extra tools are the app's own two for this meeting's screenshots and documents. Your sign-in and your own global AGENTS.md
still apply, as your user settings do for Claude Code.
"""

import json
import logging
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import platforms
from ..core import codex_errors
from ..settings import codex_models
from ..settings.model import Settings
from . import process

log = logging.getLogger(__name__)

FILES_SERVER = Path(__file__).resolve().parents[1] / "integrations" / "meeting_files_server.py"
DISABLED = ("shell_tool", "unified_exec", "multi_agent", "apps", "plugins", "hooks", "image_generation", "browser_use",
            "browser_use_external", "computer_use", "in_app_browser", "goals", "sleep_tool", "tool_suggest", "remote_plugin",
            "skill_mcp_dependency_install", "shell_snapshot", "view_image", "workspace_dependencies",
            "unbounded_connection_retries")  # (the last: without a network, fail instead of waiting for ever)
# What each entry of the model catalog is set to, so that no model brings a tool of its own.
NO_MODEL_TOOLS = {"apply_patch_tool_type": None, "shell_type": "disabled", "experimental_supported_tools": [],
                  "multi_agent_version": None, "tool_mode": None, "supports_search_tool": False,
                  "deferred_message_user_tools": False}
NEVER = ("command_execution", "file_change", "web_search")  # items that would mean a lock above did not hold


@dataclass(frozen=True)
class Result:
    returncode: int
    text: str  # the answer
    error: str  # why there is none, in words for the user ("" when there is an answer)


def _toml(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # (a JSON string is a TOML string: paths with quotes survive)


def _locked_catalog(codex: str, folder: Path, env: dict) -> Path:
    r = process.run([codex, "debug", "models"], "", folder, env, 60, "Codex")
    try:
        catalog = json.loads(r.stdout)
        for entry in catalog["models"]:
            entry.update(NO_MODEL_TOOLS)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        why = codex_errors.failure(r.returncode, "", r.stderr) if r.returncode else "Update Codex and try again."
        raise RuntimeError(f"Codex did not give its list of models, which the app needs to run it safely. {why}") from e
    path = folder / "models.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    return path


def command(codex: str, cfg: Settings, meeting: Path, catalog: Path, answer: Path, tools: tuple) -> list[str]:
    cmd = [codex, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--strict-config",
           "--web-search", "disabled", "--no-subagents", "--no-read-memories", "--json", "--color", "never"]
    for feature in DISABLED:
        cmd += ["--disable", feature]
    settings = ['approval_policy="never"', "project_doc_max_bytes=0", "include_permissions_instructions=false",
                "include_apps_instructions=false", "include_environment_context=false", "skills.include_instructions=false",
                "skills.bundled.enabled=false", f"model_catalog_json={_toml(str(catalog))}",
                'default_permissions="meeting"', 'permissions.meeting.filesystem={":minimal"="read"}']
    if tools:
        args = ", ".join(_toml(x) for x in ("-I", "-B", str(FILES_SERVER), str(meeting)))
        settings.append(f"mcp_servers.meeting={{command={_toml(sys.executable)},args=[{args}],default_tools_approval_mode=\"approve\","
                        f"enabled_tools=[{', '.join(_toml(t) for t in tools)}],required=true,startup_timeout_sec=30}}")
    for setting in settings:
        cmd += ["-c", setting]
    # Your Codex config is not loaded, so its model and reasoning effort are passed on by hand.
    own_model, own_effort = codex_models.own_choice()
    model = cfg.codex_model or own_model
    if model:
        cmd += ["--model", model]
    if own_effort and model == own_model:  # (a model picked in the app keeps its own default effort)
        cmd += ["--effort", own_effort]
    return cmd + ["-C", str(meeting), "-o", str(answer), "-"]


def _broke_out(stdout: str) -> bool:
    for line in stdout.splitlines():
        try:
            if json.loads(line)["item"]["type"] in NEVER:
                return True
        except (ValueError, KeyError, TypeError):
            continue
    return False


def run(codex: str, cfg: Settings, stdin: str, meeting: Path, timeout: float, tools: tuple = ()) -> Result:
    """Ask Codex. `tools` are the meeting file tools this request may use ("view_screenshot", "read_document")."""
    env = platforms.tool_env()
    # (an npm-installed codex is a script that needs the node next to it, which an app opened from Finder does not find)
    env["PATH"] = f"{env.get('PATH', '')}:{Path(codex).parent}"
    meeting = Path(meeting).resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        answer = folder / "answer.txt"
        cmd = command(codex, cfg, meeting, _locked_catalog(codex, folder, env), answer, tools)
        r = process.run(cmd, stdin, meeting, env, timeout, "Codex")
        if _broke_out(r.stdout):
            return Result(r.returncode, "", "Codex used a tool it should not have, so its answer was thrown away. Update the app, or use Claude in Settings.")
        text = answer.read_text(encoding="utf-8") if r.returncode == 0 and answer.exists() else ""
    if not text.strip():
        return Result(r.returncode, "", codex_errors.failure(r.returncode, r.stdout, r.stderr))
    return Result(r.returncode, text, "")
