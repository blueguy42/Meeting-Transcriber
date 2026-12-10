"""Tells the other people in a meeting apart ("Others 1", "Others 2", ...), on the system-audio track.

sherpa-onnx (pyannote segmentation + 3D-Speaker voice embeddings, ONNX on the CPU) cuts the audio into
speech turns and groups them by voice, deliberately too fine. Each group is then averaged into one voiceprint,
and the closest groups are merged until the widest gap between "the same person" and "another person" distances is reached, so the number of
people comes from the meeting itself (see automatic_distance). Merging whole voiceprints (instead of one threshold on individual turns)
holds up from a 2-minute call to a 1-hour one.

The models run in a separate process (diarize_worker.py), so that the app stays responsive while they work.
"""

import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import numpy as np

from ..core import control
from ..core.progress import diarizing, downloading_model, MATCHING_VOICES
from ..settings import config

SR = 16000
SEG_FILE, EMB_FILE = "pyannote-segmentation-3-0.onnx", "3dspeaker-campplus-zh-en.onnx"
# The exact model files the speaker settings below were tuned on, from the sherpa-onnx author's Hugging Face mirror at a
# fixed commit (a later upload of the same name is a different model). A file whose SHA-256 differs is never used.
MODELS = {
    SEG_FILE: ("https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/"
               "9403a6902bb58e3d5ae8c7e77c3422de279db2e0/model.onnx",
               "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"),
    EMB_FILE: ("https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/"
               "0743f301363dec56491a490f6d6cbc9d67f9a3bf/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
               "aa3cfc16963a10586a9393f5035d6d6b57e98d358b347f80c2a30bf4f00ceba2"),
}

FINE_THRESHOLD = 0.5  # sherpa's own clustering, set low so it over-splits instead of merging two people
MERGE_DISTANCE = 0.30  # used when a meeting shows no clear gap (see automatic_distance): the same voice merges below ~0.2, two voices are usually above ~0.3
SAME_VOICE, FARTHEST = 0.15, 0.75  # a typical distance within one person's voice, and the largest distance between two voices
HIGHEST_MERGE, LOWEST_SPLIT, MIN_GAP = 0.30, 0.25, 0.05  # limits for the automatic cut
WORKER = "meeting_transcriber.transcription.diarize_worker"
PER_GROUP_SECONDS = 40.0  # speech used to build one group's voiceprint
MIN_TURN_SECONDS, MAX_TURN_SECONDS = 1.0, 8.0


def models_dir() -> Path:
    return config.settings_dir() / "models"


def available() -> bool:
    try:
        import sherpa_onnx  # noqa: F401
    except ImportError:
        return False
    return True


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download(url: str, sha256: str, dest: Path) -> None:
    """`url` into `dest`, over HTTPS only (redirects included), and only if its SHA-256 is `sha256`."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https", "--retry", "2", "-o", str(tmp), url],
                       check=True, capture_output=True, timeout=600)
        if _sha256(tmp) != sha256:
            raise RuntimeError("the downloaded speaker model is not the expected file (its checksum differs)")
        tmp.replace(dest)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as e:
        raise RuntimeError(f"could not download the speaker models ({type(e).__name__}); check your internet connection") from e
    finally:
        tmp.unlink(missing_ok=True)


def ensure_models(progress=lambda msg: None) -> tuple[Path, Path]:
    """The two model files, downloaded on first use (about 35 MB in total). A file that is missing, incomplete or not
    the expected one is downloaded again."""
    d = models_dir()
    d.mkdir(parents=True, exist_ok=True)
    for n, name in enumerate((SEG_FILE, EMB_FILE), 1):
        url, sha256 = MODELS[name]
        path = d / name
        if path.is_file() and _sha256(path) == sha256:
            continue
        progress(downloading_model(n))
        _download(url, sha256, path)
    return d / SEG_FILE, d / EMB_FILE


def _unit(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v) + 1e-9)


def _voiceprints(audio: np.ndarray, turns: list, extractor) -> dict:
    """group -> (summed unit-embedding weighted by seconds, seconds of speech in the group)."""
    by: dict[int, list] = {}
    for a, b, g in turns:
        by.setdefault(g, []).append((a, b))
    out = {}
    for g, spans in by.items():
        total = sum(b - a for a, b in spans)
        vec, used = None, 0.0
        for a, b in sorted(spans, key=lambda s: s[0] - s[1]):  # longest turns first: cleanest voice
            if b - a < MIN_TURN_SECONDS and used > 0:
                continue
            b = min(b, a + MAX_TURN_SECONDS)
            stream = extractor.create_stream()
            stream.accept_waveform(sample_rate=SR, waveform=audio[int(a * SR) : int(b * SR)])
            stream.input_finished()
            emb = _unit(np.array(extractor.compute(stream), dtype=np.float64)) * (b - a)
            vec = emb if vec is None else vec + emb
            used += b - a
            if used >= PER_GROUP_SECONDS:
                break
        if vec is not None:
            out[g] = (vec, total)
    return out


def _merge_steps(prints: dict) -> list[tuple[int, int, float, bool]]:
    """Merge the voice groups all the way down to one, closest voiceprints first, and say what was done: [(group, into group, distance, tiny)].
    A group with too little speech to be a person of its own ("tiny") is absorbed first, whatever the distance."""
    groups = {g: {"vec": v.copy(), "w": w} for g, (v, w) in prints.items()}
    total = sum(g["w"] for g in groups.values())
    tiny_s = max(3.0, min(20.0, 0.03 * total))
    steps = []
    while len(groups) > 1:
        ids = list(groups)
        tiny = [i for i in ids if groups[i]["w"] < tiny_s]
        if len(tiny) == len(ids):
            tiny = []  # nobody is big enough to absorb them
        best = (9.0, None, None)
        for i in tiny or ids:
            for j in ids:
                if i != j:
                    d = 1 - float(_unit(groups[i]["vec"]) @ _unit(groups[j]["vec"]))
                    if d < best[0]:
                        best = (d, i, j)
        d, i, j = best
        steps.append((i, j, d, bool(tiny)))
        groups[j]["vec"] = groups[j]["vec"] + groups[i]["vec"]
        groups[j]["w"] += groups[i]["w"]
        del groups[i]
    return steps


def automatic_distance(distances: list[float]) -> float:
    """Where to stop merging, from how far apart the merges were. Merges of one person's voice happen at small distances, merges of two
    different people at larger ones, with a gap between: stop in the middle of the widest gap. The gap has to start below
    HIGHEST_MERGE (nothing far apart is joined) and end above LOWEST_SPLIT (nothing very close is kept apart); a meeting with no clear gap gets
    MERGE_DISTANCE. With one person the first merges already are the last, so the 'gap' runs up to the largest possible distance."""
    ds = sorted(distances)
    best_gap, cut = 0.0, MERGE_DISTANCE
    for k in range(len(ds) + 1):
        below = ds[k - 1] if k else SAME_VOICE
        above = ds[k] if k < len(ds) else FARTHEST
        if below <= HIGHEST_MERGE and above >= LOWEST_SPLIT and above - below > best_gap:
            best_gap, cut = above - below, (below + above) / 2
    return cut if best_gap >= MIN_GAP else MERGE_DISTANCE


def merge_groups(prints: dict, speakers: int = 0, max_distance: float | None = None) -> dict:
    """Merge groups with close voiceprints. Returns {group: speaker}, speaker 0 = who talks the most.
    With `speakers` > 0, merge until that many are left. Otherwise merge up to `max_distance`, which by default is worked out from the
    meeting itself (see automatic_distance): a fixed distance sits above the gap in some meetings and below it in others."""
    steps = _merge_steps(prints)
    cut = automatic_distance([d for _i, _j, d, tiny in steps if not tiny]) if max_distance is None else max_distance
    members = {g: [g] for g in prints}
    weight = {g: w for g, (_v, w) in prints.items()}
    left = len(prints)
    for i, j, d, tiny in steps:
        if not tiny:
            if speakers and left <= speakers:
                break
            if not speakers and d > cut:
                break
        members[j] += members.pop(i)
        weight[j] += weight.pop(i)
        left -= 1
    ranked = sorted(members, key=lambda g: -weight[g])
    return {m: n for n, g in enumerate(ranked) for m in members[g]}


def run_models(audio: np.ndarray, seg_model: str, emb_model: str, threads: int, say) -> tuple[list, dict]:
    """The slow part, in the worker process: speech turns (start s, end s, group), deliberately over-split, and each group's voiceprint."""
    import sherpa_onnx

    try:
        cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg_model),
                num_threads=threads,
            ),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=emb_model, num_threads=threads),
            clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=FINE_THRESHOLD),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        if not cfg.validate():
            raise RuntimeError("the speaker models could not be loaded")
        engine = sherpa_onnx.OfflineSpeakerDiarization(cfg)
        extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg.embedding)
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"the speaker models could not be loaded ({e})") from e

    shown = [-1]

    def tick(done, total, _arg=None):
        percent = int(100 * done / max(total, 1))
        if percent != shown[0]:  # the engine reports every chunk; the menu only needs each percent once
            shown[0] = percent
            say({"percent": percent})
        return 0

    turns = [(r.start, r.end, r.speaker) for r in engine.process(audio, callback=tick).sort_by_start_time()]
    if not turns:
        return [], {}
    say({"matching": True})
    return turns, _voiceprints(audio, turns, extractor)


def separate(audio: np.ndarray, seg_model: Path, emb_model: Path, threads: int, progress) -> tuple[list, dict]:
    """run_models in a process of its own. Its progress is passed on, and a pause or cancel (control.Stopped, raised here or by
    `progress`) ends it at once."""
    with tempfile.TemporaryFile() as errors:
        worker = subprocess.Popen([sys.executable, "-m", WORKER, str(seg_model), str(emb_model), str(threads)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
        lines: queue.Queue = queue.Queue()

        def send():
            try:
                worker.stdin.write(memoryview(np.ascontiguousarray(audio, dtype=np.float32)).cast("B"))
                worker.stdin.close()
            except (OSError, ValueError):
                pass  # it ended early: what it said (or its exit) tells why

        def receive():
            for line in worker.stdout:
                lines.put(line)
            lines.put(None)

        threads_ = [threading.Thread(target=f, daemon=True) for f in (send, receive)]
        for t in threads_:
            t.start()
        try:
            while True:
                control.check()  # (also while the worker has nothing to report)
                try:
                    line = lines.get(timeout=0.25)
                except queue.Empty:
                    continue
                if line is None:
                    break
                message = json.loads(line)
                if "percent" in message:
                    progress(diarizing(message["percent"]))
                elif "matching" in message:
                    progress(MATCHING_VOICES)
                elif "error" in message:
                    raise RuntimeError(message["error"])
                else:
                    turns = [tuple(t) for t in message["turns"]]
                    return turns, {g: (np.array(vec, dtype=np.float64), weight) for g, vec, weight in message["prints"]}
            worker.wait()
            errors.seek(0)
            last = errors.read().decode(errors="replace").strip().splitlines()[-1:]
            raise RuntimeError(f"telling speakers apart stopped unexpectedly (exit {worker.returncode}{': ' + last[0] if last else ''})")
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait()
            for t in threads_:
                t.join(2)
            for pipe in (worker.stdin, worker.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass  # (closing flushes what a killed worker will never read)


def diarize(audio: np.ndarray, speakers: int = 0, progress=lambda msg: None) -> list[tuple[float, float, int]]:
    """Speech turns (start s, end s, speaker) of 16 kHz mono float audio, time-ordered; speaker 0 talks the most.
    Raises RuntimeError if the models cannot be fetched or loaded."""
    if len(audio) < SR:
        return []
    seg_model, emb_model = ensure_models(progress)
    threads = max(1, min(8, (os.cpu_count() or 4) // 2))
    turns, prints = separate(audio, seg_model, emb_model, threads, progress)
    if not turns:
        return []
    mapping = merge_groups(prints, speakers)
    return [(a, b, mapping[g]) for a, b, g in turns if g in mapping]
