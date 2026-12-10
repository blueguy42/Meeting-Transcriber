"""Reading text out of pictures, on this computer (nothing is uploaded). The recognizing itself is the platform's
(`platforms.current().text_recognition`: Apple Vision on macOS, see platforms/quartz.py); here is what does not depend on
it: merging what a picture says with the text a page already has."""

import re

from .. import platforms


def available() -> bool:
    return platforms.current().text_recognition.available()


def read_picture(data: bytes, skip_small: bool = False) -> list[str] | None:
    """The lines of text in an encoded picture, top to bottom. None if it is not a picture; with skip_small, [] for an icon
    or a logo."""
    return platforms.current().text_recognition.read_picture(data, skip_small)


def _key(line: str) -> str:
    return re.sub(r"\W+", "", line.lower())


def new_lines(ocr_lines: list[str], known_text: str) -> list[str]:
    """The OCR lines that are not already in `known_text` (a PDF page's own text layer), so a page that has both real
    text and pictures with text gives each piece of text once."""
    known = _key(known_text)
    return [l for l in ocr_lines if _key(l) and _key(l) not in known]
