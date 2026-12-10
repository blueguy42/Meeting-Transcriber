"""Transcribing a whole meeting: both tracks, echo, speakers, screenshots and the markdown transcript. Mic = "Me", system audio = "Others"."""

import re
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np

from ..core import fileio
from ..meetings import speakers
from ..meetings.audio import find_track
from ..meetings.meeting import Meeting
from ..core.control import Stopped
from ..core.progress import speakers_failed, speakers_found, speech_found, transcribing
from ..settings.model import Settings
from .analysis import align, envelope, estimate_lags, FPS, is_echo, load_wav, muted_frames, SILENT_RMS, speech_regions, speech_threshold, SR, unmuted
from .checkpoint import Checkpoint
from .decoding import transcribe_regions
from .engine import engine_for
from .segments import drop_echo, fmt_ts, label_speakers, merge_segments, mute_events, pause_events, title_terms


def transcribe_meeting(meeting: Meeting, cfg: Settings, progress=lambda msg: None) -> Path:
    """Transcribe both tracks (and tell the speakers apart). A pause leaves a checkpoint (see Checkpoint) that the next
    call continues from; a finished transcription removes it."""
    ck = Checkpoint(meeting)
    try:
        out = _transcribe_meeting(meeting, cfg, progress, ck)
    except Stopped:
        ck.save()  # (the app deletes it when the job is cancelled rather than paused)
        raise
    ck.clear()
    return out


def tell_speakers_apart(segs: list, audio: np.ndarray, offset: float, others: str, cfg: Settings, progress, notes: list) -> list:
    """Give each segment of the other people's track its speaker ("Others 1", "Others 2"...). A failure never loses the transcript:
    the segments come back unchanged and a note says why. A pause or cancel (Stopped) is not a failure: it goes on up."""
    try:
        from . import diarize

        if not diarize.available():
            raise RuntimeError("the sherpa-onnx package is not installed (pip install sherpa-onnx)")
        turns = diarize.diarize(audio, cfg.diarize_speakers, progress)
        out = label_speakers(segs, turns, offset, others, cfg.others_numbering)
        progress(speakers_found(others, len({s["speaker"] for s in out})))
        return out
    except Stopped:
        raise
    except Exception as e:  # never lose the transcript because speakers could not be separated
        msg = speakers_failed(str(e)[:150])
        notes.append(f"⚠ {msg}")
        progress(msg)
        return segs


def _transcribe_meeting(meeting: Meeting, cfg: Settings, progress, ck: Checkpoint) -> Path:
    meta = meeting.read_meta()
    mine, others = cfg.my_label, cfg.others_label
    engine = engine_for(cfg)
    engine.ensure_model(progress)
    tracks: dict[str, tuple[np.ndarray, float]] = {}
    notes: list[str] = []
    if not meta.get("complete", True):  # saved while recording, never finished: the app quit or crashed
        notes.append("⚠ the recording was cut short (the app quit or crashed): its end may be missing"
                     + (", and times after a pause may be off" if meta.get("paused") else ""))
    muted = {mine: meta.get("mic_muted") or [], others: meta.get("system_muted") or []}
    with tempfile.TemporaryDirectory() as tmp:
        for fname, label, key in (("mic", mine, "mic_offset"), ("system", others, "system_offset")):
            p = find_track(meeting, fname, Path(tmp)) if meta.get(key) is not None else None
            if p is None:
                continue
            audio = load_wav(p)
            heard = unmuted(audio, meta[key], muted[label])  # silence you chose is not a permission problem
            if muted[label] and len(heard) < SR:
                notes.append(f"ℹ {label} was muted for the whole recording")
            elif len(heard) == 0 or np.sqrt((heard**2).mean()) < SILENT_RMS:
                msg = f"{label} audio was silent - check the Microphone / Screen Recording permission"
                notes.append(f"⚠ {msg}")
                progress(msg)
            tracks[label] = (audio, meta[key])

    known = {v.lower() for v in cfg.vocabulary}
    cfg = cfg.replace(vocabulary=(*cfg.vocabulary, *(w for w in title_terms(meeting) if w.lower() not in known)))

    envs = {label: envelope(audio) for label, (audio, _) in tracks.items()}
    thrs = {
        label: speech_threshold(env, muted_frames(len(env), tracks[label][1], muted[label]) if muted[label] else None)
        for label, env in envs.items()
    }
    regions = {label: speech_regions(env, thrs[label]) for label, env in envs.items()}
    if mine in tracks and others in tracks:
        # each track starts at its own offset; put the system envelope on the mic's frame grid
        sys_env = align(envs[others], round((tracks[mine][1] - tracks[others][1]) * FPS))
        lags = estimate_lags(envs[mine], sys_env)  # the two tracks drift apart over a long meeting: the echo is looked for where it is, not at zero delay
        kept = [(a, b) for a, b in regions[mine] if not is_echo(envs[mine], sys_env, a, b, lags[min((a + b) // 2, len(lags) - 1)] if len(lags) else 0.0)]
        if len(kept) < len(regions[mine]):
            progress(f"Ignored {len(regions[mine]) - len(kept)} mic burst(s) that were speaker echo")
        regions[mine] = kept

    progress(speech_found({label: len(regions[label]) for label in tracks}))  # (how the percentage is shared out)
    segs: dict[str, list[dict]] = {mine: [], others: []}
    for label, (audio, offset) in tracks.items():
        progress(transcribing(label, bursts=len(regions[label])))
        segs[label] = transcribe_regions(
            audio,
            regions[label],
            cfg,
            offset,
            label,
            lambda f, label=label: progress(transcribing(label, f)),
            env=envs[label],
            thr=thrs[label],
            ck=ck,
            engine=engine,
        )
    segs[mine] = drop_echo(segs[mine], segs[others])
    if cfg.diarize and others in tracks and segs[others]:
        segs[others] = tell_speakers_apart(segs[others], tracks[others][0], tracks[others][1], others, cfg, progress, notes)
    merged = merge_segments(sorted(segs[mine] + segs[others], key=lambda s: s["start"]))

    shots = []
    for p in meeting.shot_files():
        m = re.match(r"shot_(\d+)", p.stem)
        shots.append({"start": max(int(m.group(1)) - meta.get("origin_delay", 0), 0), "shot": f"shots/{p.name}"})

    events = sorted(
        [(s["start"], f"[{fmt_ts(s['start'])}] {s['speaker']}: {s['text']}") for s in merged]
        + [(s["start"], f"[{fmt_ts(s['start'])}] (screenshot: {s['shot']})") for s in shots]
        + mute_events(muted, meta["duration"])
        + pause_events(meta.get("paused") or [], meta["duration"]),
        key=lambda e: e[0],
    )
    out = meeting.new_transcript_file
    header = "".join(f"> {n}\n" for n in notes)
    text = (header + f"# Transcript ({datetime.fromisoformat(meta['started']):%A %Y-%m-%d %H:%M}, {meta['duration'] / 60:.0f} min)\n\n" + "\n".join(e[1] for e in events) + "\n")
    fileio.write_text(out, text)  # the old transcript, if any, is replaced in one step, only now that everything is done
    speakers.record_lines(meeting, cfg)  # which voice each line came from, before any name is written over the "Others N"
    return out
