"""The bar's movements: coming onto the screen when the app opens, sliding into its edge as the slim tab and back, gliding
to an edge when you let go of a drag, and leaving the screen when the app quits.

Resizing a web view frame by frame cannot be smooth: the window and the page repaint separately, and every step needs the app's
main thread, which other work can hold up. So while it moves, the bar is a stand-in drawn by Core Animation: a
panel holding the bar's rounded shell as a layer, with pictures of the bar's and the tab's contents inside. The whole movement
is handed to Core Animation at once, which plays it at the screen's refresh rate whatever the app is doing. The real bar waits,
invisible, at the place where the movement ends."""

import json
import logging
import os
import sys

from AppKit import NSColor, NSView, NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorFullScreenAuxiliary, NSWindowCollectionBehaviorStationary
from Foundation import NSMakeRect
from Quartz import CACurrentMediaTime, CAKeyframeAnimation, CALayer, CAMediaTimingFunction, CATransaction
from WebKit import WKSnapshotConfiguration

from .constants import NONACTIVATING_PANEL, STATUS_LEVEL
from .surfaces import _OverlayPanel, js_literal

from .motion import (  # noqa: F401  (also read from here)
    BAR_RADIUS, TAB_RADIUS, Arrival, arrive_pose, bounce, BOUNCE, depart_pose, Departure, duration, EASE, ENTER_BAR, ENTER_TAB, FAR, Fold, GATHERED, GLIDE, glide_at, glide_duration, gone_pose, HIDE, knots, LEAVE_BAR, LEAVE_TAB, MOST, PEAK, pose_at, rest_pose, SHOW, SLACK, smooth, Travel, TURN)

log = logging.getLogger(__name__)

class _StageView(NSView):
    clicked = None

    def acceptsFirstMouse_(self, event):
        return True

    def mouseDown_(self, event):
        if self.clicked:
            self.clicked()


class _Stage:
    """The stand-in panel. Its window stops at the screen edge, so whatever goes past the edge is simply cut off."""

    def __init__(self, frame, capturable: bool, clicked):
        p = _OverlayPanel.alloc().initWithContentRect_styleMask_backing_defer_(frame, NONACTIVATING_PANEL, 2, False)
        p.setReleasedWhenClosed_(False)
        p.setFloatingPanel_(True)
        p.setHidesOnDeactivate_(False)
        p.setLevel_(STATUS_LEVEL)
        p.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorFullScreenAuxiliary | NSWindowCollectionBehaviorStationary)
        p.setOpaque_(False)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHasShadow_(False)  # the shell layer casts its own, which moves with it
        p.setAnimationBehavior_(2)  # none: it must appear and go at once
        p.setSharingType_(1 if (capturable or os.environ.get("MT_OVERLAY_CAPTURABLE")) else 0)
        view = _StageView.alloc().initWithFrame_(NSMakeRect(0, 0, frame.size.width, frame.size.height))
        view.clicked = clicked
        view.setLayer_(CALayer.layer())
        view.setWantsLayer_(True)
        p.setContentView_(view)
        self.panel, self.frame = p, frame

        def colour(r, g, b, alpha=1.0):
            return NSColor.colorWithSRGBRed_green_blue_alpha_(r / 255, g / 255, b / 255, alpha).CGColor()

        self.shell, self.clip = CALayer.layer(), CALayer.layer()
        self.shell.setBackgroundColor_(colour(30, 31, 36))  # the same as .bar and .tab in overlay.css
        self.shell.setBorderColor_(colour(255, 255, 255, 0.14))
        self.shell.setBorderWidth_(1.0)
        self.shell.setShadowOpacity_(0.32)
        self.shell.setShadowRadius_(9.0)
        self.shell.setShadowOffset_((0.0, -4.0))
        self.clip.setMasksToBounds_(True)
        self.bar, self.tab = CALayer.layer(), CALayer.layer()
        self.clip.addSublayer_(self.bar)
        self.clip.addSublayer_(self.tab)
        view.layer().addSublayer_(self.shell)
        view.layer().addSublayer_(self.clip)

    def picture(self, tab: bool, image, w: float, h: float) -> None:
        """The contents of one layout, from a snapshot of the page: all of it except its border, which the shell draws."""
        layer = self.tab if tab else self.bar
        cg = image.CGImageForProposedRect_context_hints_(None, None, None)
        cg = cg[0] if isinstance(cg, tuple) else cg
        mask = CALayer.layer()
        mask.setBackgroundColor_(NSColor.blackColor().CGColor())
        mask.setFrame_(NSMakeRect(1.5, 1.5, w - 3, h - 3))
        mask.setCornerRadius_((TAB_RADIUS if tab else BAR_RADIUS) - 1.5)
        CATransaction.begin()
        CATransaction.setDisableActions_(True)
        layer.setContents_(cg)
        layer.setBounds_(NSMakeRect(0, 0, w, h))
        layer.setMask_(mask)
        CATransaction.commit()

    def _values(self, pose: dict, side: str, edge: float) -> dict:
        """What every animated property of the layers is in one pose: (layer, key path) -> (value, what kind of movement it is)."""
        ox, oy = self.frame.origin.x, self.frame.origin.y
        inward = -1 if side == "right" else 1  # from the edge towards the middle of the screen
        near, far = edge + inward * pose["gap"], edge + inward * (pose["gap"] + pose["w"])
        past = near - inward * pose["tail"]
        left, width = min(far, past) - ox, abs(far - past)
        y, h = pose["y"] - oy, pose["h"]
        middle = (near + far) / 2 - ox
        out = {}
        for layer, inset in ((self.shell, 0), (self.clip, 1)):  # the clipping layer sits just inside the border
            out[layer, "position.x"] = (left + width / 2, "across")
            out[layer, "bounds.size.width"] = (width - 2 * inset, "width")
            out[layer, "position.y"] = (y, "middle")
            out[layer, "bounds.size.height"] = (h - 2 * inset, "down")
            out[layer, "cornerRadius"] = (pose["radius"] - inset, "corners")
        for layer, fade in ((self.bar, "buttons"), (self.tab, "tab")):
            out[layer, "position.x"] = (middle - left - 1, "width")  # centred on the part you can see
            out[layer, "position.y"] = (h / 2 - 1, "down")
            out[layer, "opacity"] = (pose[fade], fade)
        out[self.bar, "transform.scale"] = (pose["scale"], "down")
        return out

    def stand(self, pose: dict, side: str, edge: float) -> None:
        CATransaction.begin()
        CATransaction.setDisableActions_(True)
        for (layer, key), (value, _what) in self._values(pose, side, edge).items():
            layer.setValue_forKeyPath_(value, key)
        CATransaction.commit()

    def play(self, movement, a: dict, b: dict, side: str, edge: float) -> None:
        """Hand the whole movement (a Fold or a Travel) from pose a to pose b to Core Animation."""
        seen = {}

        def values(t):
            if t not in seen:
                seen[t] = self._values(movement.pose(a, b, t), side, edge)
            return seen[t]

        self.stand(b, side, edge)  # where the layers stay once the animation is over
        ease = CAMediaTimingFunction.functionWithControlPoints____(*EASE)
        CATransaction.begin()
        for (layer, key), (_value, what) in values(0.0).items():
            moments = movement.knots(*movement.track(what))
            animation = CAKeyframeAnimation.animationWithKeyPath_(key)
            animation.setValues_([values(t)[layer, key][0] for t in moments])
            animation.setKeyTimes_([t / movement.total for t in moments])
            animation.setTimingFunctions_([ease] * (len(moments) - 1))
            animation.setDuration_(movement.total)
            layer.addAnimation_forKey_(animation, key)
        CATransaction.commit()
        CATransaction.flush()

    def close(self) -> None:
        self.panel.orderOut_(None)
        self.panel.close()


class _Standin:
    """A movement of the bar played by a stand-in panel while the real bar waits, invisible, where it will end."""

    hiding = False  # whether the bar is on its way to being the tab (a Slide)

    def __init__(self, bar):
        self.bar = bar
        self.stage = None
        self.rendering = False  # False until the first picture is taken: the page must not change before that
        self.moving = False
        self.done = False
        self._timers = []
        self._turn = None  # the interpreter's own thread turn length, while it is shortened

    def _hurry(self, on: bool) -> None:
        """Setting up takes a few dozen calls into macOS, and after each one this thread waits for its turn to run Python again:
        5 ms a time when something else (a meeting being processed) is busy, which adds up to half a second before anything
        moves. Shorter turns for those few moments keep the start prompt; once it moves, Python is not involved."""
        if on and self._turn is None:
            self._turn = sys.getswitchinterval()
            sys.setswitchinterval(min(self._turn, TURN))
        elif not on and self._turn is not None:
            sys.setswitchinterval(self._turn)
            self._turn = None

    def _edge(self) -> float:
        v = self.bar._screen().visibleFrame()
        return v.origin.x + v.size.width if self.bar.side == "right" else v.origin.x

    def _pose(self, tab: bool, f) -> dict:
        gap = self._edge() - (f.origin.x + f.size.width) if self.bar.side == "right" else f.origin.x - self._edge()
        return rest_pose(tab, gap, f.origin.y + f.size.height / 2, f.size.width, f.size.height)

    def _picture(self, then) -> None:
        """Snapshot the bar's page and pass the picture to `then`."""
        def taken(image, error):
            if self.done:
                return
            if image is None:
                log.warning("Could not picture the bar, so it will not move: %s", error)
                self._give_up()
                return
            then(image)

        self.bar.surface.web.takeSnapshotWithConfiguration_completionHandler_(WKSnapshotConfiguration.alloc().init(), self._guard(taken))

    def _guard(self, fn):
        def call(*args):
            try:
                fn(*args)
            except Exception:
                log.exception("The bar could not move")
                self._give_up()

        return call

    def _cover(self, tab: bool, image, w: float, h: float, pose: dict, reach: float) -> None:
        """Put the stand-in on screen, showing the picture in the given pose; it reaches that far in from the screen edge."""
        edge = self._edge()
        v = self.bar._screen().frame()
        self.stage = _Stage(NSMakeRect(edge - reach if self.bar.side == "right" else edge, v.origin.y, reach, v.size.height), self.bar.capturable, self._clicked)
        self.stage.picture(tab, image, w, h)
        self.stage.stand(pose, self.bar.side, edge)
        self.stage.panel.orderFrontRegardless()
        CATransaction.flush()

    def _vanish(self) -> None:
        """Make the real bar invisible and deaf (the stand-in is covering it)."""
        panel = self.bar.surface.panel
        panel.setAlphaValue_(0.0)
        panel.setIgnoresMouseEvents_(True)

    def _play(self, movement, a: dict, b: dict) -> None:
        self._cancel_timers()
        self.moving = True
        self.stage.play(movement, a, b, self.bar.side, self._edge())
        self._timers.append(self.bar.later(movement.total + 0.02, self.finish))
        self._hurry(False)

    # ---- the end
    def _give_up(self) -> None:
        if not self.done:
            self.bar.end_slide()

    def finish(self) -> None:
        if not self.done:
            self.bar.end_slide()

    def _cancel_timers(self) -> None:
        for timer in self._timers:
            timer.invalidate()
        self._timers = []

    def close(self) -> None:
        """Take the stand-in away and give the real bar back (Bar.end_slide puts it in place first)."""
        self.done = True
        self._cancel_timers()
        self._hurry(False)
        panel = self.bar.surface.panel
        panel.setAlphaValue_(1.0)
        panel.setIgnoresMouseEvents_(False)
        panel.invalidateShadow()
        if self.stage is not None:
            stage, self.stage = self.stage, None
            if panel.isVisible():
                self.bar.later(0.05, stage.close)  # the bar is drawn underneath before the stand-in goes
            else:
                stage.close()


class Slide(_Standin):
    """One hide or show. First a picture of what is there now is taken and the stand-in put exactly over it; then the real bar,
    now invisible, is laid out the other way at the place it will end, and pictured too; then the stand-in moves."""

    def __init__(self, bar, hiding: bool):
        super().__init__(bar)
        self.hiding = hiding
        self._poses = {}  # False: the bar at rest, True: the tab
        self._sizes = {}
        self._images = {}
        self._from = self._to = None
        self._began = 0.0

    # ---- getting ready
    def begin(self) -> None:
        self._hurry(True)
        self._timers.append(self.bar.later(1.5, self._give_up))
        self.bar.surface.eval("window.__setHover && window.__setHover(null)")  # a lit button must not be in the picture
        f = self.bar.surface.panel.frame()
        old = not self.hiding  # the layout on screen now: True is the tab
        self._sizes[old] = (f.size.width, f.size.height)
        self._poses[old] = self._pose(old, f)
        self._picture(self._keep(old, self._laid_out))

    def _keep(self, tab: bool, then):
        def kept(image):
            self._images[tab] = image
            then()

        return kept

    def _laid_out(self) -> None:
        """The first picture is in: cover the bar with it, then have the page switch to the other layout."""
        old = not self.hiding
        pose = self._poses[old]
        w, h = self._sizes[old]
        self._cover(old, self._images[old], w, h, pose, pose["gap"] + w + SLACK + 60)
        self._timers.append(self.bar.later(0.02, self._guard(self._switch)))  # the stand-in is on screen before the bar goes

    def _switch(self) -> None:
        if self.done:
            return
        self._vanish()
        panel = self.bar.surface.panel
        self.rendering = True
        js = f"JSON.stringify(window.__layout({js_literal(self.bar.page_state())}))"

        def measured(result, error):
            if self.done:
                return
            if result is None:
                log.warning("Could not measure the bar, so it will not slide: %s", error)
                self._give_up()
                return
            self.bar.set_size(*json.loads(result))
            self._sizes[self.hiding] = self.bar.size
            panel.setFrame_display_(self.bar.target_frame(), True)
            self._poses[self.hiding] = self._pose(self.hiding, panel.frame())  # macOS may have rounded it
            self._picture(self._keep(self.hiding, self._start))

        self.bar.surface.web.evaluateJavaScript_completionHandler_(js, self._guard(measured))

    # ---- moving
    def _start(self) -> None:
        self.stage.picture(self.hiding, self._images[self.hiding], *self._sizes[self.hiding])
        self._move(self._poses[not self.hiding], self._poses[self.hiding])

    def _move(self, a: dict, b: dict) -> None:
        self._from, self._to = a, b
        self._began = CACurrentMediaTime()
        self._play(Fold(self.hiding), a, b)

    def pose_now(self) -> dict:
        return pose_at(self._from, self._to, self.hiding, CACurrentMediaTime() - self._began)

    def _clicked(self) -> None:
        self.bar.set_hidden(not self.bar.hidden)

    def turn_around(self) -> None:
        """Asked the other way while moving: head back from wherever it has got to (both pictures are already there)."""
        if not self.moving:  # it had hardly started: just be there
            self.bar.end_slide()
            return
        here = self.pose_now()
        self.hiding = not self.hiding
        self.bar.set_size(*self._sizes[self.hiding])
        self.bar.surface.eval(f"window.__layout && window.__layout({js_literal(self.bar.page_state())})")
        panel = self.bar.surface.panel
        panel.setFrame_display_(self.bar.target_frame(), True)
        self._poses[self.hiding] = self._pose(self.hiding, panel.frame())
        self._move(here, self._poses[self.hiding])


class Glide(_Standin):
    """The bar (or the tab) travelling from where you let go of it to its place on the nearer edge. The real bar goes there
    at once, invisible; the stand-in, a picture of it, starts where your pointer left it."""

    def __init__(self, bar, released):
        super().__init__(bar)
        self.released = released  # the panel's frame at the moment of letting go
        self.rendering = True  # the page shows the new side already: that is what to picture

    def begin(self) -> None:
        self._hurry(True)
        self._timers.append(self.bar.later(1.5, self._give_up))
        self._picture(self._travel)

    def _travel(self, image) -> None:
        tab, panel = self.bar.hidden, self.bar.surface.panel
        f = self.released
        w, h = f.size.width, f.size.height
        start = {**self._pose(tab, f), "tail": 0.0}  # lifted off the edge: rounded all round
        end_frame = self.bar.target_frame()
        end = self._pose(tab, end_frame)
        self._cover(tab, image, w, h, start, max(start["gap"], end["gap"]) + w + SLACK)

        def go():
            if self.done:
                return
            self._vanish()
            panel.setFrame_display_(end_frame, True)
            arrived = self._pose(tab, panel.frame())  # macOS may have rounded it
            self._play(Travel(start, arrived), start, arrived)

        self._timers.append(self.bar.later(0.02, self._guard(go)))  # the stand-in is on screen before the bar goes

    def _clicked(self) -> None:
        self.bar.end_slide()  # caught on the way: it is simply there


class Exit(Slide):
    """The app is quitting: the bar closes up into its tab and leaves the screen (a hidden tab just leaves), then `done`
    is called. It is called whatever happens. A bar is got ready like a hide: pictured, laid out as the tab, pictured."""

    def __init__(self, bar, done):
        super().__init__(bar, True)
        self._after = done
        self._was_hidden = bar.hidden

    def begin(self) -> None:
        if not self._was_hidden:
            super().begin()
            return
        self._hurry(True)
        self._timers.append(self.bar.later(1.5, self._give_up))
        self._picture(self._tab_goes)

    def _switch(self) -> None:
        if not self.done:
            self.bar.hidden = True  # for as long as this takes: it is not saved
            super()._switch()

    def _move(self, a: dict, b: dict) -> None:
        self._play(Departure(False), a, gone_pose(a, self._sizes[True]))

    def _tab_goes(self, image) -> None:
        f = self.bar.surface.panel.frame()
        standing = self._pose(True, f)
        self._cover(True, image, f.size.width, f.size.height, standing, standing["gap"] + f.size.width + SLACK)

        def go():
            if self.done:
                return
            self._vanish()
            self._play(Departure(True), standing, gone_pose(standing))

        self._timers.append(self.bar.later(0.02, self._guard(go)))  # the stand-in is on screen before the bar goes

    def _clicked(self) -> None:
        pass  # too late to catch it

    def close(self) -> None:
        self.bar.surface.hide()  # it has left: it must not come back into view
        super().close()
        if self.bar.hidden != self._was_hidden:  # should the app not end after all, it is as you left it
            self.bar.hidden = self._was_hidden
            self.bar.surface.eval(f"window.__layout && window.__layout({js_literal(self.bar.page_state())})")
        done, self._after = self._after, None
        if done is not None:
            done()


class Entrance(_Standin):
    """The app is opening: the bar comes onto the screen (a bar left hidden: its tab). The real bar waits, invisible, in its
    place until its page has loaded and been pictured: as the tab, and then as it will stand."""

    def __init__(self, bar):
        super().__init__(bar)
        self._was_hidden = bar.hidden
        self._started = False
        self._poses, self._sizes, self._images = {}, {}, {}  # False: the bar, True: the tab

    def begin(self) -> None:
        self._vanish()
        self.bar.surface.panel.setFrame_display_(self.bar.target_frame(), True)
        self.bar.surface.show()  # (a page is only drawn, and can only be pictured, in a window that is on the screen)
        self._timers.append(self.bar.later(4.0, self._give_up))  # however it goes, the bar must turn up

    def ready(self) -> None:
        """The page has loaded."""
        if self.done or self._started:
            return
        self._started = True
        self._hurry(True)
        stand = lambda: self._lay(False, self._come)  # noqa: E731
        self._guard(self._lay)(True, self._come if self._was_hidden else stand)

    def _lay(self, tab: bool, then) -> None:
        """Lay the page and the invisible panel out as the tab or the bar, picture it, and carry on with `then`."""
        self.bar.hidden = tab  # for as long as this takes: it is not saved
        self.rendering = True
        panel = self.bar.surface.panel

        def measured(result, error):
            if self.done:
                return
            if result is None:
                log.warning("Could not measure the bar, so it will just appear: %s", error)
                self._give_up()
                return
            self.bar.set_size(*json.loads(result))
            self._sizes[tab] = self.bar.size
            panel.setFrame_display_(self.bar.target_frame(), True)
            self._poses[tab] = self._pose(tab, panel.frame())

            def kept(image):
                self._images[tab] = image
                then()

            self._picture(kept)

        js = f"JSON.stringify(window.__layout({js_literal(self.bar.page_state())}))"
        self.bar.surface.web.evaluateJavaScript_completionHandler_(js, self._guard(measured))

    def _come(self) -> None:
        tab, standing = self._was_hidden, self._poses[self._was_hidden]
        away = gone_pose(standing, self._sizes[True])
        self._cover(True, self._images[True], *self._sizes[True], away, standing["gap"] + standing["w"] + SLACK)
        if not tab:
            self.stage.picture(False, self._images[False], *self._sizes[False])
        self._play(Arrival(tab), away, standing)

    def _clicked(self) -> None:
        self.bar.end_slide()  # caught on the way: it is simply there

    def close(self) -> None:
        super().close()
        if self.bar.hidden != self._was_hidden:  # given up half way through getting ready
            self.bar.hidden = self._was_hidden
            self.bar.surface.eval(f"window.__layout && window.__layout({js_literal(self.bar.page_state())})")
