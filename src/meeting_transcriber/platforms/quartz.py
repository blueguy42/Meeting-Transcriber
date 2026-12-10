"""macOS picture, PDF and screen work, through Quartz, Vision and PDFKit: the text in pictures (Apple Vision, on this Mac,
nothing is uploaded), the pages of a PDF, and grabbing a display. Everything is imported when a method is called.

Text recognition, what the tests in docs showed (Indonesian and English, simulated scans):
  * Vision's accurate mode reads Indonesian (id-ID) well; the "fast" mode only knows six languages, so it is never used.
  * Small text is read far better when the picture is enlarged 2x first (10 px text: 28% errors -> 0.5%).
  * A whole page with small text on lots of white can be skipped entirely, so tall images are read in horizontal
    strips (about 800 px tall at 150 dpi) and lines that appear in two overlapping strips are kept once.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

LANGUAGES = ["id-ID", "en-US"]  # Indonesian first: meetings here mix Indonesian and English
STRIP = 800  # strip height in pixels (at a page scale of 150 dpi)
OVERLAP = 120
MIN_SIDE = 60  # smaller pictures are icons and logos, not documents
ENLARGE_BELOW = 1600  # pictures at most this big (longest side) are enlarged 2x before reading


def available() -> bool:
    try:
        import Vision  # noqa: F401
        import Quartz  # noqa: F401

        return True
    except Exception:
        log.debug("Text recognition is not available (Vision or Quartz missing)", exc_info=True)
        return False


def _languages(request) -> list[str]:
    """The wanted languages that this macOS version can actually read."""
    try:
        have, _err = request.supportedRecognitionLanguagesAndReturnError_(None)
        have = list(have or [])
    except Exception:
        log.debug("Could not ask which languages text recognition supports", exc_info=True)
        have = []
    picked = [l for l in LANGUAGES if l in have]
    return picked or []  # empty: let Vision detect the language itself


def image_from_bytes(data: bytes):
    """CGImage from encoded picture bytes (PNG, JPEG, TIFF, HEIC, GIF...). None if it is not a picture."""
    import Quartz
    from Foundation import NSData

    nsdata = NSData.dataWithBytes_length_(data, len(data))
    src = Quartz.CGImageSourceCreateWithData(nsdata, None)
    if src is None or Quartz.CGImageSourceGetCount(src) < 1:
        return None
    return Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)


def size_of(cg) -> tuple[int, int]:
    import Quartz

    return int(Quartz.CGImageGetWidth(cg)), int(Quartz.CGImageGetHeight(cg))


def is_worth_reading(cg) -> bool:
    w, h = size_of(cg)
    return min(w, h) >= MIN_SIDE and w * h >= 8000


def enlarged(cg, factor: int = 2):
    import Quartz

    w, h = size_of(cg)
    cs = Quartz.CGColorSpaceCreateDeviceRGB()
    ctx = Quartz.CGBitmapContextCreate(None, w * factor, h * factor, 8, 0, cs, Quartz.kCGImageAlphaPremultipliedLast)
    Quartz.CGContextSetInterpolationQuality(ctx, Quartz.kCGInterpolationHigh)
    Quartz.CGContextSetRGBFillColor(ctx, 1, 1, 1, 1)
    Quartz.CGContextFillRect(ctx, ((0, 0), (w * factor, h * factor)))  # transparent pictures: text on white
    Quartz.CGContextDrawImage(ctx, ((0, 0), (w * factor, h * factor)), cg)
    return Quartz.CGBitmapContextCreateImage(ctx)


def _lines(cg) -> list[str]:
    import Quartz
    import Vision

    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(True)
    langs = _languages(req)
    if langs:
        req.setRecognitionLanguages_(langs)
    else:
        try:
            req.setAutomaticallyDetectsLanguage_(True)
        except Exception:
            log.debug("Automatic language detection for text recognition is not available", exc_info=True)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f"text recognition failed: {err}")
    found = sorted(req.results() or [], key=lambda o: -o.boundingBox().origin.y)  # top to bottom
    out = []
    for obs in found:
        cands = obs.topCandidates_(1)
        if cands:
            out.append(str(cands[0].string()))
    return out


def _strips(cg, strip: int):
    import Quartz

    w, h = size_of(cg)
    if h <= strip * 1.25:
        yield cg
        return
    y = 0
    while y < h:
        sh = min(strip, h - y)
        yield Quartz.CGImageCreateWithImageInRect(cg, ((0, y), (w, sh)))
        if y + sh >= h:
            break
        y += strip - OVERLAP


def _key(line: str) -> str:
    return re.sub(r"\W+", "", line.lower())


def read_image(cg, strip: int = STRIP) -> list[str]:
    """Lines of text in a picture, top to bottom. Small pictures are enlarged first; tall ones are read in strips."""
    w, h = size_of(cg)
    if max(w, h) <= ENLARGE_BELOW:
        cg, strip = enlarged(cg), strip * 2
    seen, lines = set(), []
    for part in _strips(cg, strip):
        for line in _lines(part):
            k = _key(line)
            if k and k not in seen:  # the same line seen in two overlapping strips
                seen.add(k)
                lines.append(line)
    return lines


def _render_page(page, dpi: int = 150):
    """A PDF page as a picture (150 dpi: enough to read 6 pt text, see ocr.py)."""
    import Quartz

    box = page.boundsForBox_(Quartz.kPDFDisplayBoxMediaBox)
    w, h = max(1, int(box.size.width * dpi / 72)), max(1, int(box.size.height * dpi / 72))
    cs = Quartz.CGColorSpaceCreateDeviceRGB()
    ctx = Quartz.CGBitmapContextCreate(None, w, h, 8, 0, cs, Quartz.kCGImageAlphaPremultipliedLast)
    Quartz.CGContextSetRGBFillColor(ctx, 1, 1, 1, 1)
    Quartz.CGContextFillRect(ctx, ((0, 0), (w, h)))
    Quartz.CGContextScaleCTM(ctx, dpi / 72, dpi / 72)
    page.drawWithBox_toContext_(Quartz.kPDFDisplayBoxMediaBox, ctx)
    return Quartz.CGBitmapContextCreateImage(ctx)


def mouse_position() -> tuple[float, float]:
    """Cursor position in points with a top-left origin: the same grid as Quartz display bounds."""
    try:
        from AppKit import NSEvent, NSScreen

        p = NSEvent.mouseLocation()
        return p.x, NSScreen.screens()[0].frame().size.height - p.y
    except Exception:
        log.debug("Could not read the mouse position", exc_info=True)
        return 0, 0


def grab_display(x: float, y: float):
    """The display under (x, y) at its real pixel resolution (a Retina screen is 2x its point size)."""
    import Quartz
    from PIL import Image

    _, ids, _ = Quartz.CGGetActiveDisplayList(16, None, None)
    did = next((d for d in ids if Quartz.CGRectContainsPoint(Quartz.CGDisplayBounds(d), (x, y))), Quartz.CGMainDisplayID())
    cg = Quartz.CGDisplayCreateImage(did)
    if cg is None:
        raise RuntimeError("could not capture the screen")
    return cg_to_pil(cg)


def cg_to_pil(cg):
    """A Quartz picture (CGImage) as a Pillow image."""
    import Quartz
    from PIL import Image

    w, h, stride = Quartz.CGImageGetWidth(cg), Quartz.CGImageGetHeight(cg), Quartz.CGImageGetBytesPerRow(cg)
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(cg))
    return Image.frombytes("RGB", (w, h), bytes(data), "raw", "BGRX", stride, 1)



class VisionTextRecognition:
    """Text in pictures with Apple Vision."""

    def available(self) -> bool:
        return available()

    def read_picture(self, data: bytes, skip_small: bool = False) -> list[str] | None:
        cg = image_from_bytes(data)
        if cg is None:
            return None
        if skip_small and not is_worth_reading(cg):
            return []
        return read_image(cg)


class PdfKitDocument:
    def __init__(self, doc):
        self._doc = doc
        self.page_count = int(doc.pageCount())

    def text(self, i: int) -> str:
        return str(self._doc.pageAtIndex_(i).string() or "").strip()

    def read_page(self, i: int) -> list[str]:
        return read_image(_render_page(self._doc.pageAtIndex_(i)))


class PdfKitDocuments:
    """PDF pages with PDFKit: each page's own text, and the page read as a picture."""

    def open(self, path: Path) -> PdfKitDocument:
        from Foundation import NSURL
        from Quartz import PDFDocument

        doc = PDFDocument.alloc().initWithURL_(NSURL.fileURLWithPath_(str(path)))
        if doc is None:
            raise RuntimeError("not a readable PDF")
        if doc.isLocked():
            raise RuntimeError("Password-protected")
        return PdfKitDocument(doc)


class QuartzScreen:
    """The pointer and the displays, through Quartz."""

    def pointer(self) -> tuple[float, float]:
        return mouse_position()

    def grab_display(self, x: float, y: float):
        return grab_display(x, y)

    def to_image(self, native):
        return cg_to_pil(native)
