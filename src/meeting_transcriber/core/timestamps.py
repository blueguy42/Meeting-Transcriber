"""Times into a recording, written the ways the app shows them. Each format has readers that depend on it (the transcript
is parsed back by the speakers code, the notes by the notes editor), so they differ on purpose and live in one place."""


def transcript(seconds: float) -> str:
    """"00:01:20.350": hours, minutes, seconds and milliseconds, where a transcript line starts (a speaker's sample is cut
    from exactly there)."""
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d}.{ms % 1000:03d}"


def note(seconds: float) -> str:
    """"[12:34]", or "[1:05:42]" from the first hour on: the time stamp in the user's notes."""
    s = max(0, int(seconds))
    h, rest = divmod(s, 3600)
    return f"[{h}:{rest // 60:02d}:{rest % 60:02d}]" if h else f"[{rest // 60:02d}:{rest % 60:02d}]"


def hms(seconds: float) -> str:
    """"01:05:42": whole seconds, hours always written (when a document was added, in what Claude reads)."""
    s = max(0, int(seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def minutes(seconds: float) -> str:
    """"65:42": minutes and seconds only (where Claude's proof for a speaker's name is in the transcript)."""
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"
