"""The popups build their HTML from the app's data (meeting titles, speaker names, document names) with `esc()` from
popup/common.js. Run headless in JavaScriptCore: no window opens."""

import re
import sys
import unittest
from pathlib import Path

COMMON = Path(__file__).resolve().parents[1] / "src" / "meeting_transcriber" / "web" / "popup" / "common.js"


@unittest.skipUnless(sys.platform == "darwin", "JavaScriptCore through PyObjC is macOS")
class Escaping(unittest.TestCase):
    def setUp(self):
        from JavaScriptCore import JSContext

        line = next(l for l in COMMON.read_text(encoding="utf-8").splitlines() if re.match(r"\s*const esc = ", l))
        self.js = JSContext.alloc().init()
        self.js.evaluateScript_(line.replace("const esc", "var esc", 1))

    def esc(self, text: str) -> str:
        self.js.setObject_forKeyedSubscript_(text, "input")
        return self.js.evaluateScript_("esc(input)").toString()

    def test_every_character_that_can_end_text_or_an_attribute_is_escaped(self):
        self.assertEqual(self.esc("""<b>Q&A</b> "quoted" and 'single'"""),
                         "&lt;b&gt;Q&amp;A&lt;/b&gt; &quot;quoted&quot; and &#39;single&#39;")

    def test_a_name_cannot_leave_a_single_quoted_attribute(self):
        out = self.esc("x' onmouseover='alert(1)")
        self.assertNotIn("'", out)

    def test_ordinary_text_is_unchanged(self):
        for text in ("Quarterly planning · Thu 16:20", "Budi, Rina — finance", "café ✓ 5 €"):
            self.assertEqual(self.esc(text), text)


if __name__ == "__main__":
    unittest.main()
