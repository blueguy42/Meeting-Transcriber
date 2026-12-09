"""Who the other people in a meeting are: their names, and the transcript lines that carry them.

The transcript writes the speakers the voice separation found as "Others 1", "Others 2"... (or A, B / I, II: the *raw labels*,
counted by how much they talk). Names for them are given by Claude (from the transcript) or by you, whose choice a later run never changes, and
transcript.md is rewritten with them. What that rewriting would lose is kept in speakers.json (see speaker_store.py): which voice every
line came from, so two speakers given one name stay two and a name can be taken back, and the history of Claude's answers and your changes.
"""

import hashlib
import os
import re
from pathlib import Path

from ..settings.model import Settings
from . import numbering, speaker_store as store
from .meeting import Meeting

LINE = re.compile(r"^(\[(\d+):(\d\d):(\d\d)(?:\.(\d+))?\]) ([^:\n]+): (.*)$")  # (the milliseconds are not there in a transcript from before they were written)
SAMPLE_MIN = 2.0  # the least: a very short line is still long enough to hear
CLEAR_GAP = 3.0  # a line is "clear" when nobody else starts talking within this many seconds of its start
CHARS_PER_SECOND = 15.0  # about how fast people speak, to tell how long a line lasts (the transcript only has where lines start)
SHORT_LINE = 12  # fewer characters than this ("Yes.") is no help in knowing a voice
MAX_NAME = 40


def scheme(meeting: Meeting, cfg: Settings) -> tuple[str, str]:
    """How this meeting's raw labels are made: (the word, how they are counted), as it was transcribed. For a meeting nothing is
    recorded about, the word of the setting counted 1, 2, 3 (every such meeting is from before there was a choice)."""
    doc = store.load(meeting, cfg.others_label)
    return (doc["label"], store.style(doc)) if doc["lines"] or doc["history"] else (cfg.others_label, numbering.DEFAULT)


def raw_label(meeting: Meeting, cfg: Settings, voice: int) -> str:
    return store.raw_of(voice, *scheme(meeting, cfg))






def parse_line(line: str) -> tuple[float, str, str] | None:
    """'[00:01:20.350] Others 3: Can I add…' -> (80.35, 'Others 3', 'Can I add…'), or None for any other line."""
    m = LINE.match(line)
    if not m:
        return None
    return int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4)) + (int(m.group(5)) / 10 ** len(m.group(5)) if m.group(5) else 0.0), m.group(6), m.group(7)


def lines(meeting: Meeting) -> list[tuple[float, str, str]]:
    """The spoken lines of the transcript: (seconds, speaker, text)."""
    if not meeting.has_transcript:
        return []
    return [p for p in map(parse_line, meeting.transcript_file.read_text().splitlines()) if p]


def saved(meeting: Meeting) -> dict:
    """The names as they stand: {raw label: {"name", "by", "evidence"?, "at"?}}."""
    return store.names(store.load(meeting))


def history(meeting: Meeting) -> list[dict]:
    return store.load(meeting)["history"]


def checked(meeting: Meeting) -> bool:
    """Has Claude read the transcript as it is now?"""
    return store.checked(store.load(meeting))


def summary_stale(meeting: Meeting) -> bool:
    return bool(store.load(meeting).get("summary_stale"))


def raw_labels(meeting: Meeting, cfg: Settings) -> list[str]:
    """The other people's raw labels in this transcript ("Others 1"...), in order, named or not."""
    names = saved(meeting)
    seen = {s for _, s, _ in lines(meeting)}
    made = scheme(meeting, cfg)
    out = [s for s in seen if store.voice_of(s, *made) is not None] + [raw for raw, e in names.items() if e.get("name") in seen]
    out += [raw for raw in line_labels(meeting, cfg) if raw]
    return sorted(dict.fromkeys(out), key=lambda s: (store.voice_of(s, *made) or 0, s))


def shown_name(names: dict, raw: str) -> str:
    return (names.get(raw) or {}).get("name") or raw


def _key(seconds: float, text: str) -> str:
    """What tells one transcript line from another, whoever it is attributed to."""
    return f"{int(seconds)}:{hashlib.sha1(text.strip().encode()).hexdigest()[:10]}"


def line_labels(meeting: Meeting, cfg: Settings) -> list[str | None]:
    """The raw label of every spoken line, in order (None: your own microphone, or a line nobody can place any more). From speakers.json; for
    a line it does not know (a meeting from before it existed, or an edited transcript) from the line itself when that is unambiguous."""
    record: dict[str, list[str]] = {}
    for key, raw in store.line_pairs(store.load(meeting, cfg.others_label)):
        record.setdefault(key, []).append(raw)
    names, made = saved(meeting), scheme(meeting, cfg)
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
        out.append(speaker if store.voice_of(speaker, *made) is not None else owners[0] if len(owners) == 1 else None)
    return out


def _runs(meeting: Meeting, labels: list[str | None], doc: dict) -> list:
    return store.runs([(_key(t, text), raw) for (t, _s, text), raw in zip(lines(meeting), labels) if raw], doc["label"], store.style(doc))


def record_lines(meeting: Meeting, cfg: Settings) -> None:
    """A transcript has just been written (every line still carries its raw label): remember which voice each line came from."""
    doc = store.prepare(meeting, cfg.others_label)
    doc["label"], doc["numbering"] = cfg.others_label, cfg.others_numbering
    made = (cfg.others_label, cfg.others_numbering)
    labels = [s if store.voice_of(s, *made) is not None else None for _t, s, _x in lines(meeting)]
    doc["lines"] = _runs(meeting, labels, doc)
    doc["history"].append({"time": store.now(), "transcribed": sorted({store.voice_of(r, *made) for r in labels if r})})
    store.save(meeting, doc)


def _rewrite(meeting: Meeting, labels: list[str | None], names: dict, fallback: dict[str, str]) -> None:
    """Write each spoken line of transcript.md under the name its raw label has now (`fallback`: {old shown name: new} for a line whose
    raw label is not known), keeping every timestamp. The file is replaced in one step."""
    path = meeting.transcript_file
    out, n = [], 0
    for line in path.read_text().splitlines():
        p = LINE.match(line)
        if p:
            raw, speaker = labels[n], p.group(6)
            n += 1
            new = shown_name(names, raw) if raw else fallback.get(speaker, speaker)
            line = f"{p.group(1)} {new}: {p.group(7)}"  # (the time is kept as it was written)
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


def _add(meeting: Meeting, cfg: Settings, entry: dict) -> None:
    """Add one entry to the history and bring transcript.md in line with the names that follow from it. A change of names after a summary
    exists marks the summary as out of date."""
    labels = line_labels(meeting, cfg)  # (as things stand, before any name changes)
    doc = store.prepare(meeting, cfg.others_label)
    if not doc["lines"]:  # a meeting from before the record: keep what can still be told, before it gets harder
        doc["lines"] = _runs(meeting, labels, doc)
    old = store.names(doc)
    doc["history"].append({"time": store.now(), **entry})
    names = store.names(doc)
    before = {raw: shown_name(old, raw) for raw in {*old, *names}}
    change = {was: shown_name(names, raw) for raw, was in before.items() if was != shown_name(names, raw)}
    # for lines whose voice is not known: only follow a name when everyone who carried it now carries the same new one
    unanimous = {was: new for was, new in change.items() if {shown_name(names, r) for r, w in before.items() if w == was} == {new}}
    if change and meeting.summaries():
        doc["summary_stale"] = True
    store.save(meeting, doc)
    if change and meeting.has_transcript:
        _rewrite(meeting, labels, names, unanimous)


def rename(meeting: Meeting, cfg: Settings, raw: str, name: str) -> None:
    """The user's choice for one speaker ('' = back to the raw label)."""
    name = clean_name(name, cfg)
    current = saved(meeting).get(raw)
    if (not name and current is None) or (current and current["name"] == name and current["by"] == "user"):
        return  # nothing to change
    _add(meeting, cfg, {"set": {**store.who(raw, *scheme(meeting, cfg)), "name": name}})


def add_claude_run(meeting: Meeting, cfg: Settings, run: dict) -> None:
    """One answer of Claude's, as judged (see speaker_store for the shape): the names it proved take effect, except over yours."""
    _add(meeting, cfg, {"claude": run})


def note_failure(meeting: Meeting, cfg: Settings, code: int, error: str) -> None:
    doc = store.prepare(meeting, cfg.others_label)
    doc["history"].append({"time": store.now(), "claude_failed": {"code": code, "error": error}})
    store.save(meeting, doc)


def who(meeting: Meeting, cfg: Settings, raw: str) -> dict:
    """How the history refers to a raw label of this meeting."""
    return store.who(raw, *scheme(meeting, cfg))


def mark_summary_current(meeting: Meeting) -> None:
    """A summary was just written from the current transcript."""
    if summary_stale(meeting):
        doc = store.prepare(meeting)
        doc.pop("summary_stale", None)
        store.save(meeting, doc)


def apply_saved(meeting: Meeting, cfg: Settings) -> None:
    """After a transcript was written afresh (with raw labels): put back the names that still hold, which are the ones you chose
    for voices that are still there."""
    names = saved(meeting)
    if names and meeting.has_transcript:
        _rewrite(meeting, line_labels(meeting, cfg), names, {})


def roster(meeting: Meeting, cfg: Settings) -> list[str]:
    """Names to suggest when someone is named by hand: the people Claude saw mentioned in the transcript, and the names already used here.
    (Only people: the words of the meeting's title or the terms in Settings are not names.)"""
    doc = store.load(meeting, cfg.others_label)
    used = [e["name"] for e in store.names(doc).values()]
    return list(dict.fromkeys(w for w in [*used, *store.people(doc)] if w and w.lower() != cfg.my_label.lower()))


# ---- the rows of the processing panel
def _lines_of(meeting: Meeting, cfg: Settings, raw: str) -> tuple[list[tuple[float, str, str]], list[bool]]:
    """All spoken lines, and for each whether it is this speaker's: by raw label, or (where that is not known) by the name shown."""
    names, spoken = saved(meeting), lines(meeting)
    who = shown_name(names, raw)
    return spoken, [label == raw if label else speaker == who for (_t, speaker, _x), label in zip(spoken, line_labels(meeting, cfg))]


def samples(meeting: Meeting, cfg: Settings, raw: str) -> list[dict]:
    """Every line this speaker says, as a stretch to listen to, the clearest first: lines with nobody else starting soon, and enough words to
    know a voice by, before the others. [{"start", "end", "text", "at", "clear"}], times in recording seconds (the system audio track
    starts a little later: see track_time). A sample lasts as long as its line (guessed from its words) but not past where somebody else starts."""
    spoken, mine = _lines_of(meeting, cfg, raw)
    found = []
    for i, (t, _speaker, text) in enumerate(spoken):
        if not mine[i]:
            continue
        nxt = next((spoken[j][0] for j in range(i + 1, len(spoken)) if not mine[j]), None)
        room = float("inf") if nxt is None else max(0.0, nxt - t)
        text = text.strip()
        length = max(SAMPLE_MIN, min(room, len(text) / CHARS_PER_SECOND + 1.0))  # (no cap: a long line plays as long as it lasts)
        found.append({"start": t, "end": t + length, "text": text if len(text) <= 400 else text[:397].rstrip() + "…",
                      "at": f"{int(t) // 60:02d}:{int(t) % 60:02d}", "clear": room >= CLEAR_GAP})
    found.sort(key=lambda x: (len(x["text"]) < SHORT_LINE, not x["clear"], -len(x["text"]), x["start"]))
    return found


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
