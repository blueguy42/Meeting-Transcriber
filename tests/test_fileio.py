"""Writing a file in one step: a reader or a crash sees the old content or the new, never half, and nothing is left behind."""

import json
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path

from meeting_transcriber.core import fileio


class AtomicWrites(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "meta.json"

    def leftovers(self):
        return sorted(p.name for p in self.dir.iterdir() if p.name != self.file.name)

    def test_text_bytes_and_json_are_written_exactly(self):
        fileio.write_text(self.file, "café\nline two\n")
        self.assertEqual(self.file.read_bytes(), "café\nline two\n".encode("utf-8"))  # (\n on every system)
        fileio.write_bytes(self.file, b"\x00\x01")
        self.assertEqual(self.file.read_bytes(), b"\x00\x01")
        fileio.write_json(self.file, {"a": [1, "é"]}, ensure_ascii=False)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"a": [1, "é"]})
        self.assertEqual(self.leftovers(), [])

    def test_a_write_that_fails_half_way_leaves_the_old_file_and_no_temporary_one(self):
        self.file.write_text("old", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            with fileio.atomic_path(self.file) as tmp:
                tmp.write_text("half of the n", encoding="utf-8")
                raise RuntimeError("disk full")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "old")
        self.assertEqual(self.leftovers(), [])

    def test_a_replaced_file_keeps_its_permissions_and_a_new_one_follows_the_umask(self):
        self.file.write_text("old", encoding="utf-8")
        self.file.chmod(0o600)
        fileio.write_text(self.file, "new")
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        old = os.umask(0o022)
        try:
            fresh = self.dir / "fresh.txt"
            fileio.write_text(fresh, "x")
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o644)

    def test_readers_never_see_half_a_file_while_writers_race(self):
        big = [("A" * 200_000), ("B" * 300_000)]
        fileio.write_text(self.file, big[0])
        stop, seen = threading.Event(), set()

        def writer(text):
            while not stop.is_set():
                fileio.write_text(self.file, text)

        threads = [threading.Thread(target=writer, args=(t,)) for t in big]
        for t in threads:
            t.start()
        for _ in range(300):
            seen.add(self.file.read_text(encoding="utf-8"))
        stop.set()
        for t in threads:
            t.join()
        self.assertLessEqual(seen, set(big))  # only ever one whole version or the other
        self.assertEqual(self.leftovers(), [])


if __name__ == "__main__":
    unittest.main()
