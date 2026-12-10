"""Naming the other speakers: what is kept in meta.json, how the transcript is rewritten, what Claude's answer must pass,
the samples offered for listening, and the pipeline step that asks Claude."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meeting_transcriber.meetings import speaker_store as store
from meeting_transcriber.meetings import speakers
from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.processing import pipeline
from meeting_transcriber.settings.model import Settings
from meeting_transcriber.summary import name_speakers

TRANSCRIPT = """# Transcript (Thursday 2026-10-29 10:00, 3 min)

[00:00:03] Me: Morning everyone, shall we start?
[00:00:06] Others 1: Morning. Budi here, I'll cover the budget first.
[00:00:41] Others 1: ...so that is the Q4 number. Dina, over to you.
[00:00:44] Others 2: Thanks. The campaign went live on the third, and the numbers are looking good so far.
[00:01:20] Others 3: Can I add something on the vendor side?
"""


def make(transcript=TRANSCRIPT, **meta):
    m = Meeting(Path(tempfile.mkdtemp()) / "2026-10-29_1000")
    m.create()
    m.write_meta({"started": "2026-10-29T10:00:00", "duration": 180.0, "system_offset": 0.25, **meta})
    if transcript:
        m.new_transcript_file.write_text(transcript)
    return m


def claude(m, cfg, named: dict | None = None, people=(), evidence="Budi here, I'll cover the budget"):
    """An answer of Claude's that named these speakers."""
    proposals = [{**speakers.who(m, cfg, raw), "name": name, "proof": [[evidence, "00:06"]]} for raw, name in (named or {}).items()]
    speakers.add_claude_run(m, cfg, {"model": "default", "proposals": proposals, "same": [], "people": list(people), "people_not_found": []})


class Names(unittest.TestCase):
    def setUp(self):
        self.cfg = Settings()

    def test_the_other_speakers_are_found_in_order(self):
        self.assertEqual(speakers.raw_labels(make(), self.cfg), ["Others 1", "Others 2", "Others 3"])

    def test_a_name_rewrites_every_line_of_that_speaker_and_keeps_the_timestamps(self):
        m = make()
        speakers.rename(m, self.cfg, "Others 3", "Rina")
        text = m.transcript_file.read_text()
        self.assertIn("[00:01:20] Rina: Can I add something on the vendor side?", text)
        self.assertIn("[00:00:06] Others 1: Morning.", text)  # the others are untouched
        self.assertEqual(speakers.saved(m)["Others 3"], {"name": "Rina", "by": "user"})
        self.assertNotIn("speakers", m.read_meta())  # meta.json is about the recording only
        self.assertEqual(speakers.raw_labels(m, self.cfg), ["Others 1", "Others 2", "Others 3"])  # still found under its name

    def test_changing_and_removing_a_name(self):
        m = make()
        speakers.rename(m, self.cfg, "Others 1", "Budi")
        speakers.rename(m, self.cfg, "Others 1", "Bimo")
        self.assertIn("[00:00:41] Bimo: ...so that", m.transcript_file.read_text())
        speakers.rename(m, self.cfg, "Others 1", "")  # back to the label
        self.assertIn("[00:00:41] Others 1: ...so that", m.transcript_file.read_text())
        self.assertNotIn("Others 1", speakers.saved(m))

    def test_your_own_label_cannot_be_used_and_long_names_are_refused(self):
        m = make()
        with self.assertRaises(ValueError):
            speakers.rename(m, self.cfg, "Others 1", "me")
        with self.assertRaises(ValueError):
            speakers.rename(m, self.cfg, "Others 1", "x" * 41)
        self.assertEqual(m.transcript_file.read_text(), TRANSCRIPT)

    def test_a_name_the_user_chose_is_never_replaced_by_claude(self):
        m = make()
        speakers.rename(m, self.cfg, "Others 1", "Bimo")
        claude(m, self.cfg, {"Others 1": "Budi", "Others 2": "Dina"})
        names = speakers.saved(m)
        self.assertEqual((names["Others 1"]["name"], names["Others 2"]["name"]), ("Bimo", "Dina"))

    def test_renaming_after_a_summary_exists_marks_it_out_of_date_until_a_new_one_is_written(self):
        m = make()
        (m.folder / "summary-default.md").write_text("# Weekly sync")
        speakers.rename(m, self.cfg, "Others 1", "Budi")
        self.assertTrue(speakers.summary_stale(m))
        speakers.mark_summary_current(m)
        self.assertFalse(speakers.summary_stale(m))

    def test_a_new_transcript_keeps_the_users_names_and_forgets_claudes(self):
        m = make()
        claude(m, self.cfg, {"Others 1": "Budi"})
        speakers.rename(m, self.cfg, "Others 3", "Rina")
        m.new_transcript_file.write_text(TRANSCRIPT)  # transcribed again: raw labels once more
        speakers.record_lines(m, self.cfg)
        speakers.apply_saved(m, self.cfg)
        text = m.transcript_file.read_text()
        self.assertIn("] Rina: Can I add", text)
        self.assertIn("] Others 1: Morning", text)  # Claude looks again
        self.assertEqual(list(speakers.saved(m)), ["Others 3"])
        self.assertFalse(speakers.checked(m))

    def test_a_meeting_without_other_speakers_has_nothing_to_name(self):
        m = make("# Transcript\n\n[00:00:03] Me: hello\n[00:00:09] Others: hi\n")
        self.assertEqual(speakers.raw_labels(m, self.cfg), ["Others"])  # one other voice is still a person
        self.assertEqual(speakers.raw_labels(make("# Transcript\n\n[00:00:03] Me: just me\n"), self.cfg), [])


class Milliseconds(unittest.TestCase):
    def test_a_time_is_written_to_the_millisecond(self):
        from meeting_transcriber.transcription.segments import fmt_ts

        self.assertEqual(fmt_ts(80.35), "00:01:20.350")
        self.assertEqual(fmt_ts(3661.0004), "01:01:01.000")
        self.assertEqual(fmt_ts(59.9996), "00:01:00.000")  # (rounds up into the next minute, not to 00:00:60.000)

    def test_a_line_is_read_with_or_without_them_and_a_sample_starts_exactly_there(self):
        self.assertEqual(speakers.parse_line("[00:01:20.350] Others 3: hi"), (80.35, "Others 3", "hi"))
        self.assertEqual(speakers.parse_line("[00:01:20] Others 3: hi"), (80.0, "Others 3", "hi"))
        m = make("# T\n\n[00:00:10.250] Others 1: Hello there, this is a line.\n[00:00:20] Others 2: And this one is from before.\n")
        self.assertEqual(speakers.samples(m, Settings(), "Others 1")[0]["start"], 10.25)
        self.assertEqual(speakers.samples(m, Settings(), "Others 1")[0]["at"], "00:10")

    def test_a_rename_keeps_the_milliseconds_as_they_were_written(self):
        m = make("# T\n\n[00:00:10.250] Others 1: Hello there, this is a line.\n[00:00:20] Others 2: And this one is from before.\n")
        speakers.rename(m, Settings(), "Others 1", "Budi")
        text = m.transcript_file.read_text()
        self.assertIn("[00:00:10.250] Budi: Hello there", text)
        self.assertIn("[00:00:20] Others 2: And this", text)


class Samples(unittest.TestCase):
    def test_every_line_is_a_sample_the_clearest_first(self):
        m = make()
        found = speakers.samples(m, Settings(), "Others 1")
        self.assertEqual([x["at"] for x in found], ["00:06", "00:41"])  # both lines, not just a few
        self.assertEqual(found[0]["text"], "Morning. Budi here, I'll cover the budget first.")  # the whole line
        two = speakers.samples(m, Settings(), "Others 2")
        self.assertEqual(two[0]["at"], "00:44")
        self.assertTrue(two[0]["text"].startswith("Thanks. The campaign"))

    def test_a_sample_lasts_as_long_as_its_line_but_not_past_the_next_person_and_never_less_than_two_seconds(self):
        m = make("# Transcript\n\n[00:00:10] Others 1: Yes.\n[00:00:11] Others 2: Right, so what I wanted to say is something rather longer.\n[00:01:00] Others 1: " + "word " * 80 + "\n")
        found = {x["at"]: x for x in speakers.samples(m, Settings(), "Others 1")}
        self.assertEqual(found["00:10"]["end"] - found["00:10"]["start"], speakers.SAMPLE_MIN)  # very short, and Others 2 starts after 1 s
        self.assertAlmostEqual(found["01:00"]["end"] - found["01:00"]["start"], len(("word " * 80).strip()) / 15 + 1.0)  # as long as its words last, however long
        self.assertFalse(found["00:10"]["clear"])
        self.assertTrue(found["01:00"]["clear"])

    def test_clear_lines_come_before_those_where_someone_else_starts_and_a_very_short_line_comes_last(self):
        m = make("# Transcript\n\n[00:00:10] Others 1: Yes.\n[00:00:30] Others 1: This one is long but someone cuts in quickly.\n[00:00:31] Others 2: Hold on.\n[00:01:00] Others 1: A clear line of moderate length.\n")
        self.assertEqual([x["at"] for x in speakers.samples(m, Settings(), "Others 1")], ["01:00", "00:30", "00:10"])

    def test_the_system_track_starts_a_little_later_than_the_recording(self):
        self.assertEqual(speakers.track_time(make(), 80.0), 79.75)
        self.assertEqual(speakers.track_time(make(), 0.1), 0.0)

    def test_rows_list_each_speaker_with_the_name_and_where_it_came_from(self):
        m = make()
        claude(m, Settings(), {"Others 1": "Budi"})
        rows = speakers.rows(m, Settings())
        self.assertEqual([(r["label"], r["name"], r["by"]) for r in rows], [("Others 1", "Budi", "claude"), ("Others 2", None, None), ("Others 3", None, None)])
        self.assertEqual(rows[0]["lines"], 2)

    def test_audio_is_found_whichever_way_it_was_kept(self):
        m = make()
        self.assertIsNone(speakers.audio_file(m))
        (m.recordings_dir / "system.m4a").write_bytes(b"x")
        self.assertEqual(speakers.audio_file(m).name, "system.m4a")


REPLY = json.dumps({"speakers": [
    {"label": "Others 1", "name": "Budi", "evidence": "Budi here, I'll cover the budget"},
    {"label": "Others 2", "name": "Dina", "evidence": "Dina, over to you"},
    {"label": "Others 3", "name": "Andi", "evidence": "this line was never said"},  # no proof in the transcript
    {"label": "Others 9", "name": "Zed", "evidence": "Budi here, I'll cover the budget"},  # not a speaker
    {"label": "Me", "name": "Teguh", "evidence": "Morning everyone"},  # the user's own label is never renamed
], "people": ["Budi", "Dina", "Rina", "Vendor Co", "x" * 50, "Tokopedia"]})


class ClaudesAnswer(unittest.TestCase):
    def setUp(self):
        self.cfg = Settings()
        self.m = make()

    def test_only_what_is_proved_by_a_line_in_the_transcript_is_used(self):
        named = name_speakers.check(REPLY, self.m, self.cfg)
        self.assertEqual({k: v["name"] for k, v in named.items()}, {"Others 1": "Budi", "Others 2": "Dina"})
        self.assertEqual(named["Others 2"]["at"], "00:41")  # where the proof is

    def test_the_same_name_for_two_speakers_is_used_for_neither_unless_they_are_one_person(self):
        twice = json.dumps({"speakers": [{"label": "Others 1", "name": "Budi", "evidence": "Budi here, I'll cover"},
                                         {"label": "Others 3", "name": "Budi", "evidence": "Budi here, I'll cover"}]})
        self.assertEqual(name_speakers.check(twice, self.m, self.cfg), {})
        same = json.dumps({"speakers": [{"label": "Others 1", "name": "Budi", "evidence": "Budi here, I'll cover"},
                                        {"label": "Others 3", "name": "Budi", "evidence": "Budi here, I'll cover"}], "same": [["Others 1", "Others 3"]]})
        self.assertEqual(set(name_speakers.check(same, self.m, self.cfg)), {"Others 1", "Others 3"})

    def test_the_people_it_saw_mentioned_are_only_names_that_are_really_in_the_transcript(self):
        found, rest = name_speakers.people(REPLY, self.m, self.cfg)
        self.assertEqual(found, ["Budi", "Dina"])
        self.assertEqual(rest, ["Rina", "Vendor Co", "x" * 50, "Tokopedia"])  # not said anywhere (or no name): kept apart
        self.assertEqual(name_speakers.people("nonsense", self.m, self.cfg), ([], []))

    def test_the_suggestions_for_a_name_are_people_not_title_words_or_terms(self):
        m = make()
        claude(m, self.cfg, people=["Budi", "Dina"])
        speakers.rename(m, self.cfg, "Others 3", "Rina")
        cfg = Settings(vocabulary=["Tokopedia"])
        self.assertEqual(speakers.roster(m, cfg), ["Rina", "Budi", "Dina"])  # no "Weekly", "sync", "Tokopedia"

    def test_an_answer_that_is_not_json_names_nobody(self):
        for reply in ("I could not find any names.", "", "{broken", '{"speakers": "none"}'):
            self.assertEqual(name_speakers.check(reply, self.m, self.cfg), {}, reply)

    def test_json_inside_a_code_fence_still_works(self):
        self.assertEqual(len(name_speakers.check("```json\n" + REPLY + "\n```", self.m, self.cfg)), 2)

    def test_asking_claude_writes_the_names_and_remembers_it_looked(self):
        done = mock.Mock(returncode=0, stdout=REPLY, stderr="")
        with mock.patch.object(name_speakers.config, "find_claude", return_value="/bin/claude"), mock.patch.object(name_speakers, "_run_claude", return_value=done) as run:
            named = name_speakers.name_speakers(self.m, self.cfg)
        self.assertEqual(set(named), {"Others 1", "Others 2"})
        self.assertIn("] Budi: Morning.", self.m.transcript_file.read_text())
        self.assertTrue(speakers.checked(self.m))
        self.assertEqual(store.people(store.load(self.m)), ["Budi", "Dina"])
        self.assertIn(TRANSCRIPT.splitlines()[3], run.call_args[0][1])  # the transcript was sent as text
        self.assertNotIn("--allowedTools", run.call_args[0][0])  # and no tool is allowed

    def test_a_failure_of_claude_is_an_error_not_a_silent_success(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="not signed in")
        with mock.patch.object(name_speakers.config, "find_claude", return_value="/bin/claude"), mock.patch.object(name_speakers, "_run_claude", return_value=failed):
            with self.assertRaises(RuntimeError):
                name_speakers.name_speakers(self.m, self.cfg)
        self.assertFalse(speakers.checked(self.m))


class TheRecordAndTheHistory(unittest.TestCase):
    def setUp(self):
        self.cfg = Settings()
        self.m = make()
        speakers.record_lines(self.m, self.cfg)  # as transcribing does

    def spoken_by(self):
        return [s for _t, s, _x in speakers.lines(self.m)]

    def test_two_speakers_given_one_name_can_be_told_apart_and_taken_apart_again(self):
        speakers.rename(self.m, self.cfg, "Others 1", "Budi")
        speakers.rename(self.m, self.cfg, "Others 3", "Budi")  # merged: three lines now say Budi
        self.assertEqual(self.spoken_by(), ["Me", "Budi", "Budi", "Others 2", "Budi"])
        self.assertEqual([x["at"] for x in speakers.samples(self.m, self.cfg, "Others 3")], ["01:20"])  # its own lines only
        self.assertEqual({r["label"]: r["lines"] for r in speakers.rows(self.m, self.cfg)}, {"Others 1": 2, "Others 2": 1, "Others 3": 1})
        speakers.rename(self.m, self.cfg, "Others 3", "Rina")  # and apart again
        self.assertEqual(self.spoken_by(), ["Me", "Budi", "Budi", "Others 2", "Rina"])
        speakers.rename(self.m, self.cfg, "Others 1", "")
        self.assertEqual(self.spoken_by(), ["Me", "Others 1", "Others 1", "Others 2", "Rina"])

    def test_a_meeting_with_nothing_saved_gets_its_voices_before_its_names_first_change(self):
        m = make()
        self.assertFalse(m.speakers_file.exists())
        speakers.rename(m, self.cfg, "Others 1", "Budi")
        speakers.rename(m, self.cfg, "Others 3", "Budi")
        speakers.rename(m, self.cfg, "Others 3", "")
        self.assertEqual([s for _t, s, _x in speakers.lines(m)], ["Me", "Budi", "Budi", "Others 2", "Others 3"])

    def test_each_voice_is_written_once_per_run_of_lines_and_names_are_not_stored_twice(self):
        speakers.rename(self.m, self.cfg, "Others 1", "Budi")
        doc = json.loads(self.m.speakers_file.read_text())
        self.assertEqual([(v, len(keys)) for v, keys in doc["lines"]], [(1, 2), (2, 1), (3, 1)])
        self.assertEqual(sorted(doc), ["history", "label", "lines", "version"])
        self.assertEqual(self.m.speakers_file.read_text().count("Budi"), 1)
        self.assertNotIn("Others 1", self.m.speakers_file.read_text())

    def test_every_change_of_a_name_is_in_the_history(self):
        speakers.rename(self.m, self.cfg, "Others 1", "Budi")
        speakers.rename(self.m, self.cfg, "Others 1", "Bimo")
        speakers.rename(self.m, self.cfg, "Others 1", "Bimo")  # nothing changes: nothing to say
        speakers.rename(self.m, self.cfg, "Others 1", "")
        got = [(e["set"]["voice"], e["set"]["name"]) for e in speakers.history(self.m) if "set" in e]
        self.assertEqual(got, [(1, "Budi"), (1, "Bimo"), (1, "")])

    def ask(self, reply, code=0, error=""):
        done = mock.Mock(returncode=code, stdout=reply, stderr=error)
        with mock.patch.object(name_speakers.config, "find_claude", return_value="/bin/claude"), mock.patch.object(name_speakers, "_run_claude", return_value=done):
            return name_speakers.name_speakers(self.m, self.cfg)

    def test_claudes_answer_is_kept_once_with_all_its_proof_and_why_a_name_was_not_used(self):
        self.ask(json.dumps({"speakers": [
            {"label": "Others 1", "name": "Budi", "evidence": ["Budi here, I'll cover the budget", "this was never said by anyone"]},
            {"label": "Others 3", "name": "Andi", "evidence": ["Andi will take it from here"]},
            {"label": "Me", "name": "Teguh", "evidence": ["Morning everyone"]}], "people": ["Budi", "Nobody"]}))
        run = speakers.history(self.m)[-1]["claude"]
        self.assertEqual(run["proposals"][0], {"voice": 1, "name": "Budi", "proof": [["Budi here, I'll cover the budget", "00:06"], ["this was never said by anyone", None]]})
        self.assertEqual([(p.get("voice", p.get("label")), p["unused"]) for p in run["proposals"][1:]],
                         [(3, "none of the proof is in the transcript"), ("Me", "not a speaker of this transcript")])
        self.assertEqual((run["people"], run["people_not_found"]), (["Budi"], ["Nobody"]))
        self.assertNotIn("reply", run)  # everything in the answer is in the entry already
        self.assertEqual(speakers.saved(self.m), {"Others 1": {"name": "Budi", "by": "claude", "evidence": "Budi here, I'll cover the budget", "at": "00:06"}})

    def test_an_answer_that_says_more_than_the_entry_is_kept_as_it_came(self):
        reply = 'I am fairly sure.\n{"speakers": [], "people": []}'
        self.ask(reply)
        self.assertEqual(speakers.history(self.m)[-1]["claude"]["reply"], reply)

    def test_a_failure_of_claude_is_in_the_history_too(self):
        with self.assertRaises(RuntimeError):
            self.ask("", 1, "not signed in")
        self.assertEqual(speakers.history(self.m)[-1]["claude_failed"], {"code": 1, "error": "not signed in"})
        self.assertFalse(speakers.checked(self.m))

    def test_transcribing_again_starts_new_lines_and_only_your_names_still_hold(self):
        claude(self.m, self.cfg, {"Others 1": "Budi"})
        speakers.rename(self.m, self.cfg, "Others 3", "Rina")
        self.m.new_transcript_file.write_text(TRANSCRIPT)
        speakers.record_lines(self.m, self.cfg)
        speakers.apply_saved(self.m, self.cfg)
        self.assertEqual(self.spoken_by(), ["Me", "Others 1", "Others 1", "Others 2", "Rina"])
        self.assertEqual(speakers.history(self.m)[-1]["transcribed"], [1, 2, 3])
        self.assertEqual(list(speakers.saved(self.m)), ["Others 3"])
        self.assertTrue(any("claude" in e for e in speakers.history(self.m)))  # the history still says what Claude had named

    def test_a_damaged_file_is_set_aside_and_never_gets_in_the_way(self):
        self.m.speakers_file.write_text("{broken")
        speakers.rename(self.m, self.cfg, "Others 1", "Budi")
        self.assertEqual(self.spoken_by(), ["Me", "Budi", "Budi", "Others 2", "Others 3"])
        self.assertEqual(self.m.speakers_file.with_name("speakers.json.damaged").read_text(), "{broken")


OLD_NAMES = {"Others 1": {"by": "claude", "evidence": "Budi here, I'll cover the budget", "at": "00:06", "name": "Budi"},
             "Others 3": {"name": "Rina", "by": "user"}}


class OlderMeetings(unittest.TestCase):
    """Meetings that kept the speakers in meta.json, speakers.lines.json and speakers.log.json."""

    def setUp(self):
        self.cfg = Settings()
        named = TRANSCRIPT.replace("Others 1:", "Budi:").replace("Others 3:", "Rina:")
        self.m = make(named, speakers=OLD_NAMES, speakers_checked=True, people=["Budi", "Dina"], summary_stale=True)
        pairs = [("Others 1", 6, "Morning. Budi here, I'll cover the budget first."), ("Others 1", 41, "...so that is the Q4 number. Dina, over to you."),
                 ("Others 2", 44, "Thanks. The campaign went live on the third, and the numbers are looking good so far."), ("Others 3", 80, "Can I add something on the vendor side?")]
        self.lines = [[speakers._key(t, text), raw] for raw, t, text in pairs]
        self.m.old_speaker_lines_file.write_text(json.dumps({"version": 1, "lines": self.lines}))
        self.m.old_speakers_log_file.write_text(json.dumps({"events": [
            {"time": "2026-12-01T10:00:00", "event": "claude", "model": "default", "speakers": ["Others 1", "Others 2", "Others 3"],
             "accepted": {"Others 1": OLD_NAMES["Others 1"]}, "rejected": [{"label": "Others 2", "name": "Andi", "why": "none of the proof is in the transcript"}],
             "proofs": [{"label": "Others 1", "name": "Budi", "text": "Budi here, I'll cover the budget", "found": True, "at": "00:06"},
                        {"label": "Others 2", "name": "Andi", "text": "never said", "found": False, "at": None}], "people": ["Budi", "Dina"], "reply": "{...}"},
            {"time": "2026-12-01T10:00:00", "event": "name", "label": "Others 1", "from": "Others 1", "to": "Budi", "by": "claude"},
            {"time": "2026-12-01T10:05:00", "event": "name", "label": "Others 3", "from": "Others 3", "to": "Rina", "by": "user"}]}))

    def test_they_are_read_as_they_are_without_writing_anything(self):
        self.assertEqual(speakers.saved(self.m), OLD_NAMES)
        self.assertTrue(speakers.checked(self.m) and speakers.summary_stale(self.m))
        self.assertEqual([r["name"] for r in speakers.rows(self.m, self.cfg)], ["Budi", None, "Rina"])
        self.assertFalse(self.m.speakers_file.exists())
        self.assertTrue(self.m.old_speakers_log_file.exists())

    def test_the_first_change_converts_them_and_removes_the_old_files_and_fields(self):
        speakers.rename(self.m, self.cfg, "Others 2", "Dina")
        self.assertFalse(self.m.old_speaker_lines_file.exists() or self.m.old_speakers_log_file.exists())
        meta = self.m.read_meta()
        self.assertFalse(set(meta) & set(store.OLD_META_KEYS))
        self.assertEqual(meta["system_offset"], 0.25)  # the recording facts stay
        self.assertEqual({k: v["name"] for k, v in speakers.saved(self.m).items()}, {"Others 1": "Budi", "Others 2": "Dina", "Others 3": "Rina"})
        self.assertEqual(speakers.saved(self.m)["Others 1"], OLD_NAMES["Others 1"])
        doc = store.read(self.m)
        self.assertEqual([list(p) for p in store.line_pairs(doc)], self.lines)
        first = doc["history"][0]["claude"]
        self.assertEqual((first["people"], first["reply"]), (["Budi", "Dina"], "{...}"))
        self.assertEqual([(p["voice"], p["name"], p.get("unused")) for p in first["proposals"]], [(1, "Budi", None), (2, "Andi", "none of the proof is in the transcript")])
        self.assertTrue(doc["summary_stale"])
        self.assertIn("] Dina: Thanks.", self.m.transcript_file.read_text())

    def test_a_meeting_with_names_in_meta_json_only_converts_with_entries_that_have_no_time(self):
        self.m.old_speaker_lines_file.unlink()
        self.m.old_speakers_log_file.unlink()
        speakers.mark_summary_current(self.m)
        self.assertEqual(speakers.saved(self.m), OLD_NAMES)
        self.assertTrue(speakers.checked(self.m))
        self.assertEqual(store.people(store.load(self.m)), ["Budi", "Dina"])
        self.assertTrue(all(e["time"] is None for e in store.read(self.m)["history"]))
        self.assertEqual(self.m.speakers_file.read_text().count('"Dina"'), 1)  # the people are listed once
        self.assertEqual(sum("claude" in e for e in store.read(self.m)["history"]), 1)
        self.assertNotIn("speakers", self.m.read_meta())

    def test_a_meeting_never_checked_stays_unchecked(self):
        m = make(speakers={"Others 3": {"name": "Rina", "by": "user"}})
        self.assertFalse(speakers.checked(m))
        self.assertEqual(speakers.saved(m), {"Others 3": {"name": "Rina", "by": "user"}})

    def test_if_the_new_file_cannot_be_confirmed_the_old_ones_stay(self):
        with mock.patch.object(store, "names", side_effect=lambda doc: {}):
            store.prepare(self.m)
        self.assertTrue(self.m.old_speakers_log_file.exists())
        self.assertIn("speakers", self.m.read_meta())


class ResumingAfterNaming(unittest.TestCase):
    """A job paused (or cancelled) while the speakers were being named carries on with exactly what was left."""

    def setUp(self):
        self.m = make()
        self.said = []

    def run_after(self, cfg, summarize=None):
        with mock.patch.object(pipeline.config, "find_claude", return_value="/bin/claude"), \
                mock.patch.object(pipeline, "name_speakers") as ask, \
                mock.patch.object(pipeline, "summarize_meeting", return_value=self.m.folder / "summary-default.md") as summary, \
                mock.patch.object(pipeline, "finish", return_value=(self.m, self.m.folder / "summary.docx")):
            result = pipeline.after_transcript(self.m, cfg, "default", lambda report: self.said.append(str(report)), summarize)
        return result, ask, summary

    def test_the_speakers_are_named_and_then_the_summary_is_written(self):
        _r, ask, summary = self.run_after(Settings(auto_summarize=True))
        ask.assert_called_once()
        summary.assert_called_once()
        self.assertEqual(self.said, ["Naming speakers…", "Summarizing with Claude…"])

    def test_with_automatic_summaries_off_no_summary_is_written(self):
        result, ask, summary = self.run_after(Settings(auto_summarize=False))
        ask.assert_called_once()
        summary.assert_not_called()
        self.assertEqual(result, (self.m, self.m.transcript_file))

    def test_a_summary_job_still_writes_its_summary_when_automatic_summaries_are_off(self):
        _r, ask, summary = self.run_after(Settings(auto_summarize=False), summarize=True)
        ask.assert_called_once()
        summary.assert_called_once()

    def test_speakers_already_named_are_not_asked_about_again(self):
        claude(self.m, Settings())
        _r, ask, summary = self.run_after(Settings(auto_summarize=True))
        ask.assert_not_called()
        summary.assert_called_once()

    def test_running_the_step_again_keeps_the_names_you_chose(self):
        cfg = Settings()
        speakers.record_lines(self.m, cfg)
        speakers.rename(self.m, cfg, "Others 3", "Rina")
        speakers.apply_saved(self.m, cfg)  # the first, interrupted, run
        speakers.apply_saved(self.m, cfg)  # and the one on resume, over a transcript that already says Rina
        self.assertEqual(speakers.saved(self.m)["Others 3"]["name"], "Rina")
        self.assertIn("] Rina: Can I add", self.m.transcript_file.read_text())


class PipelineStep(unittest.TestCase):
    def setUp(self):
        self.cfg = Settings()
        self.m = make()
        self.said = []

    def test_a_failure_of_naming_never_fails_the_meeting(self):
        with mock.patch.object(pipeline.config, "find_claude", return_value="/bin/claude"), \
                mock.patch.object(pipeline, "name_speakers", side_effect=RuntimeError("offline")):
            pipeline.name_the_speakers(self.m, self.cfg, lambda report: self.said.append(str(report)))
        self.assertEqual(self.said[0], "Naming speakers…")
        self.assertTrue(self.said[1].startswith("Speaker names skipped: offline"))
        self.assertEqual(self.m.transcript_file.read_text(), TRANSCRIPT)

    def test_it_is_skipped_when_off_or_without_claude_or_without_speaker_separation(self):
        for cfg, claude in ((self.cfg.replace(name_speakers=False), "/bin/claude"), (self.cfg.replace(diarize=False), "/bin/claude"), (self.cfg, None)):
            with mock.patch.object(pipeline.config, "find_claude", return_value=claude), mock.patch.object(pipeline, "name_speakers") as ask:
                pipeline.name_the_speakers(self.m, cfg, lambda report: self.said.append(str(report)))
            ask.assert_not_called()
        self.assertEqual(self.said, [])

    def test_a_pause_while_claude_is_working_goes_up(self):
        from meeting_transcriber.core.control import Stopped

        with mock.patch.object(pipeline.config, "find_claude", return_value="/bin/claude"), \
                mock.patch.object(pipeline, "name_speakers", side_effect=Stopped("pause")):
            with self.assertRaises(Stopped):
                pipeline.name_the_speakers(self.m, self.cfg, lambda report: self.said.append(str(report)))


if __name__ == "__main__":
    unittest.main()
