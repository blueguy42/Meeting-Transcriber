"""The speaker models, run in a process of their own (started by diarize.separate).

sherpa-onnx keeps Python's global lock while it works, for seconds at a time: inside the app that froze the bar and its panels.
Here it only holds up this process.

In: the audio (16 kHz mono float32) on stdin. Out: one JSON object per line on stdout, {"percent": n}, {"matching": true} and,
last, {"turns": [...], "prints": [...]} or {"error": "..."}.

    python -m meeting_transcriber.transcription.diarize_worker SEGMENTATION_MODEL EMBEDDING_MODEL THREADS
"""

import json
import os
import sys

import numpy as np

from .. import platforms
from ..core.errors import PlatformNotSupportedError


def main(argv: list) -> int:
    seg_model, emb_model, threads = argv[0], argv[1], int(argv[2])
    out = os.fdopen(os.dup(1), "w")  # the answers; anything the native libraries print goes to stderr instead
    os.dup2(2, 1)
    parent = os.getppid()

    def say(message: dict) -> None:
        if os.getppid() != parent:  # the app is gone: nobody is waiting for this
            os._exit(1)
        out.write(json.dumps(message) + "\n")
        out.flush()

    try:
        platforms.current().processes.lower_priority(whole_process=True)
    except (OSError, PlatformNotSupportedError):
        pass  # (only a courtesy to the rest of the computer)
    try:
        audio = np.frombuffer(sys.stdin.buffer.read(), dtype=np.float32)
        from . import diarize

        turns, prints = diarize.run_models(audio, seg_model, emb_model, threads, say)
        say({"turns": turns, "prints": [[g, vec.tolist(), weight] for g, (vec, weight) in prints.items()]})
    except Exception as e:
        say({"error": str(e) if isinstance(e, RuntimeError) else f"the speaker models failed ({e})"})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
