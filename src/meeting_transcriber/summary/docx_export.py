"""Export the summary as a Word document with the used screenshots embedded at full quality."""

import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote

import pypandoc

from ..core import fileio
from ..meetings.meeting import Meeting

# No yaml_metadata_block (a stray leading '---' must stay a rule), no implicit_figures (no captions).
FORMAT = "markdown+pipe_tables-implicit_figures-yaml_metadata_block"
IMAGE_TYPES = {".jpg", ".jpeg", ".png"}


def _allowed_image(meeting: Meeting, url: str) -> bool:
    """Only files directly inside <meeting>/shots. Summaries are written by an LLM that has read
    meeting content, so a planted '![x](http://...)' or '![x](shots/../../secret.jpg)' must not make
    pandoc fetch a URL or embed a file from elsewhere on disk."""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url) or url.startswith(("/", "~")):
        return False
    p = (meeting.folder / unquote(url)).resolve()
    return p.parent == meeting.shots_dir.resolve() and p.suffix.lower() in IMAGE_TYPES and p.is_file()


def _local_or_network_link(url: str) -> bool:
    """A link Word would open from a disk or a network share. On Windows, opening (or even preparing) a file:// or
    \\\\server\\share link sends your sign-in hash to that server; a summary written after reading planted meeting content
    must not carry one. Web and mail links stay."""
    u = url.strip().lower()
    return (u.startswith(("file:", "smb:", "afp:", "nfs:", "/", "\\"))  # (also //server and \\server: shares)
            or re.match(r"[a-z]:[\\/]", u) is not None)  # C:\ or C:/


def _placeholder(alt: list) -> dict:
    return {"t": "Emph", "c": [{"t": "Str", "c": "[Screenshot:"}, {"t": "Space"}, *alt, {"t": "Str", "c": "]"}]}


def _sanitize(node, meeting: Meeting):
    """Walk pandoc's document tree (covers inline, reference-style and every other image syntax)."""
    if isinstance(node, list):
        return [
            _placeholder(n["c"][1]) if isinstance(n, dict) and n.get("t") == "Image" and not _allowed_image(meeting, n["c"][2][0])
            else {"t": "Span", "c": [["", [], []], _sanitize(n["c"][1], meeting)]}  # the link's text, as plain text
            if isinstance(n, dict) and n.get("t") == "Link" and _local_or_network_link(n["c"][2][0])
            else _sanitize(n, meeting)
            for n in node
            # raw ```{=openxml} blocks / `...`{=openxml} spans go into document.xml verbatim: a planted INCLUDEPICTURE or
            # INCLUDETEXT field would make Word fetch a URL or pull in a local file. (Other raw formats are dropped by the docx
            # writer anyway, so dropping them all changes nothing else.)
            if not (isinstance(n, dict) and n.get("t") in ("RawBlock", "RawInline"))
        ]
    if isinstance(node, dict):
        return {k: _sanitize(v, meeting) for k, v in node.items()}
    return node


def export_docx(meeting: Meeting, summary_md: Path) -> Path:
    text = summary_md.read_text(encoding="utf-8")
    # Pandoc needs a blank line before a list that directly follows a paragraph.
    text = re.sub(r"(?m)^(?![ \t]*([-*+]|\d+\.)\s)(\S.*)\n(?=[ \t]*([-*+]|\d+\.)\s)", r"\2\n\n", text)
    tree = json.loads(pypandoc.convert_text(text, "json", format=FORMAT))
    tree["blocks"] = _sanitize(tree["blocks"], meeting)
    out = meeting.docx_file
    with fileio.atomic_path(out) as tmp:  # Word never opens half a document, and a failed export keeps the last good one
        pypandoc.convert_text(
            json.dumps(tree), "docx", format="json", outputfile=str(tmp), extra_args=[f"--resource-path={meeting.folder}"]
        )
        _add_table_borders(tmp)
    return out


_BORDERS = (
    "<w:tblBorders>"
    + "".join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="999999"/>' for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
    + "</w:tblBorders>"
)


def _add_table_borders(docx: Path) -> None:
    """Pandoc's default table style has no borders; add thin grey ones."""
    buf = io.BytesIO()
    with zipfile.ZipFile(docx) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = data.decode().replace("<w:tblLook", _BORDERS + "<w:tblLook").encode()
            zout.writestr(item, data)
    docx.write_bytes(buf.getvalue())  # (docx is the export's own temporary file: atomic_path replaces the real one)
