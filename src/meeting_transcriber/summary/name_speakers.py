"""Names for the other speakers, from the transcript: the AI (Claude or Codex) reads it (text only, no audio) and names the speakers it has proof for.

Proof means a line of the transcript that shows the name: a self-introduction, being addressed and answering, a roll call.
Whatever Claude returns is checked here before it is used: the proof must really be in the transcript, no two speakers may get the
same name (unless Claude says they are one person), and the label of the user's own microphone is never renamed.
"""

import json
import logging
import re

from .. import platforms
from ..core import claude_errors, timestamps
from ..meetings import speakers
from ..meetings.meeting import Meeting
from ..settings import config
from ..settings.model import Settings
from ..transcription.segments import title_terms
from . import codex
from .summarize import _run_claude, notes_block

log = logging.getLogger(__name__)
MAX_PROOFS = 8  # proof lines taken from Claude per speaker
MAX_REPLY = 20000  # characters of Claude's answer kept in the meeting's speaker log

PROMPT = """You are given the transcript of a meeting. Lines look like `[hh:mm:ss] Speaker: text`.
"{mine}" is the person who recorded the meeting. The other people are labelled "{one}", "{two}" and so on by a program that
tells voices apart. Your job: work out the real name of a labelled speaker, but ONLY when the transcript itself proves it. Proof is
one of these:
- the speaker introduces themselves ("Budi here", "this is Dina from finance");
- someone addresses a name ("Dina, over to you", "thanks, Budi") and the very next speaker answers as that person;
- a roll call where each person says their name in turn.
Names that are only listed below (people who may be in the meeting) help you choose between similar spellings; they are never proof
on their own. If you are not sure, leave the speaker out. Never rename "{mine}". Never give two labels the same name unless they are
clearly the same person (then list them under "same").

Answer with ONLY this JSON, nothing else:
{{"speakers": [{{"label": "{one}", "name": "Budi", "evidence": ["<a short piece copied exactly from a transcript line that proves it>", "<another, from another line>"]}}],
  "same": [["{one}", "{four}"]],
  "people": ["Budi", "Dina", "Rina"]}}
"evidence" lists every line that proves the name (up to 8), the strongest first.
"people" lists every PERSON named in the transcript, spelled as in the transcript (not products, companies, places or other terms), including people who
are mentioned but not speaking. It may be empty.

"""


def _context(meeting: Meeting, cfg: Settings) -> str:
    terms = list(dict.fromkeys([*cfg.vocabulary, *title_terms(meeting)]))
    out = ""
    if terms:
        out += "People or terms that may come up in this meeting: " + ", ".join(terms) + "\n\n"
    out += notes_block(meeting, cfg)[:3000]
    return out


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def _data(reply: str) -> dict | None:
    """The JSON object in Claude's answer, or None."""
    match = re.search(r"\{.*\}", reply, flags=re.S)
    try:
        data = json.loads(match.group()) if match else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def judge(reply: str, meeting: Meeting, cfg: Settings) -> tuple[dict[str, dict], list[dict]]:
    """Check Claude's answer. -> (accepted: {raw label: {"name", "evidence", "at"}} for the speakers that pass every check, proposals: everything
    it proposed, as kept in the history: [{"voice" (or "label"), "name", "proof": [[text, "mm:ss" | None]], "unused"?: why}])."""
    data = _data(reply)
    if data is None or not isinstance(data.get("speakers"), list):
        return {}, []
    spoken = speakers.lines(meeting)
    labels = set(speakers.raw_labels(meeting, cfg))
    text_by_line = [(t, _norm(txt)) for t, _s, txt in spoken]
    proposals: list[dict] = []
    found: dict[str, tuple[dict, dict]] = {}  # raw label -> (entry, proposal)
    for item in data["speakers"]:
        if not isinstance(item, dict):
            continue
        label, name = (str(item.get(k, "")).strip() for k in ("label", "name"))
        offered = item.get("evidence")
        offered = [str(x).strip() for x in (offered if isinstance(offered, list) else [offered]) if x and str(x).strip()][:MAX_PROOFS]
        proof = []
        for text in offered:
            ev = _norm(text)
            at = next((t for t, line in text_by_line if len(ev) >= 8 and ev in line), None)
            proof.append([text[:200], None if at is None else timestamps.minutes(at)])
        proposal = {**speakers.who(meeting, cfg, label), "name": name[:60], "proof": proof}
        proposals.append(proposal)
        try:
            name = speakers.clean_name(name, cfg)
        except ValueError as e:
            proposal["unused"] = str(e)
            continue
        good = [x for x in proof if x[1] is not None]
        why = ("not a speaker of this transcript" if label not in labels else "no name" if not name
               else "none of the proof is in the transcript" if not good else "")
        if why:
            proposal["unused"] = why
            continue
        proposal["name"] = name
        found[label] = ({"name": name, "evidence": good[0][0][:120], "at": good[0][1]}, proposal)
    same = [[x for x in group if x in found] for group in _same(data)]
    merged = {x for group in same if len(group) > 1 and len({found[x][0]["name"].lower() for x in group}) == 1 for x in group}
    count: dict[str, int] = {}
    for e, _p in found.values():
        count[e["name"].lower()] = count.get(e["name"].lower(), 0) + 1
    accepted = {}
    for label, (e, proposal) in found.items():
        if count[e["name"].lower()] == 1 or label in merged:
            accepted[label] = e
        else:  # the same name twice: neither is used
            proposal["unused"] = "the same name was proposed for another speaker"
    return accepted, proposals


def _same(data: dict) -> list[list[str]]:
    groups = data.get("same")
    return [[str(x) for x in g] for g in groups if isinstance(g, list)] if isinstance(groups, list) else []


def check(reply: str, meeting: Meeting, cfg: Settings) -> dict[str, dict]:
    """Only the names that pass every check (see judge)."""
    return judge(reply, meeting, cfg)[0]


def people(reply: str, meeting: Meeting, cfg: Settings) -> tuple[list[str], list[str]]:
    """The names of people Claude saw mentioned: (those that really appear in the transcript, at most 30: they are suggested when a speaker
    is named by hand; the rest)."""
    listed = (_data(reply) or {}).get("people")
    if not isinstance(listed, list):
        return [], []
    text = " " + _norm(" ".join(t for _t, _s, t in speakers.lines(meeting))) + " "
    found, rest = [], []
    for raw in listed:
        try:
            name = speakers.clean_name(str(raw), cfg)
        except ValueError:
            rest.append(str(raw)[:60])
            continue
        if name and f" {_norm(name)} " in text and name not in found and len(found) < 30:
            found.append(name)
        elif name and name not in found:
            rest.append(name)
    return found, rest


def _says_more(reply: str) -> bool:
    """Does the raw answer hold anything its parsed form does not (words around the JSON, other keys, entries of a wrong shape)?"""
    data = _data(reply)
    if data is None:
        return True
    around = reply[: reply.index("{")] + reply[reply.rindex("}") + 1 :]
    entries = data.get("speakers")
    return (bool(re.sub(r"```(?:json)?|\s", "", around)) or bool(set(data) - {"speakers", "same", "people"})
            or not isinstance(entries, list) or any(not isinstance(x, dict) or set(x) - {"label", "name", "evidence"} for x in entries))


def _ask_claude(claude: str, cfg: Settings, stdin: str, meeting: Meeting) -> tuple[str, int, str]:
    """-> (the answer, exit code, why there is no answer)."""
    # text in, text out: no tool exists for this run and no MCP server is loaded (your own Claude Code settings still apply in -p mode),
    # so nothing in the transcript can make it read, run or send anything
    cmd = [claude, "-p", "--tools", "", "--strict-mcp-config", "--setting-sources", "user"]  # (no CLAUDE.md from the folders)
    if cfg.claude_model:
        cmd += ["--model", cfg.claude_model]
    r = _run_claude(cmd, stdin, meeting.folder, platforms.tool_env(), timeout=600)
    if r.returncode != 0 or not r.stdout.strip():
        return "", r.returncode, claude_errors.failure(r.returncode, r.stdout, r.stderr)
    return r.stdout, r.returncode, ""


def name_speakers(meeting: Meeting, cfg: Settings) -> dict[str, dict]:
    """Ask the AI chosen in Settings, keep what checks out, write it to meta.json and transcript.md. -> what was named. Raises if it cannot be run."""
    ai = cfg.ai_provider
    exe = config.find_ai(cfg)
    if not exe:
        raise RuntimeError(f"{config.AI_PRODUCTS[ai]} was not found")
    labels = speakers.raw_labels(meeting, cfg)
    if not labels:
        return {}
    one, two, four = (speakers.raw_label(meeting, cfg, n) for n in (1, 2, 4))  # as this transcript writes them
    stdin = PROMPT.format(mine=cfg.my_label, one=one, two=two, four=four) + _context(meeting, cfg) + "Transcript:\n" + meeting.transcript_file.read_text(encoding="utf-8")
    if ai == "codex":  # no meeting file tools: text in, text out
        answer = codex.run(exe, cfg, stdin, meeting.folder, 600)
        reply, returncode, error = answer.text, answer.returncode, answer.error
    else:
        reply, returncode, error = _ask_claude(exe, cfg, stdin, meeting)
    if error:
        try:
            speakers.note_failure(meeting, cfg, returncode, error)
        except OSError:
            log.warning("Could not record the failed naming in speakers.json", exc_info=True)  # (the reason below matters more)
        raise RuntimeError(error)
    named, proposals = judge(reply, meeting, cfg)
    mentioned, unfound = people(reply, meeting, cfg)
    same = [[speakers.who(meeting, cfg, x).get("voice", x) for x in g] for g in _same(_data(reply) or {})]
    run = {"model": (cfg.codex_model if ai == "codex" else cfg.claude_model) or "default", "ai": ai, "proposals": proposals, "same": same, "people": mentioned, "people_not_found": unfound}
    if _says_more(reply):
        run["reply"] = reply[:MAX_REPLY]
    speakers.add_claude_run(meeting, cfg, run)
    log.info("Speakers of %s: %s named %d of %d (%d proposals not used)", meeting.name, config.AI_NAMES[ai], len(named), len(labels), sum(1 for p in proposals if "unused" in p))
    return named
