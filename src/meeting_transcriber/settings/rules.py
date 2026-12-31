"""The allowed values of the settings, kept with the settings so every part checks against the same rules: the Settings
page before it saves, and loading config.toml (a value the page would refuse is an error in the file too)."""

import os
import re
from collections.abc import Callable
from pathlib import Path

NUMBERING_STYLES = ("numbers", "letters", "roman")  # how the other people are counted: Others 1 / Others A / Others I
DEFAULT_NUMBERING = "numbers"
PROMPT_ROOM = 600  # characters of names and terms the speech model's hint holds (Whisper's prompt window is about 224 tokens)

LANGUAGES = {"auto", "id", "en"}
COMPRESSION = {"aac", "flac", "off"}
MODIFIER = r"<(?:ctrl|alt|shift|cmd)>"
HOTKEYS = ("hotkey_record", "hotkey_notes", "hotkey_screenshot", "hotkey_documents", "hotkey_mute_mic", "hotkey_mute_system")  # global: must all differ
HOTKEY = re.compile(rf"^(?:{MODIFIER}\+)+(?:[a-z0-9]|<f(?:[1-9]|1[0-9]|20)>)$")
MAX_GROUPS, MAX_WORDS = 30, 200  # word groups, and words in one group
SWITCHES = ("export_docx", "auto_summarize", "start_muted_mic", "start_muted_system", "diarize", "name_speakers", "overlay_in_captures",
            "use_notes", "use_documents", "documents_ocr")


def check(key: str, v, prompt_exists: Callable[[str], bool] | None = None, on_disk: bool = True):
    """The cleaned value, or ValueError with a message for the user.

    on_disk=False leaves out what depends on files that may come and go (the model folder, the Claude path, the default
    prompt): a file that is gone later is noticed where it is used, and does not make the rest of config.toml wrong.
    prompt_exists: how to tell that a prompt of that name is there (needed for default_prompt when on_disk)."""
    def text(max_len, allow_empty=False):
        if not isinstance(v, str) or (not v.strip() and not allow_empty) or len(v) > max_len or "\n" in v:
            raise ValueError(f"{key}: expected a short single-line text.")
        return v.strip()

    if key == "language":
        if v not in LANGUAGES:
            raise ValueError("language must be auto, id or en.")
        return v
    if key == "compress_audio":
        if v not in COMPRESSION:
            raise ValueError("compress_audio must be aac, flac or off.")
        return v
    if key in SWITCHES:
        if not isinstance(v, bool):
            raise ValueError(f"{key} must be on or off.")
        return v
    if key == "model":
        v = text(120)
        if not re.fullmatch(r"[\w.\-]+/[\w.\-]+", v) and on_disk and not Path(v).expanduser().exists():
            raise ValueError("model must look like owner/name (a Hugging Face repo) or be a folder.")
        return v
    if key == "others_numbering":
        if v not in NUMBERING_STYLES:
            raise ValueError("others_numbering must be numbers, letters or roman.")
        return v
    if key == "word_groups":
        return word_groups(v)
    if key in ("my_label", "others_label"):
        return text(30)
    if key in HOTKEYS or key == "hotkey_notes_time":
        v = text(60).lower()
        if not HOTKEY.match(v):
            raise ValueError("hotkeys need at least one modifier (ctrl, alt, shift, cmd) plus a key.")
        return v
    if key == "default_prompt":
        if on_disk:
            if prompt_exists is None or not prompt_exists(v):
                raise ValueError(f'There is no prompt called "{v}".')
            return v
        return text(40)
    if key == "meetings_dir":
        p = Path(text(500)).expanduser()
        if not p.is_absolute():
            raise ValueError("The meetings folder must be an absolute path.")
        return str(v).strip()
    if key == "diarize_speakers":
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 12:
            raise ValueError("The number of speakers must be Auto (0) or a whole number up to 12.")
        return v
    if key == "screenshot_scale":
        if isinstance(v, bool) or not isinstance(v, int) or not 10 <= v <= 100:
            raise ValueError("Screenshot size must be a whole percentage between 10 and 100.")
        return v
    if key == "claude_path":
        v = text(500, allow_empty=True)
        if v and on_disk and not (Path(v).expanduser().is_file() and os.access(Path(v).expanduser(), os.X_OK)):  # (X_OK is true for a folder too)
            raise ValueError("That Claude path is not an executable file.")
        return v
    if key in ("claude_model", "codex_model"):
        return text(60, allow_empty=True)
    if key == "codex_path":
        v = text(500, allow_empty=True)
        if v and on_disk and not (Path(v).expanduser().is_file() and os.access(Path(v).expanduser(), os.X_OK)):
            raise ValueError("That Codex path is not an executable file.")
        return v
    if key == "ai_provider":
        if v not in ("claude", "codex"):
            raise ValueError("The AI must be claude or codex.")
        return v
    if key in ("allowed_languages", "vocabulary"):  # (not on the Settings page: only in config.toml)
        if not isinstance(v, (list, tuple)) or not all(isinstance(x, str) and 0 < len(x.strip()) <= 60 and "\n" not in x for x in v):
            raise ValueError(f"{key} must be a list of short texts.")
        return [x.strip() for x in v]
    raise ValueError(f"Unknown setting: {key}")


def word_groups(v) -> list[dict]:
    if not isinstance(v, (list, tuple)) or len(v) > MAX_GROUPS:
        raise ValueError(f"Names and terms: at most {MAX_GROUPS} groups.")
    out, seen = [], set()
    for g in v:
        if not isinstance(g, dict) or not isinstance(g.get("on"), bool) or not isinstance(g.get("words"), (list, tuple)):
            raise ValueError("Names and terms: a group needs a name, whether it is ticked, and its words.")
        name = g.get("name", "").strip() if isinstance(g.get("name"), str) else ""
        if not name or len(name) > 40 or "\n" in name:
            raise ValueError("A group's name is 1 to 40 characters.")
        if name.lower() in seen:
            raise ValueError(f"There are two groups called “{name}”.")
        seen.add(name.lower())
        words = g["words"]
        if len(words) > MAX_WORDS or not all(isinstance(x, str) and 0 < len(x.strip()) <= 60 and "\n" not in x for x in words):
            raise ValueError(f"“{name}”: up to {MAX_WORDS} short words or names.")
        out.append({"name": name, "on": g["on"], "words": list(dict.fromkeys(x.strip() for x in words))})
    return out


def check_together(get: Callable[[str], object]) -> None:
    """The rules between settings, ValueError if one is broken. get(key) -> the value that setting will have."""
    keys = [get(k) for k in HOTKEYS]
    if len(set(keys)) < len(keys):
        raise ValueError("The hotkeys must all be different.")
    if get("my_label") == get("others_label"):  # equal labels would merge both speakers' transcripts into one
        raise ValueError("The two speaker labels must be different.")
