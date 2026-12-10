"""The documents of a meeting as a list: documents/documents.json (the manifest), adding and deleting files, and which
documents a reader has now (so a delete can stop it). Reading them is in document_readers.py; the background worker in
documents.py, which is also where the rest of the app reaches all three through."""

import hashlib
import json
import logging
import re
import threading
import uuid
from pathlib import Path

from ..core import fileio
from .meeting import Meeting

log = logging.getLogger(__name__)

MAX_DOCUMENTS = 30
MAX_BYTES = 100 * 1024 * 1024
MAX_PAGES = 300  # pages (PDF) or pictures (everything else) that are read for text in images
PDF = {".pdf"}
WORD = {".docx"}
SLIDES = {".pptx"}
SHEET = {".xlsx"}
TEXT = {".txt", ".md", ".markdown"}
IMAGE = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".heic", ".bmp", ".gif"}
SUPPORTED = PDF | WORD | SLIDES | SHEET | TEXT | IMAGE
KIND = {**{e: "pdf" for e in PDF}, **{e: "docx" for e in WORD}, **{e: "pptx" for e in SLIDES}, **{e: "xlsx" for e in SHEET},
        **{e: "txt" for e in TEXT}, **{e: "img" for e in IMAGE}}
KIND_LABEL = {"pdf": "PDF", "docx": "Word", "pptx": "PowerPoint", "xlsx": "Excel", "txt": "Text", "img": "Image"}
PREVIEW_CHARS = 300

_lock = threading.RLock()  # the manifest is touched by the app and by the reading thread


_cancelled: set[str] = set()  # deleted while a reader has them: it stops at its next check and removes the id
_active: set[str] = set()  # ids submitted to a reader or being read now (always under _lock)



class Cancelled(Exception):
    pass


# ---- the manifest (documents/documents.json)
def load(meeting: Meeting) -> list[dict]:
    """The documents of a meeting. Entries whose file was removed by hand are dropped."""
    with _lock:
        try:
            items = json.loads(meeting.documents_manifest.read_text(encoding="utf-8")).get("documents", [])
        except (OSError, ValueError):
            return []
        return [d for d in items if isinstance(d, dict)
                and (d.get("status") == "queued" or (meeting.documents_dir / d.get("stored", "")).exists())]  # (queued: not copied yet)


def _save(meeting: Meeting, items: list[dict]) -> None:
    with _lock:
        d = meeting.documents_dir
        d.mkdir(parents=True, exist_ok=True)
        fileio.write_json(meeting.documents_manifest, {"documents": items}, indent=2, ensure_ascii=False)


def update(meeting: Meeting, doc_id: str, **fields) -> bool:
    """Change fields of one entry. False if it no longer exists (it was deleted)."""
    with _lock:
        items = load(meeting)
        for d in items:
            if d["id"] == doc_id:
                d.update(fields)
                _save(meeting, items)
                return True
        return False


def get(meeting: Meeting, doc_id: str) -> dict | None:
    return next((d for d in load(meeting) if d["id"] == doc_id), None)


def count(meeting: Meeting | None) -> int:
    return len(load(meeting)) if meeting else 0


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def add(meeting: Meeting, sources: list[Path], added_at: int, ocr_on: bool) -> tuple[list[dict], list[str]]:
    """Register files for a meeting (quick: nothing is copied yet). -> (new entries, messages about skipped files).
    The copying and reading happen in the DocumentWorker."""
    new, skipped = [], []
    with _lock:
        items = load(meeting)
        known = {d.get("sha") for d in items if d.get("sha")}
        for src in sources:
            src = Path(src)
            if src.suffix.lower() not in SUPPORTED:
                skipped.append(f"{src.name}: this kind of file is not supported")
                continue
            if not src.is_file():
                skipped.append(f"{src.name}: not found")
                continue
            if src.stat().st_size > MAX_BYTES:
                skipped.append(f"{src.name}: bigger than {MAX_BYTES // (1024 * 1024)} MB")
                continue
            if len(items) + len(new) >= MAX_DOCUMENTS:
                skipped.append(f"{src.name}: a meeting can have {MAX_DOCUMENTS} documents")
                continue
            digest = _sha(src)
            if digest in known:
                skipped.append(f"{src.name}: already added")
                continue
            known.add(digest)
            taken = {d["stored"] for d in items + new}
            stored = src.name
            n = 2
            while stored in taken or (meeting.documents_dir / stored).exists():
                stored = f"{src.stem} ({n}){src.suffix}"
                n += 1
            kind = KIND[src.suffix.lower()]
            new.append({"id": uuid.uuid4().hex[:12], "name": src.name, "stored": stored, "kind": kind,
                        "source": str(src), "sha": digest, "added_at": int(added_at), "size": src.stat().st_size,
                        "ocr": bool(ocr_on), "status": "queued", "progress": 0.0, "detail": "", "note": "", "chars": 0})
        if new:
            _save(meeting, items + new)
    return new, skipped


def delete(meeting: Meeting, doc_id: str) -> bool:
    """Remove the copy, the text read from it and its entry (its timestamp goes with it). The original is never touched."""
    with _lock:
        items = load(meeting)
        gone = next((d for d in items if d["id"] == doc_id), None)
        if gone is None:
            return False
        _save(meeting, [d for d in items if d["id"] != doc_id])
        if gone.get("status") in ("queued", "reading") and doc_id in _active:  # only a file a reader will still see
            _cancelled.add(doc_id)
    _remove_files(meeting, gone)
    return True


def _remove_files(meeting: Meeting, d: dict) -> None:
    (meeting.documents_dir / d["stored"]).unlink(missing_ok=True)
    (meeting.extracted_dir / f"{d['stored']}.txt").unlink(missing_ok=True)


def extracted_file(meeting: Meeting, d: dict) -> Path:
    return meeting.extracted_dir / f"{d['stored']}.txt"


def preview(text: str) -> str:
    t = re.sub(r"---[^-\n]*---", " ", text)  # the page markers
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:PREVIEW_CHARS].rstrip() + "…") if len(t) > PREVIEW_CHARS else t


# ---- reading the text out of each kind of file


def label(d: dict) -> str:
    return KIND_LABEL.get(d.get("kind", ""), "File")
