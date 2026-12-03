"""speakers.json: everything remembered about the speakers of a meeting, each fact once.

    {"version": 2,
     "label": "Others",                     voice 2 is "Others 2" in this meeting; voice 0 is a single, unnumbered "Others"
     "numbering": "letters" | "roman",      only if the voices are counted A, B or I, II ("Others B"); without it, 1, 2, 3
     "lines": [[2, ["5:9276247bd8", ...]]], runs of consecutive transcript lines by one voice ("second:hash of the words")
     "history": [...],                      oldest first; each entry is one of:
         {"time", "transcribed": [voices]}                       a transcript was written afresh
         {"time", "claude": {"model", "proposals": [{"voice", "name", "proof": [[text, "mm:ss" | null]], "unused"?: why}],
                             "same": [[voices]], "people": [...], "people_not_found": [...], "reply"?}}
         {"time", "set": {"voice", "name"}}                      your choice ("" takes the name away)
         {"time", "claude_failed": {"code", "error"}}
     "summary_stale": true}                 only while the summary predates a change of names

Nothing that follows from the history is stored: the current names, the proof shown for them, whether Claude has looked and the people to
suggest are all worked out here by reading it. ("label" replaces "voice" where Claude named something that is not a voice.)

Meetings from before this file kept the same things in meta.json, speakers.lines.json and speakers.log.json. They are read as they are, and
converted the first time something has to be written; the old files go only once the new one gives the same names and voices.
"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path

from . import numbering
from .meeting import Meeting

log = logging.getLogger(__name__)

VERSION = 2
OLD_META_KEYS = ("speakers", "people", "speakers_checked", "summary_stale")  # where this lived in meta.json before


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def empty(label: str) -> dict:
    return {"version": VERSION, "label": label, "lines": [], "history": []}


def style(doc: dict) -> str:
    """How this meeting's voices are counted (see numbering)."""
    return doc.get("numbering") or numbering.DEFAULT


def voice_of(raw: str, label: str, style: str = numbering.DEFAULT) -> int | None:
    """'Others 3' -> 3 (so is 'Others C' where voices are lettered), 'Others' -> 0, anything else -> None."""
    if raw == label:
        return 0
    return numbering.read(raw[len(label) + 1:], style) if raw.startswith(label + " ") else None


def raw_of(voice: int, label: str, style: str = numbering.DEFAULT) -> str:
    return f"{label} {numbering.write(voice, style)}" if voice else label


def who(raw: str, label: str, style: str = numbering.DEFAULT) -> dict:
    """How an event refers to a raw label."""
    voice = voice_of(raw, label, style)
    return {"label": raw} if voice is None else {"voice": voice}


def _raw(ref: dict, doc: dict) -> str | None:
    return raw_of(ref["voice"], doc["label"], style(doc)) if "voice" in ref else ref.get("label")


# ---- what follows from the history
def names(doc: dict) -> dict[str, dict]:
    """The names as they stand: {raw label: {"name", "by": "claude" | "user", "evidence"?, "at"?}}. A name you chose is never replaced by
    Claude's; transcribing again keeps only your names, for the voices that are still there."""
    label, counted, out = doc["label"], style(doc), {}
    for event in doc["history"]:
        if "transcribed" in event:
            there = {raw_of(v, label, counted) for v in event["transcribed"]}
            out = {raw: e for raw, e in out.items() if e["by"] == "user" and raw in there}
        elif "claude" in event:
            for p in event["claude"].get("proposals", []):
                if p.get("unused") or "voice" not in p:
                    continue
                raw = raw_of(p["voice"], label, counted)
                if out.get(raw, {}).get("by") == "user":
                    continue
                entry = {"name": p["name"], "by": "claude"}
                proof = next((x for x in p.get("proof", []) if x[1] is not None), next(iter(p.get("proof", [])), None))
                if proof and proof[0]:
                    entry["evidence"] = proof[0][:120]
                    if proof[1] is not None:
                        entry["at"] = proof[1]
                out[raw] = entry
        elif "set" in event:
            raw = _raw(event["set"], doc)
            if event["set"].get("name"):
                out[raw] = {"name": event["set"]["name"], "by": "user"}
            else:
                out.pop(raw, None)
    return out


def checked(doc: dict) -> bool:
    """Has Claude read the transcript as it is now?"""
    for event in reversed(doc["history"]):
        if "claude" in event:
            return True
        if "transcribed" in event:
            return False
    return False


def people(doc: dict) -> list[str]:
    """The people Claude saw mentioned, the last time it looked."""
    return next((list(e["claude"].get("people", [])) for e in reversed(doc["history"]) if "claude" in e), [])


def line_pairs(doc: dict) -> list[tuple[str, str]]:
    """[(line key, raw label)] in transcript order."""
    return [(key, raw_of(voice, doc["label"], style(doc))) for voice, keys in doc["lines"] for key in keys]


def runs(pairs: list[tuple[str, str]], label: str, style: str = numbering.DEFAULT) -> list:
    """[(line key, raw label)] -> runs of consecutive lines by one voice."""
    out: list = []
    for key, raw in pairs:
        voice = voice_of(raw, label, style)
        if voice is None:
            continue
        if out and out[-1][0] == voice:
            out[-1][1].append(key)
        else:
            out.append([voice, [key]])
    return out


# ---- reading and writing
def _json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _write(path: Path, doc: dict) -> None:
    """One line per run and per history entry: small, and still readable. The file is replaced in one step."""
    def compact(x) -> str:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"))

    parts = [f'"version":{VERSION}', f'"label":{compact(doc["label"])}']
    if style(doc) != numbering.DEFAULT:
        parts.append(f'"numbering":{compact(doc["numbering"])}')
    for key in ("lines", "history"):
        body = ",\n".join(compact(x) for x in doc[key])
        parts.append(f'"{key}":[\n{body}\n]' if body else f'"{key}":[]')
    if doc.get("summary_stale"):
        parts.append('"summary_stale":true')
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("{" + ",\n".join(parts) + "}\n")
    os.replace(tmp, path)


def read(meeting: Meeting) -> dict | None:
    """speakers.json, or None if there is none (or it is not one)."""
    d = _json(meeting.speakers_file)
    ok = isinstance(d, dict) and d.get("version") == VERSION and isinstance(d.get("lines"), list) and isinstance(d.get("history"), list)
    return d if ok else None


def load(meeting: Meeting, label: str = "Others") -> dict:
    """What is known about a meeting's speakers, wherever it is kept. Never writes."""
    return read(meeting) or from_old_files(meeting, label) or empty(label)


def save(meeting: Meeting, doc: dict) -> None:
    _write(meeting.speakers_file, doc)


def prepare(meeting: Meeting, label: str = "Others") -> dict:
    """The document, ready to be changed and saved: older files are converted first; a speakers.json that cannot be read is set aside."""
    doc = read(meeting)
    if doc is not None:
        return doc
    if meeting.speakers_file.exists():
        os.replace(meeting.speakers_file, meeting.speakers_file.with_name(meeting.speakers_file.name + ".damaged"))
    doc = from_old_files(meeting, label)
    if doc is None:
        return empty(label)
    save(meeting, doc)
    _remove_old(meeting, doc)
    return doc


# ---- the earlier layout: meta.json + speakers.lines.json + speakers.log.json
def _old(meeting: Meeting) -> tuple[dict, list, list]:
    """-> (meta.json's speaker fields, [(line key, raw label)], log events)."""
    meta = _json(meeting.meta_file)
    fields = {k: meta[k] for k in OLD_META_KEYS if k in meta} if isinstance(meta, dict) else {}
    listed, logged = _json(meeting.old_speaker_lines_file), _json(meeting.old_speakers_log_file)
    pairs = [tuple(x) for x in listed.get("lines", [])] if isinstance(listed, dict) else []
    return fields, pairs, logged.get("events", []) if isinstance(logged, dict) else []


def _claude_event(time, model=None, proposals=(), people_seen=(), reply=None) -> dict:
    run = {"model": model, "proposals": list(proposals), "same": [], "people": list(people_seen), "people_not_found": []}
    if reply:
        run["reply"] = reply
    return {"time": time, "claude": run}


def _old_proposals(event: dict, label: str) -> list:
    out: dict[tuple, dict] = {}
    for x in event.get("proofs", []):
        p = out.setdefault((x.get("label"), x.get("name")), {**who(x.get("label", ""), label), "name": x.get("name"), "proof": []})
        p["proof"].append([x.get("text", ""), x.get("at")])
    for raw, e in (event.get("accepted") or {}).items():
        out.setdefault((raw, e["name"]), {**who(raw, label), "name": e["name"], "proof": [[e.get("evidence", ""), e.get("at")]]})
    for r in event.get("rejected", []):
        p = out.setdefault((r.get("label"), r.get("name")), {**who(r.get("label", ""), label), "name": r.get("name"), "proof": []})
        p["unused"] = r.get("why") or "not used"
    return list(out.values())


def from_old_files(meeting: Meeting, label: str = "Others") -> dict | None:
    """The same document built from the earlier files, or None if they say nothing about speakers. Whatever the log cannot explain about the
    names in meta.json (which are what counts) is added as entries without a time."""
    fields, pairs, events = _old(meeting)
    if not (fields or pairs or events):
        return None
    wanted = fields.get("speakers") or {}
    known = [raw for _k, raw in pairs] or list(wanted)
    if known:
        label = re.sub(r" \d+$", "", known[0])
    history: list = []
    retranscribed: dict = {}  # time -> the entry made for the "kept" / "dropped" events of one new transcription
    for e in events:
        time, kind = e.get("time"), e.get("event")
        if kind == "claude":
            history.append(_claude_event(time, e.get("model"), _old_proposals(e, label), e.get("people", []), e.get("reply")))
        elif kind == "claude failed":
            history.append({"time": time, "claude_failed": {"code": e.get("code"), "error": e.get("error")}})
        elif kind == "name" and e.get("by") == "user":
            history.append({"time": time, "set": {**who(e["label"], label), "name": "" if e.get("to") == e["label"] else e.get("to", "")}})
        elif kind in ("kept", "dropped"):
            if time not in retranscribed:
                retranscribed[time] = {"time": time, "transcribed": []}
                history.append(retranscribed[time])
            if kind == "kept":
                retranscribed[time]["transcribed"] = sorted(v for v in (voice_of(r, label) for r in e.get("names", {})) if v is not None)
    doc = {"version": VERSION, "label": label, "lines": runs(pairs, label), "history": history}
    everyone = sorted({v for v in (voice_of(r, label) for r in [*known, *wanted]) if v is not None})
    looked, seen = bool(fields.get("speakers_checked")), fields.get("people")
    if checked(doc) and not looked:
        history.append({"time": None, "transcribed": everyone})
    elif not looked and seen is not None and seen != people(doc):
        history += [_claude_event(None, people_seen=seen), {"time": None, "transcribed": everyone}]
    have = names(doc)
    claimed, cleared, yours = [], [], []  # what Claude named and what you set that the log does not explain
    for raw in dict.fromkeys([*wanted, *have]):
        want, got = wanted.get(raw), have.get(raw)
        if want and got and all(want.get(k) == got.get(k) for k in ("name", "by", "evidence", "at")):
            continue
        if want is None or want.get("by") == "user":
            yours.append({"time": None, "set": {**who(raw, label), "name": want["name"] if want else ""}})
        else:
            if got and got["by"] == "user":
                cleared.append({"time": None, "set": {**who(raw, label), "name": ""}})
            proof = [[want["evidence"], want.get("at")]] if want.get("evidence") else []
            claimed.append({**who(raw, label), "name": want["name"], "proof": proof})
    if claimed or (looked and (not checked(doc) or (seen is not None and seen != people(doc)))):  # one entry: the people are listed once
        history += [*cleared, _claude_event(None, proposals=claimed, people_seen=seen if seen is not None else people(doc))]
    history += yours
    if fields.get("summary_stale"):
        doc["summary_stale"] = True
    return doc


def _remove_old(meeting: Meeting, doc: dict) -> None:
    """Delete the earlier files and meta.json's speaker fields, once speakers.json is seen to say the same. Otherwise they stay."""
    fields, pairs, _events = _old(meeting)
    back = read(meeting)
    same = (back is not None and line_pairs(back) == pairs
            and {r: (e["name"], e["by"]) for r, e in names(back).items()} == {r: (e.get("name"), e.get("by")) for r, e in (fields.get("speakers") or {}).items()}
            and bool(back.get("summary_stale")) == bool(fields.get("summary_stale")))
    if not same:
        log.warning("The speaker files of %s were converted but not all of it could be confirmed: the old files are kept", meeting.name)
        return
    if fields:
        meta = meeting.read_meta()
        for key in OLD_META_KEYS:
            meta.pop(key, None)
        meeting.write_meta(meta)
    meeting.old_speaker_lines_file.unlink(missing_ok=True)
    meeting.old_speakers_log_file.unlink(missing_ok=True)
