"""Looking at a file of the list: Quick Look's own panel, the one Finder opens on Space.

Everything inside it is Quick Look's (its look, the window's size and place, zooming, "Open with"). What is ours: it opens
without taking the front from the call you are in, it stays above the bar and its list (underneath, they would take the pinches
and clicks meant for it), it grows out of the row's picture and shrinks back into it as in Finder, and it stays out of
screenshots and screen shares like the rest of the bar."""

import os
from pathlib import Path

import objc
from AppKit import NSWindowWillCloseNotification
from Foundation import NSURL, NSMakeRect, NSNotificationCenter, NSObject
from Quartz import QLPreviewPanel

from .constants import NONACTIVATING_PANEL, STATUS_LEVEL

LEVEL = STATUS_LEVEL + 2  # the list is one above the bar


class _PreviewSource(NSObject, protocols=[objc.protocolNamed("QLPreviewPanelDataSource"), objc.protocolNamed("QLPreviewPanelDelegate")]):
    """Hands Quick Look the one file on show and where it comes from, and hears the panel close (its close button, Esc)."""

    def initWithOwner_(self, owner):
        self = objc.super(_PreviewSource, self).init()
        if self is None:
            return None
        self._owner = owner
        self.url = None
        self.frame = NSMakeRect(0, 0, 0, 0)  # the row's picture, on screen (empty: no zoom)
        return self

    def numberOfPreviewItemsInPreviewPanel_(self, panel):
        return 0 if self.url is None else 1

    def previewPanel_previewItemAtIndex_(self, panel, index):
        return self.url

    def previewPanel_sourceFrameOnScreenForPreviewItem_(self, panel, item):
        return self.frame

    def windowWillClose_(self, notification):
        self._owner._closed()


class Preview:
    """The preview of one file at a time. `key` says what it shows (None: closed)."""

    def __init__(self, on_closed):
        self.on_closed = on_closed  # the panel was closed (Esc, its close button, close())
        self.key = None
        self.path: Path | None = None
        self.panel = None
        self._source = _PreviewSource.alloc().initWithOwner_(self)

    def show(self, key, path: Path, capturable: bool, source=None) -> None:
        """Show `path` in Quick Look's panel. `source`: the screen rectangle it zooms out of (and back into)."""
        if self.panel is None:
            self.panel = QLPreviewPanel.sharedPreviewPanel()
            NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
                self._source, "windowWillClose:", NSWindowWillCloseNotification, self.panel)
        p = self.panel
        self.key, self.path = key, Path(path)
        self._source.url = NSURL.fileURLWithPath_(str(self.path))
        self._source.frame = source or NSMakeRect(0, 0, 0, 0)
        # Takes the keyboard (Esc) without bringing this app in front of the one you are in.
        p.setStyleMask_(p.styleMask() | NONACTIVATING_PANEL)
        p.setHidesOnDeactivate_(False)
        p.setCollectionBehavior_((1 << 0) | (1 << 8))  # all Spaces, over full-screen apps
        p.setSharingType_(1 if (capturable or os.environ.get("MT_OVERLAY_CAPTURABLE")) else 0)
        p.setDataSource_(self._source)
        p.setDelegate_(self._source)
        p.reloadData()
        p.makeKeyAndOrderFront_(None)  # (ordered front any other way, the panel stays blank)
        p.setLevel_(LEVEL)  # (after ordering front, which sets a level of Quick Look's own)

    def close(self) -> None:
        if self.key is None:
            return
        self.panel.close()
        self._closed()  # (in case closing a panel that was not on screen posts no notification)

    def _closed(self) -> None:
        if self.key is None:
            return
        self.key = self.path = None
        self._source.url = None
        self.on_closed()
