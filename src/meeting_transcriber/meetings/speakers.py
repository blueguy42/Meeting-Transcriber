"""Who the other people in a meeting are: their names, kept in meta.json, and the transcript lines that carry them.

The transcript writes the speakers the voice separation found as "Others 1", "Others 2"... (the *raw labels*, numbered by how
much they talk). A name for one is kept in meta.json under "speakers":

    "speakers": {"Others 1": {"name": "Budi", "by": "claude", "evidence": "Budi here, I'll cover the budget", "at": "00:06"},
                 "Others 3": {"name": "Rina", "by": "user"}}

and transcript.md is written with the names. Two files keep what that rewriting would otherwise lose: speakers.lines.json remembers the raw
label of every line of the other people (so two speakers given one name stay two, and a name can be taken back), and speakers.log.json is
the history: every answer of Claude's with all the proof it offered (used or not), and every change of a name. "by" says who chose it: Claude (from the transcript) or the user, whose choice a later
run never changes. A raw label with no entry is simply not named yet. meta.json also remembers "speakers_checked" (Claude looked) and
"summary_stale" (the names changed after the summary was written).
"""

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

from ..settings.model import Settings
from .meeting import Meeting

LINE = re.compile(r"^\[(\d+):(\d\d):(\d\d)\] ([^:\n]+): (.*)$")
SAMPLE_SECONDS = 6.0  # how much of a voice one sample plays
SAMPLES = 3  # how many samples a speaker offers
MAX_NAME = 40
MAX_EVENTS = 300  # the history keeps this many entries per meeting


def _raw_pattern(cfg: Settings) -> re.Pattern:
    return re.compile(rf"^{re.escape(cfg.others_label)}( \d+)?$")


def parse_line(line: str) -> tuple[float, str, str] | None:
    """'[00:01:20] Others 3: Can I add…' -> (80.0, 'Others 3', 'Can I add…'), or None for any other line."""
    m = LINE.match(line)
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)), m.group(4), m.group(5)


def lines(meeting: Meeting) -> list[tuple[float, str, str]]:
    """The spoken lines of the transcript: (seconds, speaker, text)."""
    if not meeting.has_transcript:
        return []
    return [p for p in map(parse_line, meeting.transcript_file.read_text().splitlines()) if p]


def saved(meeting: Meeting) -> dict:
    """The names in meta.json: {raw label: {"name", "by", ...}}."""
    try:
        return dict(meeting.read_meta().get("speakers") or {})
    except (OSError, ValueError):
        return {}


def raw_labels(meeting: Meeting, cfg: Settings) -> list[str]:
    """The other people's raw labels in this transcript ("Others 1"...), in order, named or not."""
    names = saved(meeting)
    seen = {s for _, s, _ in lines(meeting)}
    pattern = _raw_pattern(cfg)
    out = [s for s in seen if pattern.match(s)] + [raw for raw, e in names.items() if e.get("name") in seen]
    out += [raw for raw in line_labels(meeting, cfg) if raw]
    return sorted(dict.fromkeys(out), key=lambda s: (int(re.search(r"\d+$", s).group()) if re.search(r"\d+$", s) else 0, s))


def shown_name(names: dict, raw: str) -> str:
    return (names.get(raw) or {}).get("name") or raw


def _write_json(path: Path, data) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.replace(tmp, path)


def _key(seconds: float, text: str) -> str:
    """What tells one transcript line from another, whoever it is attributed to."""
    return f"{int(seconds)}:{hashlib.sha1(text.strip().encode()).hexdigest()[:10]}"


def _recorded(meeting: Meeting) -> dict[str, list[str]]:
    """speakers.lines.json: {line key: [raw label, ...] in transcript order} (the same words in the same second can occur twice)."""
    try:
        listed = json.loads(meeting.speaker_lines_file.read_text())["lines"]
        out: dict[str, list[str]] = {}
        for key, raw in listed:
            out.setdefault(key, []).append(raw)
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def line_labels(meeting: Meeting, cfg: Settings) -> list[str | None]:
    """The raw label of every spoken line, in order (None: your own microphone, or a line nobody can place any more). From the record; for a
    line it does not know (a meeting from before it existed, or an edited transcript) from the line itself when that is unambiguous."""
    record, names, pattern = _recorded(meeting), saved(meeting), _raw_pattern(cfg)
    out = []
    for t, speaker, text in lines(meeting):
        if speaker == cfg.my_label:
            out.append(None)
            continue
        known = record.get(_key(t, text))
        if known:
            out.append(known.pop(0))
            continue
        owners = [raw for raw, e in names.items() if e.get("name") == speaker]
        out.append(speaker if pattern.match(speaker) else owners[0] if len(owners) == 1 else None)
    return out


def record_lines(meeting: Meeting, cfg: Settings, labels: list[str | None] | None = None) -> None:
    """Write speakers.lines.json. Called when a transcript has just been written (every line still carries its raw label), or with the
    `labels` worked out for an older meeting before its names are changed for the first time."""
    spoken = lines(meeting)
    if labels is None:
        pattern = _raw_pattern(cfg)
        labels = [s if pattern.match(s) else None for _t, s, _x in spoken]
    listed = [[_key(t, text), raw] for (t, _s, text), raw in zip(spoken, labels) if raw]
    _write_json(meeting.speaker_lines_file, {"version": 1, "lines": listed})


def log_event(meeting: Meeting, event: str, **data) -> None:
    """Append to speakers.log.json. The history is worth keeping but never worth failing for."""
    try:
        try:
            events = json.loads(meeting.speakers_log_file.read_text())["events"]
        except (OSError, ValueError, KeyError, TypeError):
            events = []
        events.append({"time": datetime.now().isoformat(timespec="seconds"), "event": event, **data})
        _write_json(meeting.speakers_log_file, {"events": events[-MAX_EVENTS:]})
    except OSError:
        pass


def history(meeting: Meeting) -> list[dict]:
    try:
        return list(json.loads(meeting.speakers_log_file.read_text())["events"])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _rewrite(meeting: Meeting, labels: list[str | None], names: dict, fallback: dict[str, str]) -> None:
    """Write each spoken line of transcript.md under the name its raw label has now (`fallback`: {old shown name: new} for a line whose
    raw label is not known), keeping every timestamp. The file is replaced in one step."""
    path = meeting.transcript_file
    out, n = [], 0
    for line in path.read_text().splitlines():
        p = LINE.match(line)
        if p:
            raw, speaker = labels[n], p.group(4)
            n += 1
            new = shown_name(names, raw) if raw else fallback.get(speaker, speaker)
            line = f"[{p.group(1)}:{p.group(2)}:{p.group(3)}] {new}: {p.group(5)}"
        out.append(line)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(out) + "\n")
    os.replace(tmp, path)


def clean_name(raw: str, cfg: Settings) -> str:
    name = re.sub(r"\s+", " ", raw or "").strip().strip(":")
    if len(name) > MAX_NAME:
        raise ValueError(f"A name can be at most {MAX_NAME} characters.")
    if name and name.lower() == cfg.my_label.lower():
        raise ValueError(f"“{name}” is the label of your own microphone. Choose another name.")
    return name


def set_names(meeting: Meeting, cfg: Settings, wanted: dict[str, dict]) -> None:
    """Give raw labels their names: {raw label: {"name", "by", "evidence"?, "at"?}}. An empty name takes the label's name away again.
    Names a user chose are not replaced by Claude's. Rewrites transcript.md, notes that the summary is out of date, and logs each change."""
    meta = meeting.read_meta()
    names = dict(meta.get("speakers") or {})
    labels = line_labels(meeting, cfg)  # (as things stand, before any name changes)
    if meeting.has_transcript and not meeting.speaker_lines_file.exists():
        record_lines(meeting, cfg, labels)  # a meeting from before the record: keep what can still be told, before it gets harder
    before = {raw: shown_name(names, raw) for raw in set(wanted) | set(names)}
    changes = []
    for raw, entry in wanted.items():
        name = clean_name(entry.get("name", ""), cfg)
        if entry.get("by") == "claude" and (names.get(raw) or {}).get("by") == "user":
            continue
        if name:
            names[raw] = {**{k: v for k, v in entry.items() if k != "name"}, "name": name}
        else:
            names.pop(raw, None)
        if before.get(raw, raw) != shown_name(names, raw):
            changes.append({"label": raw, "from": before.get(raw, raw), "to": shown_name(names, raw), "by": entry.get("by")})
    change = {old: shown_name(names, raw) for raw, old in before.items() if old != shown_name(names, raw)}
    # for lines whose voice is not known: only follow a name when everyone who carried it now carries the same new one
    unanimous = {old: new for old, new in change.items() if {shown_name(names, r) for r, was in before.items() if was == old} == {new}}
    if change and meeting.has_transcript:
        _rewrite(meeting, labels, names, unanimous)
    meta["speakers"] = names
    if change and meeting.summaries():
        meta["summary_stale"] = True
    meeting.write_meta(meta)
    for c in changes:
        log_event(meeting, "name", **c)


def rename(meeting: Meeting, cfg: Settings, raw: str, name: str) -> None:
    """The user's choice for one speaker ('' = back to the raw label)."""
    set_names(meeting, cfg, {raw: {"name": name, "by": "user"}})


def mark_checked(meeting: Meeting, people: list[str] | None = None) -> None:
    """Claude has read this transcript. `people` are the names of people it saw mentioned: they are suggested when a speaker is named by hand."""
    meta = meeting.read_meta()
    meta["speakers_checked"] = True
    if people is not None:
        meta["people"] = people
    meeting.write_meta(meta)


def mark_summary_current(meeting: Meeting) -> None:
    """A summary was just written from the current transcript."""
    try:
        meta = meeting.read_meta()
    except (OSError, ValueError):
        return
    if meta.pop("summary_stale", None):
        meeting.write_meta(meta)


def apply_saved(meeting: Meeting, cfg: Settings) -> None:
    """After a transcript was written afresh (with raw labels): put back the names the user chose, for the speakers still there.
    Claude's names are dropped (it looks again); so is anything that no longer fits, e.g. fewer speakers than before."""
    try:
        meta = meeting.read_meta()
    except (OSError, ValueError):
        return
    old = meta.get("speakers") or {}
    # by voice, not by the name shown: this can run again over a transcript that already carries your names (a paused naming step)
    present = {s for _, s, _ in lines(meeting)} | {raw for raw in line_labels(meeting, cfg) if raw}
    keep = {raw: e for raw, e in old.items() if e.get("by") == "user" and raw in present}
    if old != keep or meta.get("speakers_checked"):
        meta["speakers"] = keep
        meta.pop("speakers_checked", None)
        meeting.write_meta(meta)
    if keep and meeting.has_transcript:
        _rewrite(meeting, line_labels(meeting, cfg), keep, {})
        log_event(meeting, "kept", names={raw: e["name"] for raw, e in keep.items()})
    dropped = {raw: e.get("name") for raw, e in old.items() if raw not in keep}
    if dropped:
        log_event(meeting, "dropped", names=dropped, why="the meeting was transcribed again")


def roster(meeting: Meeting, cfg: Settings) -> list[str]:
    """Names to suggest when someone is named by hand: the people Claude saw mentioned in the transcript, and the names already used here.
    (Only people: the words of the meeting's title or the terms in Settings are not names.)"""
    try:
        seen = list(meeting.read_meta().get("people") or [])
    except (OSError, ValueError):
        seen = []
    used = [e["name"] for e in saved(meeting).values() if e.get("name")]
    return list(dict.fromkeys(w for w in [*used, *seen] if w and w.lower() != cfg.my_label.lower()))


# ---- the rows of the processing panel
def _lines_of(meeting: Meeting, cfg: Settings, raw: str) -> tuple[list[tuple[float, str, str]], list[bool]]:
    """All spoken lines, and for each whether it is this speaker's: by raw label, or (where that is not known) by the name shown."""
    names, spoken = saved(meeting), lines(meeting)
    who = shown_name(names, raw)
    return spoken, [label == raw if label else speaker == who for (_t, speaker, _x), label in zip(spoken, line_labels(meeting, cfg))]


def samples(meeting: Meeting, cfg: Settings, raw: str, limit: int = SAMPLES) -> list[dict]:
    """A few places to hear a speaker: the longer lines, where nobody else starts talking within the sample.
    [{"start", "end", "text", "at"}], times in recording seconds (the system audio track starts a little later: see track_time)."""
    spoken, mine = _lines_of(meeting, cfg, raw)
    found = []
    for i, (t, _speaker, text) in enumerate(spoken):
        if not mine[i]:
            continue
        nxt = next((spoken[j][0] for j in range(i + 1, len(spoken)) if not mine[j]), None)
        room = SAMPLE_SECONDS if nxt is None else min(SAMPLE_SECONDS, nxt - t)
        found.append((len(text) if room >= 2.0 else 0, t, min(room, SAMPLE_SECONDS), text))
    found.sort(key=lambda x: (-x[0], x[1]))
    out = []
    for score, t, length, text in found[:limit]:
        if score == 0 and out:
            break
        text = text.strip()
        out.append({"start": t, "end": t + max(length, 1.0), "text": text if len(text) <= 90 else text[:87].rstrip() + "…",
                    "at": f"{int(t) // 60:02d}:{int(t) % 60:02d}"})
    return out


def track_time(meeting: Meeting, seconds: float) -> float:
    """Recording seconds -> seconds into the system audio track."""
    try:
        return max(seconds - float(meeting.read_meta().get("system_offset", 0.0)), 0.0)
    except (OSError, ValueError):
        return max(seconds, 0.0)


def audio_file(meeting: Meeting) -> Path | None:
    """The system audio track as it is kept (WAV, or compressed after transcribing), if it is still there."""
    for ext in ("wav", "m4a", "flac"):
        p = meeting.audio_dir / f"system.{ext}"
        if p.exists():
            return p
    return None


def rows(meeting: Meeting, cfg: Settings) -> list[dict]:
    """What the panel shows for a finished meeting: one row per other speaker (empty when the transcript has none)."""
    names = saved(meeting)
    out = []
    for raw in raw_labels(meeting, cfg):
        entry = names.get(raw) or {}
        out.append({"label": raw, "name": entry.get("name"), "by": entry.get("by"), "evidence": entry.get("evidence"),
                    "lines": sum(_lines_of(meeting, cfg, raw)[1]), "samples": samples(meeting, cfg, raw)})
    return out
