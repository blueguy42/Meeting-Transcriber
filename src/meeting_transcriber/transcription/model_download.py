"""Downloads a Whisper model in a process of its own (started by models.ensure_model), so a pause or cancel ends the
download at once and a resume never finds a second one still running. Prints one JSON line: {"path": ...} or
{"error": ..., "kind": ...}."""

import json
import sys


def main(argv: list[str]) -> int:
    from huggingface_hub import snapshot_download

    try:
        path = snapshot_download(argv[0])
    except Exception as e:
        print(json.dumps({"error": str(e)[:300], "kind": type(e).__name__}), flush=True)
        return 1
    print(json.dumps({"path": str(path)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
