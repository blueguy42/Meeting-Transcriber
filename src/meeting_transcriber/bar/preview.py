"""Looking at a file of the list: a window beside the list, in the shape of the file's first page.

A document (PDF, Word, PowerPoint, Excel) is shown by Quick Look's own view, in a window that keeps that shape. A picture or a
text file is shown by a scroll view of our own instead: its window can be given any shape, and the picture or the text can be zoomed
(pinch, double tap, Cmd + / Cmd - / Cmd 0, or the buttons in the title bar).

It is our own window (not the shared Quick Look panel) so that it can open without making the app active (the call you are in
keeps the front), and stay out of screenshots and screen shares like the rest of the bar."""

import logging
import os
from pathlib import Path

import objc
from AppKit import (NSButton, NSClipView, NSColor, NSFont, NSImage, NSImageView, NSPanel, NSScrollView, NSTextView, NSTitlebarAccessoryViewController,
                    NSView, NSWorkspace)
from Foundation import NSURL, NSFileManager, NSMakeRect, NSObject
from Quartz import QLPreviewView

from .constants import GAP, NONACTIVATING_PANEL, POPUP_PAD, STATUS_LEVEL
from ..meetings import documents
from .shape import aspect

log = logging.getLogger(__name__)

LARGEST = (760.0, 720.0)  # the view, when the screen has room: a file's shape is fitted inside this
SMALLEST = (320.0, 120.0)  # narrower than this the title bar has no room, so a very tall or very flat file gets bars beside it
STYLE = 1 | 2 | 8 | NONACTIVATING_PANEL  # a title, a close button, resizable
ESC = 53
KEY_DOWN = 10
COMMAND = 1 << 20
ZOOM_STEP = 1.25
ZOOM_RANGE = (0.05, 16.0)
TEXT_LIMIT = 2_000_000  # bytes of a text file shown (a bigger one is cut: the view would hang)
BUTTON_W = 26.0


class _CenterClip(NSClipView):
    """A clip view that keeps a picture that is smaller than the window in the middle (the default puts it in a corner)."""

    def constrainBoundsRect_(self, rect):
        r = objc.super(_CenterClip, self).constrainBoundsRect_(rect)
        doc = self.documentView()
        if doc is not None:
            f = doc.frame()
            if r.size.width > f.size.width:
                r.origin.x = f.origin.x + (f.size.width - r.size.width) / 2
            if r.size.height > f.size.height:
                r.origin.y = f.origin.y + (f.size.height - r.size.height) / 2
        return r


class _PreviewPanel(NSPanel):
    owner = None

    def canBecomeKeyWindow(self):
        return True

    def canBecomeMainWindow(self):
        return False

    def sendEvent_(self, event):
        # (caught here: the view that draws the file would swallow the key)
        if event.type() == KEY_DOWN and (event.keyCode() == ESC or (event.modifierFlags() & COMMAND and event.charactersIgnoringModifiers() == "w")):
            self.performClose_(None)
            return
        if event.type() == KEY_DOWN and event.modifierFlags() & COMMAND and self.owner is not None and self.owner.zoomable:
            key = event.charactersIgnoringModifiers()
            if key in ("=", "+"):
                self.owner.zoom(ZOOM_STEP)
                return
            if key in ("-", "_"):
                self.owner.zoom(1 / ZOOM_STEP)
                return
            if key == "0":
                self.owner.zoom(None)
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

    def zoomIn_(self, sender):
        self._owner.zoom(ZOOM_STEP)

    def zoomOut_(self, sender):
        self._owner.zoom(1 / ZOOM_STEP)

    def windowDidResize_(self, notification):
        self._owner._resized()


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
        self.ql = self.scroll = self.text = self.picture = self.zoom_buttons = None
        self.fit = True  # a picture follows the window until you zoom it yourself
        self._corner = (0.0, 0.0)  # where the window wants its bottom corner on the bar's side
        self._set = None  # the frame it was last given (another one: you moved or resized it)
        self._delegate = _PreviewDelegate.alloc().initWithOwner_(self)

    @property
    def zoomable(self) -> bool:
        """True when the file on show is one we zoom ourselves (a picture, a text file)."""
        return self.panel is not None and self.view is self.scroll

    def show(self, key, path: Path, list_frame, side: str, screen, capturable: bool) -> None:
        """Show `path` beside the list (`list_frame`: the list's panel; `side`: the screen edge the bar is on), in a window
        shaped like it. An open preview keeps its bottom corner on the bar's side, so it stays where you put it."""
        new = self.panel is None
        if new:
            self._build()
        kind = documents.KIND.get(Path(path).suffix.lower())
        mine = kind in ("img", "txt")  # these have no page to keep the shape of: any window shape, and zoom
        self._place(aspect(path), None if new else self.panel.frame(), list_frame, side, screen, free=mine)
        self.panel.setSharingType_(1 if (capturable or os.environ.get("MT_OVERLAY_CAPTURABLE")) else 0)
        self.key, self.path = key, Path(path)
        self.panel.setTitle_(self.path.name)
        name = opener_name(self.path)
        self.button.setTitle_(f"Open with {name}" if name else "Open")
        self.button.sizeToFit()
        width = self.button.frame().size.width
        zoom = 2 * BUTTON_W if mine else 0.0
        self.button.setFrame_(NSMakeRect(zoom, 3, width, 22))
        for b in self.zoom_buttons:
            b.setHidden_(not mine)
        self.button.superview().setFrameSize_((zoom + width + 8, 28))
        self.fit = True
        self.view = self.scroll if mine else self.ql
        self.ql.setHidden_(mine)
        self.scroll.setHidden_(not mine)
        if mine:
            self._load(kind)
        else:
            self.ql.setPreviewItem_(NSURL.fileURLWithPath_(str(self.path)))
        self.panel.orderFrontRegardless()
        self.panel.makeKeyWindow()  # so that Esc reaches it

    def _load(self, kind: str) -> None:
        """Put the picture or the text into the scroll view of our own."""
        if kind == "img":
            image = NSImage.alloc().initWithContentsOfFile_(str(self.path))
            if image is None:
                self.scroll.setDocumentView_(NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 1, 1)))
                return
            size = image.size()
            self.picture = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, size.width, size.height))
            self.picture.setImage_(image)
            self.scroll.setDocumentView_(self.picture)
            self._fit_picture()
        else:
            data = self.path.read_bytes()[:TEXT_LIMIT]
            self.text.setString_(data.decode("utf-8", errors="replace"))
            self.scroll.setDocumentView_(self.text)
            self.scroll.setMagnification_(1.0)
            self._fit_text()
            self.text.scrollRangeToVisible_((0, 0))

    def _fit_text(self) -> None:
        """Make the text as wide as what can be seen (at this zoom), so the lines wrap at the window's edge."""
        if self.scroll.documentView() is self.text:
            width = self.scroll.contentView().bounds().size.width
            if width > 0:
                self.text.setFrameSize_((width, self.text.frame().size.height))

    def _fit_picture(self) -> None:
        doc, clip = self.scroll.documentView(), self.scroll.contentView()
        if self.picture is None or doc is not self.picture:
            return
        w, h = self.picture.frame().size.width, self.picture.frame().size.height
        room = clip.frame().size
        if w > 0 and h > 0 and room.width > 0:
            self.scroll.setMagnification_(min(max(min(room.width / w, room.height / h), ZOOM_RANGE[0]), ZOOM_RANGE[1]))

    def zoom(self, factor) -> None:
        """Zoom the picture or the text by `factor`; None goes back to where it began (a picture fits the window, text is its own size)."""
        if not self.zoomable:
            return
        if factor is None:
            self.fit = True
            if self.scroll.documentView() is self.picture:
                self._fit_picture()
            else:
                self.scroll.setMagnification_(1.0)
                self._fit_text()
            return
        self.fit = False
        self.scroll.setMagnification_(min(max(self.scroll.magnification() * factor, ZOOM_RANGE[0]), ZOOM_RANGE[1]))
        self._fit_text()

    def _resized(self) -> None:
        if self.zoomable:
            if self.fit:
                self._fit_picture()
            self._fit_text()

    def _place(self, ratio: float, was, list_frame, side: str, screen, free: bool = False) -> None:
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
        if free:
            p.setContentResizeIncrements_((1.0, 1.0))  # (replaces a shape kept before) a picture or a text file may be given any shape by hand
            p.setContentMinSize_(SMALLEST)
        else:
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
        self.ql = self.view = QLPreviewView.alloc().initWithFrame_style_(p.contentView().bounds(), 0)
        self.ql.setAutoresizingMask_(2 | 16)
        self.ql.setShouldCloseWithWindow_(False)  # closed once, in _closed (Quick Look aborts the app on a second close)
        p.contentView().addSubview_(self.ql)
        self.scroll = NSScrollView.alloc().initWithFrame_(p.contentView().bounds())
        self.scroll.setAutoresizingMask_(2 | 16)
        clip = _CenterClip.alloc().initWithFrame_(self.scroll.contentView().frame())
        clip.setDrawsBackground_(False)
        self.scroll.setContentView_(clip)
        self.scroll.setHasVerticalScroller_(True)
        self.scroll.setHasHorizontalScroller_(True)
        self.scroll.setAutohidesScrollers_(True)
        self.scroll.setAllowsMagnification_(True)  # pinch and double tap
        self.scroll.setMinMagnification_(ZOOM_RANGE[0])
        self.scroll.setMaxMagnification_(ZOOM_RANGE[1])
        self.scroll.setDrawsBackground_(True)
        self.scroll.setBackgroundColor_(NSColor.underPageBackgroundColor())
        self.scroll.setHidden_(True)
        p.contentView().addSubview_(self.scroll)
        self.text = NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, 400, 400))
        self.text.setEditable_(False)
        self.text.setSelectable_(True)
        self.text.setFont_(NSFont.monospacedSystemFontOfSize_weight_(12.0, 0.0))
        self.text.setAutoresizingMask_(0)  # its width is set by _fit_text: the visible width, so the lines wrap where the window ends
        self.text.setVerticallyResizable_(True)
        self.text.setHorizontallyResizable_(False)
        self.text.textContainer().setWidthTracksTextView_(True)
        self.text.setTextContainerInset_((12.0, 10.0))
        self.picture = None
        self.button = NSButton.buttonWithTitle_target_action_("Open", self._delegate, "openFile:")
        self.button.setControlSize_(1)  # small
        holder = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 160, 28))
        holder.addSubview_(self.button)
        self.zoom_buttons = []
        for k, (title, action) in enumerate((("−", "zoomOut:"), ("+", "zoomIn:"))):
            b = NSButton.buttonWithTitle_target_action_(title, self._delegate, action)
            b.setControlSize_(1)
            b.setFrame_(NSMakeRect(k * BUTTON_W, 3, BUTTON_W - 4, 22))
            holder.addSubview_(b)
            self.zoom_buttons.append(b)
        accessory = NSTitlebarAccessoryViewController.alloc().init()
        accessory.setView_(holder)
        accessory.setLayoutAttribute_(2)  # at the right end of the title bar
        p.addTitlebarAccessoryViewController_(accessory)
        p.setDelegate_(self._delegate)
        p.owner = self

    def open_in_app(self) -> None:
        if self.path is None:
            return
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(self.path)))
        self.close()  # (it would float over the app that was just opened)

    def close(self) -> None:
        if self.panel is not None:
            self.panel.close()  # -> windowWillClose_ -> _closed

    def _closed(self) -> None:
        panel, ql, scroll = self.panel, self.ql, self.scroll
        if panel is None:
            return
        self.panel = self.view = self.button = self.ql = self.scroll = self.text = self.picture = self.zoom_buttons = None
        self.key = self.path = None
        panel.owner = None
        panel.setDelegate_(None)
        ql.close()
        ql.removeFromSuperview()
        scroll.removeFromSuperview()
        self.on_closed()
