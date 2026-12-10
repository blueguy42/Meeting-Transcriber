"""Text is read and written as UTF-8 whatever the system locale, and a text document is decoded the way it was written."""

import locale
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from meeting_transcriber.meetings import document_readers, documents
from meeting_transcriber.meetings.meeting import Meeting

ROOT = Path(__file__).resolve().parents[1]


class TextDocumentEncoding(unittest.TestCase):
    """a text file without a byte-order mark was decoded as UTF-16 whenever it was not valid UTF-8 and had an even
    number of bytes, which turned an ordinary Windows-1252 / Latin-1 file into CJK characters."""

    def test_a_legacy_8_bit_file_is_not_read_as_utf16(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "agenda.txt"
            p.write_bytes("Agenda rapat: café budget\n".encode("cp1252"))  # 26 bytes, not UTF-8
            text = document_readers.read_text_file(p)
            self.assertTrue(text.startswith("Agenda rapat: caf"), text)
            self.assertIn("budget", text)

    def test_a_legacy_windows_or_latin1_file_keeps_its_accents(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "agenda.txt"
            for text, enc in (("Agenda: café, Résumé, naïve, Größe\n", "cp1252"), ("Agenda: café, señor\n", "latin-1"),
                              ("Budget: 5 € “approved” – done…\n", "cp1252")):
                p.write_bytes(text.encode(enc))
                self.assertEqual(document_readers.read_text_file(p), text, enc)

    def test_bytes_windows_1252_leaves_unassigned_are_replaced_not_a_failure(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "odd.txt"
            p.write_bytes(b"caf\xe9 \x81\x8d\x8f\x90\x9d end")
            self.assertEqual(document_readers.read_text_file(p), "café \ufffd\ufffd\ufffd\ufffd\ufffd end")

    def test_utf16_with_a_bom_and_utf8_still_read(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.txt"
            for enc in ("utf-16", "utf-16-le", "utf-16-be"):
                bom = {"utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}.get(enc, b"")
                p.write_bytes(bom + "Rapat: anggaran ✓\n".encode(enc))
                self.assertEqual(document_readers.read_text_file(p), "Rapat: anggaran ✓\n", enc)
            p.write_bytes("﻿Rapat: anggaran ✓\n".encode("utf-8"))
            self.assertEqual(document_readers.read_text_file(p), "Rapat: anggaran ✓\n")

    def test_the_whole_document_flow_keeps_the_text(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            src = t / "notulen.txt"
            src.write_bytes("Penanggung jawab: Dina, tenggat Jumat\n".encode("cp1252"))  # plain ASCII, even length
            src.write_bytes(src.read_bytes() + "Résumé.\n".encode("cp1252"))  # 46 bytes: even, not UTF-8
            meeting = Meeting(t / "meeting")
            new, skipped = documents.add(meeting, [src], 0, False)
            self.assertEqual(skipped, [])
            documents.process(meeting, new[0])
            d = documents.get(meeting, new[0]["id"])
            text = documents.extracted_file(meeting, d).read_text(encoding="utf-8")
            self.assertIn("Penanggung jawab: Dina, tenggat Jumat", text)
            self.assertIn("Résumé.", text)


def _locale_available(name: str) -> bool:
    try:
        old = locale.setlocale(locale.LC_CTYPE)
        locale.setlocale(locale.LC_CTYPE, name)
        locale.setlocale(locale.LC_CTYPE, old)
        return True
    except locale.Error:
        return False


LATIN1 = "en_US.ISO8859-1"


@unittest.skipUnless(_locale_available(LATIN1), f"the {LATIN1} locale is not installed")
class FilesAreUtf8WhateverTheLocale(unittest.TestCase):
    """transcripts, speakers.json, summaries, prompts and config.toml were read and written in the locale's encoding
    (Path.read_text()/write_text() without encoding=), while notes and documents use UTF-8. Under any locale that is not
    UTF-8 (and on Windows, where it is cp1252) a transcript read back as mojibake and naming a speaker with a character
    outside that code page crashed. Run in a child process so the locale really is Latin-1."""

    SCRIPT = textwrap.dedent(
        """
        import json, sys, tempfile
        from pathlib import Path
        from meeting_transcriber.meetings import speakers, speaker_store
        from meeting_transcriber.meetings.meeting import Meeting
        from meeting_transcriber.settings import api, config
        from meeting_transcriber.settings.model import Settings

        out = {}
        m = Meeting(Path(tempfile.mkdtemp()) / "2026-10-20_1030 - Rapat")
        m.folder.mkdir(parents=True)
        line = "Terima kasih … ⚠ Budi"
        m.transcript_file.write_bytes(("# Transcript\\n\\n[00:00:01.000] Others 1: " + line + "\\n"
                                       "[00:00:04.000] Others 2: Baik\\n").encode("utf-8"))
        out["lines"] = [list(x) for x in speakers.lines(m)]
        cfg = Settings()
        speakers.record_lines(m, cfg)
        speakers.rename(m, cfg, "Others 1", "Budi ✓")
        out["transcript"] = m.transcript_file.read_bytes().decode("utf-8")
        out["names"] = {k: v["name"] for k, v in speakers.saved(m).items()}
        config.ensure_settings()
        api.save_values({"my_label": "Saya ✓"})
        out["label"] = config.load().my_label
        api.new_prompt("Catatan", "Ringkas rapat ✓\\n")
        out["prompt"] = (config.prompts_dir() / "Catatan.md").read_bytes().decode("utf-8")
        from meeting_transcriber.summary.summarize import _run_claude
        echo = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"]
        out["claude"] = _run_claude(echo, "Ringkasan ✓ …", str(m.folder), None).stdout
        print(json.dumps(out))
        """
    )

    def test_round_trip_under_a_latin1_locale(self):
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("LC_", "PYTHONUTF8", "PYTHONIOENCODING"))}
            env.update(LANG=LATIN1, LC_ALL=LATIN1, PYTHONUTF8="0", HOME=home, PYTHONIOENCODING="utf-8",
                       PYTHONPATH=str(ROOT / "src"))
            r = subprocess.run([sys.executable, "-c", self.SCRIPT], capture_output=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            import json

            out = json.loads(r.stdout.decode("utf-8").strip().splitlines()[-1])
            self.assertEqual(out["lines"][0], [1.0, "Others 1", "Terima kasih … ⚠ Budi"])
            self.assertIn("[00:00:01.000] Budi ✓: Terima kasih … ⚠ Budi", out["transcript"])
            self.assertEqual(out["names"].get("Others 1"), "Budi ✓")
            self.assertEqual(out["label"], "Saya ✓")
            self.assertEqual(out["prompt"], "Ringkas rapat ✓\n")
            self.assertEqual(out["claude"], "Ringkasan ✓ …")


if __name__ == "__main__":
    unittest.main()
