"""The Word export of a summary: text planted in a meeting cannot reach Word as raw XML. Runs the real pandoc."""

import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from meeting_transcriber.meetings.meeting import Meeting

HAS_PANDOC = shutil.which("pandoc") is not None or bool(getattr(__import__("pypandoc"), "get_pandoc_path", lambda: "")())


@unittest.skipUnless(HAS_PANDOC, "pandoc is not installed")
class WordExportKeepsPlantedWordXmlOut(unittest.TestCase):
    """summary.md is written by Claude after reading meeting content, so it can carry text planted in a meeting.
    pandoc's Markdown passes ```{=openxml} blocks and `...`{=openxml} spans straight into word/document.xml, so a planted
    INCLUDEPICTURE / INCLUDETEXT field ended up in summary.docx: Word fetches the URL (a tracking beacon, and on Windows an
    NTLM credential leak for a \\\\server path) or pulls in a local file when the fields are updated. The export already
    blocked such images; raw Word XML must not get through either."""

    def test_raw_openxml_is_dropped_and_the_rest_is_kept(self):
        from PIL import Image

        from meeting_transcriber.summary.docx_export import export_docx

        with tempfile.TemporaryDirectory() as t:
            meeting = Meeting(Path(t) / "meeting")
            meeting.shots_dir.mkdir(parents=True)
            Image.new("RGB", (8, 8), "white").save(meeting.shots_dir / "shot_00010.jpg")
            Image.new("RGB", (8, 8), "red").save(meeting.folder.parent / "outside.jpg")
            md = meeting.folder / "summary-default.md"
            md.write_text(
                "# Rapat\n\nTeks biasa tetap ada.\n\n"
                "```{=openxml}\n<w:p><w:r><w:fldChar w:fldCharType=\"begin\"/></w:r><w:r><w:instrText> INCLUDEPICTURE "
                "\"http://127.0.0.1:9/pixel.png\" \\d </w:instrText></w:r><w:r><w:fldChar w:fldCharType=\"end\"/></w:r></w:p>\n```\n\n"
                "Sebaris `<w:r><w:instrText>INCLUDETEXT \"/etc/hosts\"</w:instrText></w:r>`{=openxml} di sini.\n\n"
                "![Slide](shots/shot_00010.jpg)\n\n![Bocor](shots/../../outside.jpg)\n",
                encoding="utf-8",
            )
            out = export_docx(meeting, md)
            with zipfile.ZipFile(out) as z:
                xml = z.read("word/document.xml").decode("utf-8")
                media = [n for n in z.namelist() if n.startswith("word/media/")]
            self.assertNotIn("INCLUDEPICTURE", xml)
            self.assertNotIn("INCLUDETEXT", xml)
            self.assertNotIn("127.0.0.1", xml)
            self.assertIn("Teks biasa tetap ada.", xml)
            self.assertIn("di sini.", xml)
            self.assertEqual(len(media), 1, media)  # the screenshot, not the file outside the meeting


@unittest.skipUnless(HAS_PANDOC, "pandoc is not installed")
class WordExportKeepsLocalAndNetworkLinksOut(unittest.TestCase):
    """A link to a file or a network share in summary.docx: on Windows, Word reaching for \\server\share sends the
    user's sign-in hash to that server. Such links become plain text; web and mail links stay links."""

    def export(self, markdown: str) -> str:
        from meeting_transcriber.summary.docx_export import export_docx

        t = Path(tempfile.mkdtemp())
        meeting = Meeting(t / "meeting")
        meeting.folder.mkdir(parents=True)
        md = meeting.folder / "summary-default.md"
        md.write_text(markdown, encoding="utf-8")
        with zipfile.ZipFile(export_docx(meeting, md)) as z:
            return z.read("word/document.xml").decode("utf-8") + z.read("word/_rels/document.xml.rels").decode("utf-8")

    def test_file_and_share_links_become_their_text(self):
        xml = self.export(
            "# Rapat\n\n"
            "[the minutes](file://fileserver/share/minutes.docx), [budget](\\\\fileserver\\share\\budget.xlsx), "
            "[notes](//fileserver/share/notes), [old](smb://nas/team/old.pdf), [drive](C:/Users/budi/plan.docx), "
            "[root](/etc/hosts) and <file:///etc/passwd>.\n"
        )
        for target in ("fileserver", "nas/team", "/etc/", "Users/budi"):
            self.assertNotIn(f'Target="{target}', xml)
            self.assertNotRegex(xml, rf'Target="[^"]*{target}')
        for text in ("the minutes", "budget", "notes", "old", "drive", "root"):
            self.assertIn(text, xml)  # the words stay

    def test_web_and_mail_links_are_kept(self):
        xml = self.export("See [the plan](https://example.com/plan) or [mail Dina](mailto:dina@example.com) or [a slide](shots/s.jpg).\n")
        self.assertIn('Target="https://example.com/plan"', xml)
        self.assertIn('Target="mailto:dina@example.com"', xml)


if __name__ == "__main__":
    unittest.main()
