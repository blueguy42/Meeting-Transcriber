"""Other speakers counted with letters or Roman numerals: the labels, what speakers.json keeps, and naming them."""

import json
import unittest
from unittest import mock

from meeting_transcriber.meetings import numbering
from meeting_transcriber.meetings import speaker_store as store
from meeting_transcriber.meetings import speakers
from meeting_transcriber.settings.model import Settings
from meeting_transcriber.summary import name_speakers
from meeting_transcriber.transcription.segments import label_speakers

from test_speakers import TRANSCRIPT, make


def transcribed(style, one, two, three):
    cfg = Settings(others_numbering=style)
    m = make(TRANSCRIPT.replace("Others 1", f"Others {one}").replace("Others 2", f"Others {two}").replace("Others 3", f"Others {three}"))
    speakers.record_lines(m, cfg)
    return m, cfg


class Writing(unittest.TestCase):
    def test_each_style_writes_and_reads_back_its_numbers(self):
        self.assertEqual([numbering.write(n, "letters") for n in (1, 2, 26, 27, 28)], ["A", "B", "Z", "AA", "AB"])
        self.assertEqual([numbering.write(n, "roman") for n in (1, 2, 4, 9, 12)], ["I", "II", "IV", "IX", "XII"])
        for style in numbering.STYLES:
            for n in range(1, 80):
                self.assertEqual(numbering.read(numbering.write(n, style), style), n)

    def test_what_is_not_written_that_way_is_not_read(self):
        for text, style in (("A", "numbers"), ("1", "letters"), ("a", "letters"), ("IIII", "roman"), ("A", "roman"), ("Budi", "letters"), ("", "roman")):
            self.assertIsNone(numbering.read(text, style), (text, style))

    def test_the_transcript_gets_the_chosen_labels(self):
        segs = [{"start": 0.0, "end": 4.0, "speaker": "Others"}, {"start": 5.0, "end": 9.0, "speaker": "Others"}]
        out = label_speakers(segs, [(0.0, 4.0, 0), (5.0, 9.0, 1)], 0.0, "Others", "roman")
        self.assertEqual([s["speaker"] for s in out], ["Others I", "Others II"])


class Naming(unittest.TestCase):
    def test_the_voices_are_kept_as_numbers_and_only_the_style_is_added(self):
        for style, labels in (("letters", ("A", "B", "C")), ("roman", ("I", "II", "III"))):
            m, cfg = transcribed(style, *labels)
            doc = json.loads(m.speakers_file.read_text())
            self.assertEqual((doc["label"], doc["numbering"], doc["history"][-1]["transcribed"]), ("Others", style, [1, 2, 3]))
            self.assertEqual([voice for voice, _keys in doc["lines"]], [1, 2, 3])
            self.assertEqual(speakers.raw_labels(m, cfg), [f"Others {x}" for x in labels])

    def test_numbers_are_stored_as_before(self):
        m, _cfg = transcribed("numbers", 1, 2, 3)
        self.assertNotIn("numbering", json.loads(m.speakers_file.read_text()))

    def test_claude_and_you_can_name_them_and_take_the_name_back(self):
        m, cfg = transcribed("letters", "A", "B", "C")
        reply = json.dumps({"speakers": [{"label": "Others A", "name": "Budi", "evidence": ["Budi here, I'll cover the budget"]}]})
        named, proposals = name_speakers.judge(reply, m, cfg)
        self.assertEqual(list(named), ["Others A"])
        speakers.add_claude_run(m, cfg, {"model": "default", "proposals": proposals, "same": [], "people": [], "people_not_found": []})
        speakers.rename(m, cfg, "Others C", "Rina")
        text = m.transcript_file.read_text()
        self.assertIn("Budi: Morning. Budi here", text)
        self.assertIn("Rina: Can I add something", text)
        self.assertEqual([(r["label"], r["name"], r["lines"]) for r in speakers.rows(m, cfg)],
                         [("Others A", "Budi", 2), ("Others B", None, 1), ("Others C", "Rina", 1)])
        speakers.rename(m, cfg, "Others C", "")
        self.assertIn("Others C: Can I add something", m.transcript_file.read_text())

    def test_a_meeting_keeps_its_own_style_when_the_setting_changes(self):
        m, _cfg = transcribed("roman", "I", "II", "III")
        later = Settings(others_numbering="letters", others_label="Guest")
        self.assertEqual(speakers.raw_labels(m, later), ["Others I", "Others II", "Others III"])
        speakers.rename(m, later, "Others II", "Dina")
        self.assertIn("Dina: Thanks.", m.transcript_file.read_text())
        old = make()  # nothing recorded about it: numbered
        self.assertEqual(speakers.raw_labels(old, Settings(others_numbering="letters")), ["Others 1", "Others 2", "Others 3"])

    def test_transcribing_again_in_another_style_keeps_the_names_you_chose(self):
        m, cfg = transcribed("numbers", 1, 2, 3)
        speakers.rename(m, cfg, "Others 2", "Dina")
        again = Settings(others_numbering="letters")
        m.transcript_file.write_text(TRANSCRIPT.replace("Others 1", "Others A").replace("Others 2", "Others B").replace("Others 3", "Others C"))
        speakers.record_lines(m, again)
        speakers.apply_saved(m, again)
        self.assertIn("Dina: Thanks.", m.transcript_file.read_text())
        self.assertEqual(store.names(store.load(m)), {"Others B": {"name": "Dina", "by": "user"}})

    def test_claude_is_told_the_labels_this_transcript_uses(self):
        m, _cfg = transcribed("letters", "A", "B", "C")
        answer = mock.Mock(returncode=0, stdout='{"speakers": [], "same": [], "people": []}', stderr="")
        with mock.patch.object(name_speakers.config, "find_claude", return_value="claude"), mock.patch.object(name_speakers, "_run_claude", return_value=answer) as run:
            name_speakers.name_speakers(m, Settings(others_numbering="roman"))
        prompt = run.call_args.args[1]
        self.assertIn('labelled "Others A", "Others B"', prompt)
        self.assertNotIn('"Others I"', prompt)


if __name__ == "__main__":
    unittest.main()
