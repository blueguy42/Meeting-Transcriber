"""How long each part of processing a meeting is expected to take. The overall percentage gives every part its share of the expected
total, so the shares differ from meeting to meeting: transcribing grows with the meeting, Claude's steps hardly do.

The speeds are medians measured from the logs of about 60 processed meetings on an Apple silicon Mac (Whisper large v3). They only
divide up the percentage: a slower Mac or model moves it more slowly, it never finishes early or late because of them.
"""

# Speech is transcribed burst by burst (see transcription/analysis.speech_regions): seconds per burst, and bursts per minute of
# meeting until they have been counted
SECONDS_PER_BURST = {"mic": 1.9, "system": 2.1}
BURSTS_PER_MINUTE = {"mic": 1.7, "system": 3.5}
# telling the speakers apart: seconds per minute of audio
SEGMENT, VOICES, MATCH = 0.73, 1.31, 0.17  # finding who speaks when / a voiceprint of each turn (reports progress) / grouping them
LOAD, WRITE, SAVE = 1.0, 3.0, 1.5  # reading the audio / writing and compressing the transcript / the Word file
NAMING = 25.0
SUMMARY, SUMMARY_PER_MINUTE = 50.0, 0.3
DOCUMENT = 10.0  # reading one document still unread when the recording stops (a guess: too rare to have been measured)
USUAL_MINUTES = 45.0  # when the length of a meeting is not known

TRACKS = ("mic", "system")


def expected(audio_seconds: float | None, bursts: dict | None = None, documents: int = 0) -> dict[str, float]:
    """-> {part: seconds}. `bursts`: {"mic": n, "system": n} once the speech has been found."""
    minutes = audio_seconds / 60 if audio_seconds else USUAL_MINUTES
    out = {"readdocs": DOCUMENT * max(documents, 1), "load": LOAD}
    for track in TRACKS:
        n = bursts.get(track, 0) if bursts is not None else BURSTS_PER_MINUTE[track] * minutes
        out[track] = SECONDS_PER_BURST[track] * n
    speech = bursts is None or bursts.get("system", 0) > 0  # speakers are told apart on the others' track: nothing there, nothing to do
    out.update({"segment": SEGMENT * minutes * speech, "voices": VOICES * minutes * speech, "match": MATCH * minutes * speech,
                "write": WRITE, "naming": NAMING, "summarize": SUMMARY + SUMMARY_PER_MINUTE * minutes, "save": SAVE})
    return out
