"""Settings and paths. User-editable files live in the settings dir, not the repo."""

import json
import os
import re
import shutil
import sys
import tomllib
from pathlib import Path

from ..core.errors import AppError
from ..core.paths import RESOURCES
from ..core import fileio
from .model import Settings



def settings_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "MeetingTranscriber"


def prompts_dir() -> Path:
    return settings_dir() / "prompts"


def defaults() -> Settings:
    return Settings()


class ConfigError(AppError):
    """config.toml cannot be read (usually a typo made by hand). The message names the line, for the user."""


def _parse(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        where = f", line {e.lineno}" if getattr(e, "lineno", None) else ""  # (lineno and msg: Python 3.14+)
        raise ConfigError(f"config.toml has an error{where}: {getattr(e, 'msg', None) or e}.") from e


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise ConfigError(f"config.toml is not UTF-8 text (byte {e.start}).") from e


def load() -> Settings:
    """The settings in config.toml; whatever it does not set keeps its default. ConfigError if the file has an error."""
    path = settings_dir() / "config.toml"
    if not path.exists():
        return Settings()
    data = _parse(_read(path))
    try:
        return Settings.from_toml(data)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"config.toml has a setting the app cannot use: {str(e).rstrip('.')}.") from e


def load_or_defaults() -> tuple[Settings, str | None]:
    """(the settings, None), or (the defaults, what is wrong) while config.toml has an error. The file is left as it is."""
    try:
        return load(), None
    except ConfigError as e:
        return defaults(), str(e)


def ensure_settings() -> None:
    """First run: copy the bundled prompts and a commented config into the settings dir."""
    sd = settings_dir()
    pd = prompts_dir()
    pd.mkdir(parents=True, exist_ok=True)
    for src in (RESOURCES / "prompts").glob("*.md"):
        dst = pd / src.name
        if not dst.exists():
            shutil.copy(src, dst)
    cfg_path = sd / "config.toml"
    if not cfg_path.exists():
        shutil.copy(RESOURCES / "config.example.toml", cfg_path)


def set_value(key: str, value) -> None:
    set_values({key: value})


def _literal(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_literal(v) for v in value) + "]"
    if isinstance(value, dict):  # an inline table (keys are our own plain words)
        return "{" + ", ".join(f"{k} = {_literal(v)}" for k, v in value.items()) + "}"
    return json.dumps(str(value), ensure_ascii=False)  # a valid TOML basic string


def set_values(updates: dict) -> None:
    """Write `key = value` pairs into config.toml in one go, editing the file in place so comments
    survive. A key's existing line (active or commented-out) is reused, else the key is added."""
    path = settings_dir() / "config.toml"
    text = _read(path) if path.exists() else ""
    try:
        _parse(text)
    except ConfigError as e:  # editing a broken file could make it worse or hide the typo: leave it for the user
        raise ConfigError(f"{e} Fix it, or use Reset to defaults in Settings, before changing settings.") from e
    lines = text.splitlines()
    if "word_groups" in updates:
        _drop(lines, "vocabulary")  # the plain list from before the groups: its words are in them now
    for key, value in updates.items():
        _set_line(lines, key, _literal(value))
    path.parent.mkdir(parents=True, exist_ok=True)
    fileio.write_text(path, "\n".join(lines) + "\n")


def _drop(lines: list[str], key: str) -> None:
    """Remove an active `key = ...` setting, also one written over several lines."""
    at = next((i for i, line in enumerate(lines) if re.match(rf"\s*{re.escape(key)}\s*=", line)), None)
    if at is None:
        return
    end = at
    while end < len(lines):  # until what was written so far is a complete value
        try:
            tomllib.loads("\n".join(lines[at : end + 1]))
            break
        except tomllib.TOMLDecodeError:
            end += 1
    del lines[at : end + 1]


def _set_line(lines: list[str], key: str, literal: str) -> None:
    new_line = f"{key} = {literal}"

    # top-level keys must stay above the first real [table] header
    table_at = next((i for i, l in enumerate(lines) if re.match(r"\s*\[", l)), len(lines))
    pat = re.compile(rf"^\s*(#\s*)?{re.escape(key)}\s*=")
    hits = [i for i in range(table_at) if pat.match(lines[i])]
    active = [i for i in hits if not lines[i].lstrip().startswith("#")]
    if hits:
        lines[(active or hits)[0]] = new_line
    else:
        at = table_at
        while at > 0 and not lines[at - 1].strip():  # tuck it under the last setting, not after the blank gap
            at -= 1
        lines.insert(at, new_line)


def reset_settings() -> bool:
    """Restore config.toml to the commented template. The old file is kept as config.toml.bak."""
    path, template = settings_dir() / "config.toml", RESOURCES / "config.example.toml"
    if path.exists():
        if path.read_text(encoding="utf-8") == template.read_text(encoding="utf-8"):
            return False
        shutil.copy(path, path.with_suffix(".toml.bak"))
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(template, path)
    return True


def list_prompts() -> list[str]:
    return sorted(p.stem for p in prompts_dir().glob("*.md"))


AI_NAMES = {"claude": "Claude", "codex": "Codex"}  # as the app says it
AI_PRODUCTS = {"claude": "Claude Code", "codex": "Codex"}  # the program it runs


def find_ai(cfg: Settings) -> str | None:
    return find_codex(cfg) if cfg.ai_provider == "codex" else find_claude(cfg)


def find_codex(cfg: Settings) -> str | None:
    if cfg.codex_path:  # (as for Claude below: a chosen path that is gone is not replaced by another)
        own = Path(cfg.codex_path).expanduser()
        return str(own) if own.is_file() and os.access(own, os.X_OK) else None
    extra = os.pathsep.join([str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"])
    found = shutil.which("codex", path=extra + os.pathsep + os.environ.get("PATH", ""))
    if found:
        return found
    # npm under nvm, then the copies the ChatGPT and Codex desktop apps ship.
    def version(p: Path):
        return [int(x) if x.isdigit() else 0 for x in p.parents[1].name.lstrip("v").split(".")]

    builds = sorted(Path.home().glob(".nvm/versions/node/*/bin/codex"), key=version, reverse=True)
    builds += [Path(app) / "Contents/Resources/codex-cli/bin/codex" for app in ("/Applications/ChatGPT.app", "/Applications/Codex.app")]
    builds += [Path("/Applications/Codex.app/Contents/Resources/codex")]
    return next((str(p) for p in builds if p.is_file() and os.access(p, os.X_OK)), None)


def find_claude(cfg: Settings) -> str | None:
    if cfg.claude_path:
        # The path chosen in Settings (as validated there: `~` allowed); gone since, it is not found, so the user is told to choose again
        # rather than the app failing on a file that is not there.
        own = Path(cfg.claude_path).expanduser()
        return str(own) if own.is_file() and os.access(own, os.X_OK) else None
    extra = os.pathsep.join(
        [str(Path.home() / ".local/bin"), str(Path.home() / ".claude/local"), "/opt/homebrew/bin", "/usr/local/bin"]
    )
    found = shutil.which("claude", path=extra + os.pathsep + os.environ.get("PATH", ""))
    if found:
        return found
    # The Claude desktop app ships a copy of the CLI.
    app_support = Path.home() / "Library/Application Support/Claude/claude-code"
    builds = sorted(
        app_support.glob("*/*/claude.app/Contents/MacOS/claude"),
        key=lambda p: [int(x) if x.isdigit() else 0 for x in p.parents[4].name.split(".")],
    )
    return str(builds[-1]) if builds else None
