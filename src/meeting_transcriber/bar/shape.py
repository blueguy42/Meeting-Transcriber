"""The shape of a file's first page, so its preview window can be made to match it."""

import logging
import posixpath
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from ..meetings import documents

log = logging.getLogger(__name__)

A4 = 210 / 297  # width / height, upright
TEXT = 4 / 3  # text files have no page: a somewhat landscape window
PAPER = {1: 8.5 / 11, 3: 11 / 17, 5: 8.5 / 14, 8: 297 / 420, 9: A4, 11: 148 / 210}  # Excel's paper numbers: Letter, Tabloid, Legal, A3, A4, A5
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def aspect(path: Path) -> float:
    """Width / height of a picture, or of the first page / slide / sheet of a document. A file that does not say (or can not
    be read) counts as an upright A4 page."""
    path = Path(path)
    try:
        kind = documents.KIND.get(path.suffix.lower())
        ratio = {"img": _image, "pdf": _pdf, "docx": _word, "pptx": _slides, "xlsx": _sheet, "txt": lambda _: TEXT}[kind](path)
        if ratio and ratio > 0:
            return ratio
    except Exception:
        log.warning("Could not tell the shape of a file (%s)", path.suffix, exc_info=True)
    return A4


def _image(path: Path) -> float:
    from Foundation import NSURL
    from Quartz import CGImageSourceCopyPropertiesAtIndex, CGImageSourceCreateWithURL

    props = CGImageSourceCopyPropertiesAtIndex(CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(str(path)), None), 0, None)
    w, h = float(props["PixelWidth"]), float(props["PixelHeight"])
    if int(props.get("Orientation", 1)) >= 5:  # a photo taken with the camera on its side is shown turned
        w, h = h, w
    return w / h


def _pdf(path: Path) -> float:
    from Foundation import NSURL
    from Quartz import PDFDocument, kPDFDisplayBoxCropBox

    page = PDFDocument.alloc().initWithURL_(NSURL.fileURLWithPath_(str(path))).pageAtIndex_(0)
    size = page.boundsForBox_(kPDFDisplayBoxCropBox).size
    w, h = size.width, size.height
    if page.rotation() % 180:
        w, h = h, w
    return w / h


def _xml(z: zipfile.ZipFile, name: str):
    return ElementTree.fromstring(z.read(name))


def _word(path: Path) -> float:
    with zipfile.ZipFile(path) as z:
        size = next(_xml(z, "word/document.xml").iter(f"{W}pgSz"), None)  # the first one belongs to the first section
    return A4 if size is None else float(size.get(f"{W}w")) / float(size.get(f"{W}h"))


def _slides(path: Path) -> float:
    with zipfile.ZipFile(path) as z:
        size = _xml(z, "ppt/presentation.xml").find(f"{P}sldSz")
    return float(size.get("cx")) / float(size.get("cy"))


def _sheet(path: Path) -> float:
    """The page the first sheet is set up to print on."""
    with zipfile.ZipFile(path) as z:
        first = _xml(z, "xl/workbook.xml").find(f"{S}sheets/{S}sheet").get(f"{R}id")
        target = next(r.get("Target") for r in _xml(z, "xl/_rels/workbook.xml.rels") if r.get("Id") == first)
        name = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
        setup = _xml(z, name).find(f"{S}pageSetup")
    if setup is None:
        return A4
    upright = PAPER.get(int(setup.get("paperSize", 9)), A4)
    return 1 / upright if setup.get("orientation") == "landscape" else upright
