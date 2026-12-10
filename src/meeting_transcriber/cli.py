"""CLI for testing / re-running without the app.

python -m meeting_transcriber.cli record            # Enter to stop, 's'+Enter for a screenshot
python -m meeting_transcriber.cli process <dir>     # transcribe + summarize an existing meeting folder
python -m meeting_transcriber.cli summarize <dir> [prompt]   # re-summarize with another prompt
"""

import argparse
import sys
from pathlib import Path

from . import log  # (first: sets the environment that quiets the libraries imported below)
from .settings import config
from .meetings.meeting import Meeting
from .processing.pipeline import finish, process
from .recording import Recorder
from .summary.summarize import summarize_meeting


def _meeting_folder(text: str) -> Meeting:
    folder = Path(text).expanduser()
    if not folder.is_dir():
        raise argparse.ArgumentTypeError(f"{text} is not a folder")
    meeting = Meeting(folder)
    if not (meeting.has_recording or meeting.has_transcript):
        raise argparse.ArgumentTypeError(f"{text} is not a meeting folder (it has no recording or transcript)")
    return meeting


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m meeting_transcriber.cli", description="Run Meeting Transcriber without the app.")
    sub = p.add_subparsers(dest="command", metavar="command")
    sub.add_parser("record", help="record a meeting here (Enter stops it, s + Enter takes a screenshot), then process it")
    proc = sub.add_parser("process", help="transcribe and summarize an existing meeting folder")
    proc.add_argument("folder", type=_meeting_folder)
    summ = sub.add_parser("summarize", help="summarize a meeting folder again, with another summary style")
    summ.add_argument("folder", type=_meeting_folder)
    summ.add_argument("prompt", nargs="?", help="the summary style (default: the one chosen in Settings)")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)  # usage mistakes: one line and exit code 2
    if args.command is None:
        parser.print_help()
        return 0
    log.setup()
    config.ensure_settings()
    cfg, problem = config.load_or_defaults()
    if problem:
        print(f"Warning: {problem} Using the default settings.", file=log.console())
    try:
        if args.command == "record":
            r = Recorder(cfg)
            print("Recording to", r.start().folder, "— Enter = stop, s+Enter = screenshot")
            while True:
                line = sys.stdin.readline().strip()
                if line == "s":
                    print("shot:", r.screenshot())
                else:
                    break
            meeting = r.stop()
            print("Processing…")
            print("Done:", process(meeting, cfg)[1])
        elif args.command == "process":
            print("Done:", process(args.folder, cfg)[1])
        elif args.command == "summarize":
            print("Done:", finish(args.folder, cfg, summarize_meeting(args.folder, cfg, args.prompt))[1])
    except RuntimeError as e:  # the app's own failures carry a message written for the user (the details are in the log)
        print(f"Error: {e}", file=log.console())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
