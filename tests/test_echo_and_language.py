"""Speaker bleed on the mic that arrives later and later (the two tracks are captured by different clocks), and Whisper translating faint
Indonesian into English instead of transcribing it."""

import unittest

import numpy as np

from meeting_transcriber.transcription import analysis as A
from meeting_transcriber.transcription import decoding as D

FPS = A.FPS


def speech_like(frames: int, seed: int) -> np.ndarray:
    """A loudness envelope with bursts of talking and pauses, like a call."""
    rng = np.random.default_rng(seed)
    env = np.full(frames, 0.001)
    i = 0
    while i < frames:
        i += int(rng.integers(2 * FPS, 5 * FPS))  # a pause
        end = min(i + int(rng.integers(4 * FPS, 12 * FPS)), frames)  # some talking, its loudness moving about like syllables do
        if end > i:
            env[i:end] = 0.05 + 0.04 * rng.random(end - i)
        i = end
    return env


def delayed(env: np.ndarray, lag: np.ndarray | int, gain: float = 0.25) -> np.ndarray:
    """What the mic hears of `env` when the system audio shows the same sound `lag` frames later: out[i] = env[i + lag] * gain."""
    idx = np.clip(np.arange(len(env)) + np.asarray(lag).astype(int), 0, len(env) - 1)
    return env[idx] * gain + 0.001


class MeasuringTheDelay(unittest.TestCase):
    def test_a_steady_delay_is_found(self):
        sys_env = speech_like(10 * 60 * FPS, 1)
        mic = delayed(sys_env, 41)  # 0.82 s
        lags = A.estimate_lags(mic, sys_env)
        self.assertTrue(np.all(np.abs(lags - 41) <= 1), (lags.min(), lags.max()))

    def test_a_delay_that_grows_over_the_meeting_is_followed(self):
        frames = 30 * 60 * FPS
        sys_env = speech_like(frames, 2)
        true = np.linspace(4, 40, frames)  # 0.08 s at the start, 0.8 s half an hour later
        mic = delayed(sys_env, true)
        lags = A.estimate_lags(mic, sys_env)
        self.assertLess(np.abs(lags - true).max(), 4)  # within a tenth of a second all along

    def test_nothing_to_match_gives_no_delay(self):
        quiet = np.full(5 * 60 * FPS, 0.001)
        self.assertTrue(np.all(A.estimate_lags(quiet, speech_like(len(quiet), 3)) == 0))


class FindingTheEcho(unittest.TestCase):
    def setUp(self):
        frames = 10 * 60 * FPS
        self.sys_env = speech_like(frames, 4)
        self.mic = delayed(self.sys_env, 41)
        self.region = next((a, b) for a, b in A.speech_regions(self.mic, A.speech_threshold(self.mic)) if b - a > 10 * FPS)

    def test_bleed_that_is_late_by_more_than_the_old_search_window_is_found_once_the_delay_is_known(self):
        a, b = self.region
        self.assertFalse(A.is_echo(self.mic, self.sys_env, a, b))  # looking only around zero delay (the old behaviour) misses it
        self.assertTrue(A.is_echo(self.mic, self.sys_env, a, b, lag=41))

    def test_you_talking_over_the_call_is_not_echo(self):
        a, b = self.region
        mic = self.mic.copy()
        rng = np.random.default_rng(9)
        mic[a:b] = 0.03 + 0.05 * rng.random(b - a)  # your own voice: loud, and unrelated to what the system plays
        self.assertFalse(A.is_echo(mic, self.sys_env, a, b, lag=41))

    def test_with_nothing_playing_on_the_system_track_nothing_is_echo(self):
        a, b = self.region
        self.assertFalse(A.is_echo(self.mic, np.full(len(self.sys_env), 0.001), a, b, lag=41))


class FakeWhisper:
    """mlx_whisper stand-in: what it makes of one burst of Indonesian speech, by the language it is asked for (None: it decides)."""

    def __init__(self, readings):
        self.readings, self.asked = readings, []

    def transcribe(self, audio, path_or_hf_repo=None, language=None, initial_prompt=None, condition_on_previous_text=False, verbose=None):
        self.asked.append(language)
        lang, logprob, text = self.readings[language]
        return {"language": lang, "segments": [{"avg_logprob": logprob, "text": text}], "text": text}


class Cfg:
    language, allowed_languages, vocabulary, model = "auto", ["id", "en"], [], "m"


PIECE = np.zeros(10 * 16000, dtype=np.float32)  # a burst long enough to detect the language from


class TranslationInsteadOfTranscription(unittest.TestCase):
    def test_a_shaky_english_reading_of_indonesian_speech_gives_way_to_the_indonesian_one(self):
        whisper = FakeWhisper({None: ("en", -0.7, "It's a cool site to use."), "en": ("en", -0.7, "It's a cool site to use."), "id": ("id", -0.4, "Situs yang keren untuk dipakai.")})
        state = {"lang": "id", "votes": {"id": 40, "en": 3}}
        res = D._transcribe_region(whisper, PIECE, Cfg, state)
        self.assertEqual(res["text"], "Situs yang keren untuk dipakai.")
        self.assertEqual(state["lang"], "id")
        self.assertEqual(state["votes"], {"id": 41, "en": 3})

    def test_a_real_english_sentence_on_an_indonesian_track_stays_english(self):
        whisper = FakeWhisper({None: ("en", -0.25, "Let's schedule the review for Friday."), "en": ("en", -0.25, "Let's schedule the review for Friday."), "id": ("id", -1.3, "Ayo jadwal ulang.")})
        state = {"lang": "id", "votes": {"id": 40, "en": 3}}
        res = D._transcribe_region(whisper, PIECE, Cfg, state)
        self.assertEqual(res["text"], "Let's schedule the review for Friday.")
        self.assertEqual(state["lang"], "en")

    def test_a_track_with_no_clear_language_yet_is_left_to_whisper(self):
        whisper = FakeWhisper({None: ("en", -0.7, "It's a cool site."), "en": ("en", -0.7, "It's a cool site."), "id": ("id", -0.4, "Situs yang keren.")})
        state = {"votes": {"id": 2, "en": 2}}
        res = D._transcribe_region(whisper, PIECE, Cfg, state)
        self.assertEqual(res["text"], "It's a cool site.")  # nothing to compare with yet: one reading only
        self.assertNotIn("id", whisper.asked)

    def test_a_reading_that_agrees_with_the_track_costs_no_second_decode(self):
        whisper = FakeWhisper({None: ("id", -0.3, "Halo semuanya.")})
        D._transcribe_region(whisper, PIECE, Cfg, {"lang": "id", "votes": {"id": 40}})
        self.assertEqual(whisper.asked, [None])


if __name__ == "__main__":
    unittest.main()
