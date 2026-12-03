"""Looking at a file of the list: a window with Quick Look's own view in it, beside the list, in the shape of the file's first page.

It is our own window (not the shared Quick Look panel) so that it can open without making the app active (the call you are in
keeps the front), and stay out of screenshots and screen shares like the rest of the bar."""

import logging
import os
from pathlib import Path

import objc
from AppKit import NSButton, NSPanel, NSTitlebarAccessoryViewController, NSView, NSWorkspace
from Foundation import NSURL, NSFileManager, NSMakeRect, NSObject
from Quartz import QLPreviewView

from .constants import GAP, NONACTIVATING_PANEL, POPUP_PAD, STATUS_LEVEL
from .shape import aspect

log = logging.getLogger(__name__)

LARGEST = (760.0, 720.0)  # the view, when the screen has room: a file's shape is fitted inside this
SMALLEST = (320.0, 120.0)  # narrower than this the title bar has no room, so a very tall or very flat file gets bars beside it
STYLE = 1 | 2 | 8 | NONACTIVATING_PANEL  # a title, a close button, resizable
ESC = 53
KEY_DOWN = 10
COMMAND = 1 << 20


class _PreviewPanel(NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def canBecomeMainWindow(self):
        return False

    def sendEvent_(self, event):
        # (caught here: the view that draws the file would swallow the key)
        if event.type() == KEY_DOWN and (event.keyCode() == ESC or (event.modifierFlags() & COMMAND and event.charactersIgnoringModifiers() == "w")):
            self.performClose_(None)
            return
        objc.super(_PreviewPanel, self).sendEvent_(event)


class _PreviewDelegate(NSObject):
    def initWithOwner_(self, owner):
        self = objc.super(_PreviewDelegate, self).init()
        if self is None:
            return None
        self._owner = owner
        return self

    def windowWillClose_(self, notification):
        self._owner._closed()

    def openFile_(self, sender):
        self._owner.open_in_app()


def opener_name(path: Path) -> str | None:
    """The name of the app that opens this kind of file ("Preview"), or None."""
    app = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.fileURLWithPath_(str(path)))
    if app is None:
        return None
    name = str(NSFileManager.defaultManager().displayNameAtPath_(app.path()))
    return name.removesuffix(".app")


def view_size(ratio: float, max_w: float, max_h: float) -> tuple:
    """-> (width, height) of the view for a file of this shape (width / height), within the room there is."""
    max_w, max_h = max(min(LARGEST[0], max_w), SMALLEST[0]), max(min(LARGEST[1], max_h), SMALLEST[1])
    w, h = max_w, max_w / ratio
    if h > max_h:
        w, h = max_h * ratio, max_h
    return float(round(max(w, SMALLEST[0]))), float(round(max(h, SMALLEST[1])))


class Preview:
    """At most one preview window. `key` says what it shows (None: closed)."""

    def __init__(self, on_closed):
        self.on_closed = on_closed  # the window was closed (Esc, its close button, close())
        self.key = None
        self.path: Path | None = None
        self.panel = self.view = self.button = None
        self._corner = (0.0, 0.0)  # where the window wants its bottom corner on the bar's side
        self._set = None  # the frame it was last given (another one: you moved or resized it)
        self._delegate = _PreviewDelegate.alloc().initWithOwner_(self)

    def show(self, key, path: Path, list_frame, side: str, screen, capturable: bool) -> None:
        """Show `path` beside the list (`list_frame`: the list's panel; `side`: the screen edge the bar is on), in a window
        shaped like it. An open preview keeps its bottom corner on the bar's side, so it stays where you put it."""
        new = self.panel is None
        if new:
            self._build()
        self._place(aspect(path), None if new else self.panel.frame(), list_frame, side, screen)
        self.panel.setSharingType_(1 if (capturable or os.environ.get("MT_OVERLAY_CAPTURABLE")) else 0)
        self.key, self.path = key, Path(path)
        self.panel.setTitle_(self.path.name)
        name = opener_name(self.path)
        self.button.setTitle_(f"Open with {name}" if name else "Open")
        self.button.sizeToFit()
        width = self.button.frame().size.width
        self.button.setFrame_(NSMakeRect(0, 3, width, 22))
        self.button.superview().setFrameSize_((width + 8, 28))
        self.view.setPreviewItem_(NSURL.fileURLWithPath_(str(self.path)))
        self.panel.orderFrontRegardless()
        self.panel.makeKeyWindow()  # so that Esc reaches it

    def _place(self, ratio: float, was, list_frame, side: str, screen) -> None:
        """Size the window for a file of this shape. `was`: its frame, when it is already open. A tall file may have to sit
        lower to fit on the screen; the next one goes back to the corner."""
        p = self.panel
        left, right = list_frame.origin.x + POPUP_PAD, list_frame.origin.x + list_frame.size.width - POPUP_PAD  # the card's edges
        room = (left - GAP - screen.origin.x) if side == "right" else (screen.origin.x + screen.size.width - right - GAP)
        bar_h = p.frameRectForContentRect_(NSMakeRect(0, 0, 400, 400)).size.height - 400  # the title bar
        w, h = view_size(ratio, room - GAP, screen.size.height - 2 * GAP - bar_h)
        outer = h + bar_h
        if was is None:
            self._corner = (left - GAP if side == "right" else right + GAP, list_frame.origin.y + POPUP_PAD)
        elif was != self._set:
            self._corner = (was.origin.x + was.size.width if side == "right" else was.origin.x, was.origin.y)
        x, y = self._corner
        if side == "right":
            x -= w
        x = min(max(x, screen.origin.x), screen.origin.x + screen.size.width - w)
        y = min(max(y, screen.origin.y), screen.origin.y + screen.size.height - outer)
        shrink = max(SMALLEST[0] / w, SMALLEST[1] / h)
        p.setContentAspectRatio_((w, h))  # resizing it by hand keeps the shape
        p.setContentMinSize_((w * shrink, h * shrink))
        p.setFrame_display_(NSMakeRect(x, y, w, outer), True)
        self._set = p.frame()

    def _build(self) -> None:
        p = self.panel = _PreviewPanel.alloc().initWithContentRect_styleMask_backing_defer_(NSMakeRect(0, 0, 400, 400), STYLE, 2, False)
        p.setReleasedWhenClosed_(False)
        p.setFloatingPanel_(True)
        p.setHidesOnDeactivate_(False)
        p.setLevel_(STATUS_LEVEL)
        p.setCollectionBehavior_((1 << 0) | (1 << 8))  # all Spaces, over full-screen apps
        self.view = QLPreviewView.alloc().initWithFrame_style_(p.contentView().bounds(), 0)
        self.view.setAutoresizingMask_(2 | 16)
        self.view.setShouldCloseWithWindow_(False)  # closed once, in _closed (Quick Look aborts the app on a second close)
        p.contentView().addSubview_(self.view)
        self.button = NSButton.buttonWithTitle_target_action_("Open", self._delegate, "openFile:")
        self.button.setControlSize_(1)  # small
        holder = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 160, 28))
        holder.addSubview_(self.button)
        accessory = NSTitlebarAccessoryViewController.alloc().init()
        accessory.setView_(holder)
        accessory.setLayoutAttribute_(2)  # at the right end of the title bar
        p.addTitlebarAccessoryViewController_(accessory)
        p.setDelegate_(self._delegate)

    def open_in_app(self) -> None:
        if self.path is None:
            return
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(self.path)))
        self.close()  # (it would float over the app that was just opened)

    def close(self) -> None:
        if self.panel is not None:
            self.panel.close()  # -> windowWillClose_ -> _closed

    def _closed(self) -> None:
        panel, view = self.panel, self.view
        if panel is None:
            return
        self.panel = self.view = self.button = None
        self.key = self.path = None
        panel.setDelegate_(None)
        view.close()
        view.removeFromSuperview()
        self.on_closed()
