"""Everything the settings window can do, validated. No UI code here, so it is easy to test.

The window sends untrusted-ish JSON (it is our own page, but input is validated anyway): only known
keys are accepted, with type and range checks, and prompt names/paths cannot escape the prompts folder.
"""

import json
import logging
import os
import re
import shutil
from pathlib import Path

from ..core import fileio
from . import claude_models, codex_models, config
from . import rules
from .rules import COMPRESSION, HOTKEY, HOTKEYS, LANGUAGES, MAX_GROUPS, MAX_WORDS, MODIFIER, PROMPT_ROOM  # noqa: F401  (also read from here)
from .model import Settings

log = logging.getLogger(__name__)

MAX_PROMPT_CHARS = 20_000
RESTART_ONLY = ("start_muted_mic", "start_muted_system")  # read when the app opens; everything else applies without a restart

# keys the window may read/write
EDITABLE = [
    "language", "model", "word_groups", "my_label", "others_label", "others_numbering", "compress_audio", "export_docx",
    "auto_summarize", "default_prompt", "hotkey_record", "hotkey_screenshot",
    "hotkey_mute_mic", "hotkey_mute_system", "hotkey_notes", "hotkey_notes_time", "use_notes", "hotkey_documents", "use_documents", "documents_ocr", "start_muted_mic", "start_muted_system", "diarize", "diarize_speakers", "name_speakers", "meetings_dir",
    "screenshot_scale", "claude_path", "claude_model", "ai_provider", "codex_path", "codex_model", "overlay_in_captures",
]


def builtin_prompts() -> list[str]:
    return sorted(p.stem for p in (config.RESOURCES / "prompts").glob("*.md"))


def _prompt_path(name: str) -> Path:
    if not re.fullmatch(r"[\w\- ]{1,40}", name or ""):
        raise ValueError("Use letters, numbers, spaces, - or _ in prompt names (40 characters max).")
    return config.prompts_dir() / f"{name}.md"


def _public(settings: Settings) -> dict:
    out = {k: getattr(settings, k) for k in EDITABLE}
    out["meetings_dir"] = str(settings.meetings_dir)
    return out


def screen_pixels() -> list[int] | None:
    """Real pixel size [width, height] of the main display; screenshot sizes are shown relative to it."""
    try:
        from AppKit import NSScreen

        s = NSScreen.mainScreen()
        f = s.backingScaleFactor()
        return [int(s.frame().size.width * f), int(s.frame().size.height * f)]
    except Exception:
        log.debug("Could not read the screen size", exc_info=True)
        return None


def claude_default() -> str:
    """The model Claude Code uses when none is asked for, if you set one (its user settings, or ANTHROPIC_MODEL); "" = its own choice."""
    named = os.environ.get("ANTHROPIC_MODEL", "")
    if not named:
        try:
            named = json.loads((Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8")).get("model") or ""
        except (OSError, ValueError, AttributeError):
            named = ""
    return named if isinstance(named, str) else ""


def models(ai: str | None = None) -> dict:
    """The models the saved Claude Code or Codex offers (`ai`: which; default the one in use). Takes a second or two: call it
    off the main thread."""
    cfg = _current()
    ai = ai or cfg.ai_provider
    exe = config.find_codex(cfg) if ai == "codex" else config.find_claude(cfg)
    if not exe:
        raise RuntimeError(f"{config.AI_PRODUCTS[ai]} was not found.")
    if ai == "codex":
        return codex_models.choices(codex_models.ask(exe), codex_models.own_choice()[0])
    return claude_models.choices(claude_models.ask(exe), claude_default())


def _current():
    """The saved settings; while config.toml has an error, the defaults (the page says so)."""
    return config.load_or_defaults()[0]


def snapshot() -> dict:
    cfg, config_error = config.load_or_defaults()
    builtin = builtin_prompts()
    prompts = [
        {"name": n, "text": (config.prompts_dir() / f"{n}.md").read_text(encoding="utf-8"), "builtin": n in builtin}
        for n in config.list_prompts()
    ]
    return {
        "values": _public(cfg),
        "defaults": _public(config.defaults()),
        "prompts": prompts,
        "screen_px": screen_pixels(),
        "claude_found": config.find_claude(cfg) or "",
        "claude_default": claude_default(),
        "codex_found": config.find_codex(cfg) or "",
        "codex_default": codex_models.own_choice()[0],
        "speech_room": PROMPT_ROOM,
        "config_error": config_error or "",
    }


def _check(key: str, v):
    """Return the cleaned value, or raise ValueError with a message for the user (the rules are in rules.py)."""
    return rules.check(key, v, prompt_exists=lambda name: _prompt_path(name).exists())


def save_values(values: dict) -> dict:
    """Validate everything first, then write once: all or nothing."""
    unknown = set(values) - set(EDITABLE)
    if unknown:
        raise ValueError(f"Unknown setting: {sorted(unknown)[0]}")
    clean = {k: _check(k, v) for k, v in values.items()}
    if any(k in clean for k in (*HOTKEYS, "my_label", "others_label")):
        current = _current()  # a changed hotkey or label must also differ from the ones not being saved
        rules.check_together(lambda k: clean.get(k, getattr(current, k)))
    config.set_values(clean)
    return snapshot()


def reset_settings() -> dict:
    config.reset_settings()
    return snapshot()


# ---- prompts
def save_prompt(name: str, text: str) -> dict:
    p = _prompt_path(name)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("A prompt can't be empty.")
    if len(text) > MAX_PROMPT_CHARS:
        raise ValueError(f"A prompt can be at most {MAX_PROMPT_CHARS} characters.")
    if not p.exists():
        raise ValueError(f'There is no prompt called "{name}".')
    fileio.write_text(p, text if text.endswith("\n") else text + "\n")
    return snapshot()


def new_prompt(name: str, text: str | None = None) -> dict:
    p = _prompt_path(name.strip())
    if p.exists():
        raise ValueError(f'A prompt called "{name}" already exists.')
    base = config.prompts_dir() / "default.md"
    fileio.write_text(p, text if text else (base.read_text(encoding="utf-8") if base.exists() else (config.RESOURCES / "prompts" / "default.md").read_text(encoding="utf-8")))
    return snapshot()


def delete_prompt(name: str) -> dict:
    if name in builtin_prompts():
        raise ValueError("Built-in prompts can't be deleted (use Reset to restore them).")
    p = _prompt_path(name)
    if not p.exists():
        raise ValueError(f'There is no prompt called "{name}".')
    if _current().default_prompt == name:
        config.set_values({"default_prompt": "default"})
    p.unlink()
    return snapshot()


def rename_prompt(old: str, new: str) -> dict:
    if old in builtin_prompts():
        raise ValueError("Built-in prompts can't be renamed.")
    src, dst = _prompt_path(old), _prompt_path(new.strip())
    if not src.exists():
        raise ValueError(f'There is no prompt called "{old}".')
    if dst.exists() and not src.samefile(dst):  # (on a disk that ignores case, "notes" -> "Notes" is the same file)
        raise ValueError(f'A prompt called "{new}" already exists.')
    src.rename(dst)
    if _current().default_prompt == old:
        config.set_values({"default_prompt": dst.stem})
    return snapshot()


def reset_prompt(name: str) -> dict:
    """Restore one built-in prompt (the edited version is kept as .md.bak)."""
    if name not in builtin_prompts():
        raise ValueError("Only built-in prompts have a default to go back to.")
    dst = _prompt_path(name)
    src = config.RESOURCES / "prompts" / f"{name}.md"
    if dst.exists() and dst.read_text(encoding="utf-8") != src.read_text(encoding="utf-8"):
        shutil.copy(dst, dst.with_suffix(".md.bak"))
    shutil.copy(src, dst)
    return snapshot()


# ---- message dispatch used by the settings window (UI-only operations live in settings_window.py)
OPS = {
    "load": lambda a: snapshot(),
    "save_values": lambda a: save_values(a["values"]),
    "reset_settings": lambda a: reset_settings(),
    "save_prompt": lambda a: save_prompt(a["name"], a["text"]),
    "new_prompt": lambda a: new_prompt(a["name"], a.get("text")),
    "delete_prompt": lambda a: delete_prompt(a["name"]),
    "rename_prompt": lambda a: rename_prompt(a["old"], a["new"]),
    "reset_prompt": lambda a: reset_prompt(a["name"]),
}
CHANGES = {"save_values", "reset_settings", "save_prompt", "new_prompt", "delete_prompt", "rename_prompt", "reset_prompt"}
