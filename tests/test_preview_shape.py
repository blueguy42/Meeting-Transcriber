"""The preview window takes the shape of what it shows: a picture's, or a document's first page."""

import tempfile
import unittest
import zipfile
from pathlib import Path

import openpyxl
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from meeting_transcriber.bar.preview import LARGEST, SMALLEST, view_size
from meeting_transcriber.bar.shape import A4, TEXT, aspect


class Shapes(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def picture(self, name, size, **kwargs):
        Image.new("RGB", size, "white").save(self.dir / name, **kwargs)
        return self.dir / name

    def test_a_picture_has_its_own_shape_also_one_taken_sideways(self):
        self.assertAlmostEqual(aspect(self.picture("shot.jpg", (590, 320))), 590 / 320)
        turned = Image.Exif()
        turned[0x0112] = 6  # shown turned a quarter
        self.assertAlmostEqual(aspect(self.picture("photo.jpg", (400, 300), exif=turned)), 300 / 400)

    def test_a_pdf_has_the_shape_of_its_first_page(self):
        first, second = Image.new("RGB", (800, 500), "white"), Image.new("RGB", (500, 800), "white")
        first.save(self.dir / "two.pdf", save_all=True, append_images=[second])
        self.assertAlmostEqual(aspect(self.dir / "two.pdf"), 1.6, places=2)

    def word(self, body):
        path = self.dir / "a.docx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
        return path

    def test_a_word_file_has_the_shape_of_its_first_section(self):
        page = '<w:sectPr><w:pgSz w:w="{}" w:h="{}"/></w:sectPr>'
        self.assertAlmostEqual(aspect(self.word(f"<w:p><w:pPr>{page.format(15840, 12240)}</w:pPr></w:p>{page.format(12240, 15840)}")), 15840 / 12240)
        self.assertEqual(aspect(self.word("<w:p/>")), A4)  # it does not say

    def test_a_presentation_has_the_shape_of_its_slides(self):
        deck = Presentation()
        deck.slide_width, deck.slide_height = Inches(16), Inches(9)
        deck.save(self.dir / "deck.pptx")
        self.assertAlmostEqual(aspect(self.dir / "deck.pptx"), 16 / 9)

    def test_a_spreadsheet_has_the_shape_of_the_page_its_first_sheet_prints_on(self):
        book = openpyxl.Workbook()
        book.create_sheet("Second").page_setup.orientation = "portrait"
        book.save(self.dir / "plain.xlsx")
        self.assertEqual(aspect(self.dir / "plain.xlsx"), A4)
        book.worksheets[0].page_setup.orientation = "landscape"
        book.worksheets[0].page_setup.paperSize = 1
        book.save(self.dir / "wide.xlsx")
        self.assertAlmostEqual(aspect(self.dir / "wide.xlsx"), 11 / 8.5)

    def test_text_is_somewhat_landscape_and_a_broken_file_is_a_page(self):
        for name in ("a.txt", "a.md"):
            (self.dir / name).write_text("hello")
            self.assertEqual(aspect(self.dir / name), TEXT)
        (self.dir / "broken.docx").write_text("not a zip file")
        with self.assertLogs("meeting_transcriber.bar.shape"):
            self.assertEqual(aspect(self.dir / "broken.docx"), A4)

    def test_the_view_keeps_the_shape_inside_the_room_there_is(self):
        for ratio in (A4, TEXT, 16 / 9, 590 / 320, 1.0):
            for room in ((1200, 900), (700, 600)):
                w, h = view_size(ratio, *room)
                self.assertAlmostEqual(w / h, ratio, delta=0.01)
                self.assertLessEqual(w, min(LARGEST[0], room[0]))
                self.assertLessEqual(h, min(LARGEST[1], room[1]))
        self.assertEqual(view_size(0.1, 1200, 900), (SMALLEST[0], LARGEST[1]))  # very tall: as narrow as the title bar allows
        self.assertEqual(view_size(20, 1200, 900), (LARGEST[0], SMALLEST[1]))  # very flat


if __name__ == "__main__":
    unittest.main()
