"""Reading the text out of a document: one reader per kind of file, each `(path, ocr_on, progress, check) -> (text, detail,
note)`. `progress(fraction)` reports how far it has got; `check()` raises document_store.Cancelled once the document was
deleted, and is called between pages and pictures. Pictures are read by the platform's text recognition (ocr.py; Apple Vision
on macOS) when OCR is on, and PDFs by its PDF reader (PDFKit)."""

import hashlib
import logging
import re
import zipfile
from collections.abc import Callable
from pathlib import Path

from .. import platforms
from . import ocr
from .document_store import IMAGE, MAX_PAGES

log = logging.getLogger(__name__)


def read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    # UTF-16 only with its byte-order mark: without one almost any even-length 8-bit file "decodes" as UTF-16 (into CJK)
    for enc in ("utf-8-sig",) + (("utf-16",) if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ()):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    # Neither: an older or Windows-made file in a legacy 8-bit encoding. Windows-1252 is right for Western text (and a
    # superset of Latin-1 for every printable character); its five unassigned bytes become U+FFFD instead of failing.
    return raw.decode("cp1252", errors="replace")


def _media_images(path: Path, prefix: str) -> list[tuple[str, bytes]]:
    """The pictures inside a Word / PowerPoint / Excel file (they are zip files), without duplicates, in file order."""
    out, seen = [], set()
    with zipfile.ZipFile(path) as z:
        for name in sorted(z.namelist(), key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)]):
            if name.startswith(prefix) and Path(name).suffix.lower() in IMAGE:
                data = z.read(name)
                h = hashlib.sha1(data).hexdigest()
                if h not in seen:
                    seen.add(h)
                    out.append((name, data))
    return out


def _ocr_pictures(pictures, progress, check: Callable[[], None]) -> list[str]:
    chunks = []
    pictures = pictures[:MAX_PAGES]
    for i, (name, data) in enumerate(pictures, 1):
        check()
        try:
            lines = ocr.read_picture(data, skip_small=True)
            if lines:
                chunks.append(f"--- picture {i} ({Path(name).name}) ---\n" + "\n".join(lines))
        except Exception:
            log.exception("OCR of an embedded picture failed")
        progress(i / len(pictures))
    return chunks


def read_pdf(path: Path, ocr_on: bool, progress, check: Callable[[], None]) -> tuple[str, str, str]:
    """-> (text, detail, note). Page text where the PDF has it; with OCR on, every page is also read as a picture and the
    lines that are not in the page's text are added (screenshots, scans)."""
    doc = platforms.current().pdf.open(path)
    pages = doc.page_count
    parts, scanned = [], 0
    can_ocr = ocr_on and ocr.available()
    for i in range(pages):
        check()
        layer = doc.text(i)
        text = layer
        if can_ocr and i < MAX_PAGES:
            try:
                lines = doc.read_page(i)
                extra = ocr.new_lines(lines, layer) if layer else lines
                if extra:
                    text = (layer + "\n" if layer else "") + "\n".join(extra)
                    if not layer:
                        scanned += 1
            except Exception:
                log.exception("OCR of a page failed")
        if text:
            parts.append(f"--- page {i + 1} ---\n{text}")
        progress((i + 1) / max(pages, 1))
    detail = f"{pages} page{'s' if pages != 1 else ''}"
    note = ""
    if not parts:
        note = "Scanned pages: turn on OCR to read them" if not ocr_on else ""
    elif pages > MAX_PAGES and can_ocr:
        note = f"Text in images was read on the first {MAX_PAGES} pages only"
    return "\n\n".join(parts), detail, note


def read_docx(path: Path, ocr_on: bool, progress, check: Callable[[], None]) -> tuple[str, str, str]:
    import pypandoc

    text = pypandoc.convert_file(str(path), "plain", format="docx", extra_args=["--wrap=none"]).strip()
    pictures = _media_images(path, "word/media/")
    detail = f"{len(pictures)} picture{'s' if len(pictures) != 1 else ''}" if pictures else "Text"
    chunks = _ocr_pictures(pictures, progress, check) if (ocr_on and pictures and ocr.available()) else []
    return "\n\n".join([t for t in [text] + chunks if t]), detail, ""


def read_pptx(path: Path, ocr_on: bool, progress, check: Callable[[], None]) -> tuple[str, str, str]:
    from pptx import Presentation

    prs = Presentation(str(path))
    parts = []
    for i, slide in enumerate(prs.slides, 1):
        check()
        texts = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                texts.append(shape.text_frame.text.strip())
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    texts.append(" | ".join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                texts.append("Notes: " + notes)
        if texts:
            parts.append(f"--- slide {i} ---\n" + "\n".join(texts))
    pictures = _media_images(path, "ppt/media/")
    chunks = _ocr_pictures(pictures, progress, check) if (ocr_on and pictures and ocr.available()) else []
    n = len(prs.slides)
    return "\n\n".join(parts + chunks), f"{n} slide{'s' if n != 1 else ''}", ""


def read_xlsx(path: Path, ocr_on: bool, progress, check: Callable[[], None]) -> tuple[str, str, str]:
    import openpyxl

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        check()
        rows = []
        for n, row in enumerate(ws.iter_rows(values_only=True)):
            if n >= 2000:
                rows.append("(more rows not read)")
                break
            cells = ["" if v is None else str(v) for v in row]
            if any(cells):
                rows.append(" | ".join(cells).rstrip(" |"))
        if rows:
            parts.append(f"--- sheet {ws.title} ---\n" + "\n".join(rows))
    sheets = len(wb.worksheets)
    wb.close()
    pictures = _media_images(path, "xl/media/")
    chunks = _ocr_pictures(pictures, progress, check) if (ocr_on and pictures and ocr.available()) else []
    return "\n\n".join(parts + chunks), f"{sheets} sheet{'s' if sheets != 1 else ''}", ""


def read_image(path: Path, ocr_on: bool, progress, check: Callable[[], None]) -> tuple[str, str, str]:
    if not ocr_on:
        return "", "Picture", "Turn on OCR to read text in pictures"
    if not ocr.available():
        return "", "Picture", "Text recognition is not available on this Mac"
    lines = ocr.read_picture(path.read_bytes())
    if lines is None:
        raise RuntimeError("not a readable picture")
    progress(1.0)
    return "\n".join(lines), "Picture", ""


READERS = {"pdf": read_pdf, "docx": read_docx, "pptx": read_pptx, "xlsx": read_xlsx, "img": read_image}


