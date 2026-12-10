"""A summary's title becomes part of the meeting folder's name, so it must be a name every system and cloud drive
accepts. Only the first summary renames the folder."""

import tempfile
import unittest
from pathlib import Path

from meeting_transcriber.meetings.meeting import Meeting
from meeting_transcriber.processing.pipeline import clean_title, rename_with_title


class CleanTitle(unittest.TestCase):
    def test_characters_a_system_refuses_become_spaces(self):
        self.assertEqual(clean_title('Q4: Budget/Plan? "Final" <draft> a|b\\c*d\x07e\x7f'), "Q4 Budget Plan Final draft a b c d e")

    def test_no_leading_or_trailing_dots_dashes_or_spaces(self):
        for raw in ("  ...Review...  ", "- Review -", ".Review.", "Review . ."):
            self.assertEqual(clean_title(raw), "Review", raw)

    def test_at_most_the_limit_and_not_ending_in_a_cut_space_or_dot(self):
        self.assertEqual(clean_title("word " * 30), ("word " * 12).strip())
        self.assertLessEqual(len(clean_title("x" * 200)), 60)
        self.assertEqual(clean_title("a" * 59 + ". b"), "a" * 59)

    def test_names_windows_keeps_for_devices_are_not_used(self):
        for raw in ("CON", "con", "PRN", "AUX", "NUL", "nul.txt", "COM1", "com9", "LPT3", "LPT¹", "  CON.  "):
            self.assertEqual(clean_title(raw), "", raw)
        for raw in ("Console review", "CONTRACT", "Auxiliary staff", "COM10 rollout", "Prn update", "Null results"):
            self.assertEqual(clean_title(raw), raw, raw)

    def test_nothing_usable_is_empty(self):
        for raw in ("", "   ", "...", "<>|", "/\\"):
            self.assertEqual(clean_title(raw), "", raw)


class RenameWithTitle(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def renamed(self, heading: str) -> str:
        m = Meeting(self.root / "2026-12-10_0900")
        m.create()
        s = m.folder / "summary-default.md"
        s.write_text(f"# {heading}\n\nText.\n", encoding="utf-8")
        name = rename_with_title(m, s).folder.name
        (self.root / name).rename(self.root / f"done-{len(list(self.root.iterdir()))}")
        return name

    def test_the_title_is_added_after_the_date(self):
        self.assertEqual(self.renamed("Billing launch: go/no-go"), "2026-12-10_0900 - Billing launch go no-go")

    def test_a_title_with_nothing_usable_keeps_the_date_only_name(self):
        for heading in ("CON", "<>", "..."):
            self.assertEqual(self.renamed(heading), "2026-12-10_0900", heading)


if __name__ == "__main__":
    unittest.main()
