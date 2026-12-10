"""Meeting documents: files you add while recording, to give the summary more context.

Layout inside a meeting folder:
    documents/<name>              the copy of the file you chose (a second file with the same name becomes "name (2).ext")
    documents/extracted/<name>.txt  the text read from it (with "--- page 3 ---" style markers)
    documents/documents.json      what was added and when (seconds into the recording), and how reading is going

Claude is not given the text. It gets a list with a short preview of each document and opens the extracted text files
that matter, by path (see summarize.py). Reading happens in the background, one file at a time (DocumentWorker); the
meeting's own summary waits for it.
"""

import logging
import queue
import shutil
import threading

from .. import platforms
from ..core import fileio
from .document_readers import READERS, read_text_file
from .document_store import (  # noqa: F401  (the rest of the app reaches the manifest through this module)
    IMAGE, KIND, KIND_LABEL, MAX_BYTES, MAX_DOCUMENTS, MAX_PAGES, PDF, PREVIEW_CHARS, SHEET, SLIDES, SUPPORTED, TEXT, WORD,
    Cancelled, _active, _cancelled, _lock, _remove_files, add, count, delete, extracted_file, get, label, load, preview, update)
from .meeting import Meeting

log = logging.getLogger(__name__)


def _check(doc_id: str) -> None:
    if doc_id in _cancelled:
        raise Cancelled()


def process(meeting: Meeting, doc: dict, on_change=lambda: None) -> None:
    """Copy one registered file into the meeting folder and read its text. Runs in the DocumentWorker."""
    doc_id = doc["id"]
    folder = meeting.documents_dir
    with _lock:
        _active.add(doc_id)

    def set_(**f):
        if not update(meeting, doc_id, **f):
            raise Cancelled()
        on_change()

    try:
        _check(doc_id)
        folder.mkdir(parents=True, exist_ok=True)
        dst = folder / doc["stored"]
        if not dst.exists():
            tmp = dst.with_name(dst.name + ".part")
            shutil.copyfile(doc["source"], tmp)
            _check(doc_id)
            tmp.replace(dst)
        set_(status="reading", progress=0.0)
        last = [0.0]

        def progress(f):
            if f - last[0] >= 0.02 or f >= 1:
                last[0] = f
                set_(progress=round(f, 3))

        if doc["kind"] == "txt":
            text, detail, note = read_text_file(dst), "Text", ""
        else:
            text, detail, note = READERS[doc["kind"]](dst, doc["ocr"], progress, lambda: _check(doc_id))
        _check(doc_id)
        text = text.strip()
        meeting.extracted_dir.mkdir(parents=True, exist_ok=True)
        if text:
            fileio.write_text(extracted_file(meeting, doc), text + "\n")
        set_(status="ready" if text else "nolext", progress=1.0, detail=detail, note=note, chars=len(text),
             preview=preview(text) if text else "")
    except Cancelled:
        pass  # deleted while it was being read: delete() already removed what it knew about
    except Exception as e:
        log.exception("Reading document %s failed", doc.get("name"))
        try:
            update(meeting, doc_id, status="failed", note=str(e)[:80] or "Couldn't read this file")
            on_change()
        except Exception:
            log.warning("Could not mark document %s as failed", doc.get("name"), exc_info=True)
    finally:
        (folder / (doc["stored"] + ".part")).unlink(missing_ok=True)  # a copy that was stopped or failed half-way
        with _lock:
            stopped = doc_id in _cancelled
            _cancelled.discard(doc_id)
            _active.discard(doc_id)
        if stopped:  # clean up whatever the reader wrote after the delete
            _remove_files(meeting, doc)


def cancel_all(meeting: Meeting) -> None:
    """The meeting is being thrown away: documents still being read stop at their next check."""
    with _lock:
        for d in load(meeting):
            if d.get("status") in ("queued", "reading") and d["id"] in _active:
                _cancelled.add(d["id"])


class DocumentWorker:
    """Reads documents one at a time, at low priority, so recording and transcription stay smooth."""

    def __init__(self, on_change=lambda: None):
        self.on_change = on_change
        self._q: queue.Queue = queue.Queue()
        self._idle = threading.Condition()
        self._busy = 0
        self._stopping = threading.Event()
        # (daemon only as a fallback: shutdown() stops it in order; a file that takes long to read must not keep the app open)
        self._thread = threading.Thread(target=self._run, name="documents", daemon=True)
        self._thread.start()

    def shutdown(self, timeout: float = 5.0) -> bool:
        """The app is quitting: the document being read is finished (within `timeout`), no other one is started; those
        still waiting keep their "queued" state. True if the reader ended within `timeout`."""
        self._stopping.set()
        self._q.put(None)  # (wakes the reader if it is waiting for work)
        self._thread.join(timeout)
        if self._thread.is_alive():
            log.warning("The document reader did not stop within %.0f s; quitting anyway", timeout)
            return False
        return True

    def submit(self, meeting: Meeting, docs: list[dict]) -> None:
        with self._idle:
            self._busy += len(docs)
        with _lock:
            _active.update(d["id"] for d in docs)
        for d in docs:
            self._q.put((meeting, d))
        self.on_change()

    def pending(self, meeting: Meeting | None = None) -> int:
        """How many documents of this meeting are still waiting or being read."""
        if meeting is None:
            return self._busy
        return sum(1 for d in load(meeting) if d.get("status") in ("queued", "reading"))

    def wait(self, meeting: Meeting, on_progress=lambda done, total: None, timeout: float = 3600) -> None:
        """Block until this meeting's documents are read (or `timeout`), reporting 'n of m'."""
        import time

        deadline = time.time() + timeout
        total = max(count(meeting), 1)
        while time.time() < deadline:
            left = self.pending(meeting)
            if left == 0:
                return
            on_progress(total - left, total)
            time.sleep(0.5)

    def _run(self) -> None:
        try:
            platforms.current().processes.lower_priority()  # reading documents must not slow the call being recorded
        except Exception:
            log.debug("Could not lower the document reader's priority", exc_info=True)
        while True:
            item = self._q.get()
            if self._stopping.is_set() or item is None:
                return
            meeting, doc = item
            try:
                process(meeting, doc, self.on_change)
            finally:
                with self._idle:
                    self._busy -= 1
                self.on_change()
