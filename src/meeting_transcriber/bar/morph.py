"""The bar's movements: coming onto the screen when the app opens, sliding into its edge as the slim tab and back, gliding
to an edge when you let go of a drag, and leaving the screen when the app quits.

Resizing a web view frame by frame cannot be smooth: the window and the page repaint separately, and every step needs the app's
main thread, which other work can hold up. So while it moves, the bar is a stand-in drawn by Core Animation: a
panel holding the bar's rounded shell as a layer, with pictures of the bar's and the tab's contents inside. The whole movement
is handed to Core Animation at once, which plays it at the screen's refresh rate whatever the app is doing. The real bar waits,
invisible, at the place where the movement ends."""

import json
import logging
import math
import os
import sys

from AppKit import NSColor, NSView, NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorFullScreenAuxiliary, NSWindowCollectionBehaviorStationary
from Foundation import NSMakeRect
from Quartz import CACurrentMediaTime, CAKeyframeAnimation, CALayer, CAMediaTimingFunction, CATransaction
from WebKit import WKSnapshotConfiguration

from .constants import NONACTIVATING_PANEL, STATUS_LEVEL
from .surfaces import _OverlayPanel, js_literal

log = logging.getLogger(__name__)

# When each part of the movement starts and ends, in seconds. The two steps overlap, so it never comes to a stop halfway.
#   close / open: the height (and the buttons gathering or spreading); swipe: into or out of the screen edge;
#   buttons / tab: the two contents fading
HIDE = {"close": (0.0, 0.20), "swipe": (0.11, 0.33), "buttons": (0.015, 0.16), "tab": (0.10, 0.23)}
SHOW = {"swipe": (0.0, 0.20), "open": (0.095, 0.36), "buttons": (0.135, 0.27), "tab": (0.05, 0.16)}
BOUNCE = {"close": 8.0, "swipe": 6.0, "open": 10.0, "glide": 8.0, "leave": 8.0}  # how far (points) each step runs past its target before settling
GLIDE = (0.22, 0.33)  # a glide after a drag takes this long, from the shortest to the longest...
FAR = 700.0  # ...which is reached this many points away
# Leaving (the app quits): the bar closes up into the hidden tab, as when it hides, but away from the edge, and the tab
# then goes off the screen; a bar that is hidden already only goes off.
LEAVE_BAR = {"close": (0.0, 0.20), "leave": (0.12, 0.38), "buttons": (0.015, 0.16), "tab": (0.08, 0.20)}
LEAVE_TAB = {"close": (0.0, 0.28), "leave": (0.0, 0.28), "buttons": (0.0, 0.28), "tab": (0.0, 0.28)}
# Entering (the app opens) is leaving the other way round: the tab comes onto the screen, away from the edge, and opens up
# into the bar; a bar that was left hidden only comes on, as the tab.
ENTER_BAR = {"slide": (0.0, 0.26), "open": (0.18, 0.38), "tab": (0.18, 0.30), "buttons": (0.22, 0.365)}
ENTER_TAB = {"slide": (0.0, 0.28), "open": (0.0, 0.28), "tab": (0.0, 0.28), "buttons": (0.0, 0.28)}
MOST = 0.15  # ...but never more than this share of the way (a turn-around may have hardly any way to go)
PEAK = 0.66  # the point of a step at which it is furthest past
EASE = (0.37, 0.0, 0.63, 1.0)  # Core Animation's version of smooth(), used between the knots of a movement
SLACK = 40.0  # room around the movement for the bounce and the shadow
TURN = 0.0005  # how often Python's threads take turns while a movement is being set up (see _Standin._hurry)

BAR_RADIUS, TAB_RADIUS = 20.0, 14.0
GATHERED = 0.45  # the buttons' size once they have gathered in the middle


def smooth(u: float) -> float:
    """Ease in and out: starts and ends at rest."""
    return (1 - math.cos(math.pi * min(max(u, 0.0), 1.0))) / 2


def bounce(u: float, over: float) -> float:
    """Ease in, run a little past the target, ease back onto it. At rest at the start, at the furthest point and at the end."""
    u = min(max(u, 0.0), 1.0)
    if u < PEAK:
        return (1 + over) * smooth(u / PEAK)
    return 1 + over - over * smooth((u - PEAK) / (1 - PEAK))


def duration(hiding: bool) -> float:
    return max(end for _start, end in (HIDE if hiding else SHOW).values())


def rest_pose(tab: bool, gap: float, y: float, w: float, h: float) -> dict:
    """The bar (or the tab) standing still. gap: from the screen edge to its near side; y: its middle, in screen coordinates;
    tail: how far its shell reaches past the edge (the tab is square against the edge: its corners there are off the screen)."""
    return {"gap": gap, "y": y, "w": w, "h": h, "tail": TAB_RADIUS if tab else 0.0, "radius": TAB_RADIUS if tab else BAR_RADIUS,
            "buttons": 0.0 if tab else 1.0, "scale": GATHERED if tab else 1.0, "tab": 1.0 if tab else 0.0}


def pose_at(a: dict, b: dict, hiding: bool, t: float) -> dict:
    """Where everything is t seconds into the movement from pose a to pose b."""
    steps = HIDE if hiding else SHOW

    def at(step):
        start, end = steps[step]
        return (t - start) / (end - start)

    def springy(step, way):
        return bounce(at(step), min(BOUNCE[step] / way, MOST) if way else 0.0)

    height = "close" if hiding else "open"
    h = springy(height, abs(b["h"] - a["h"]))
    s = springy("swipe", abs((b["gap"] + b["w"]) - (a["gap"] + a["w"])))  # the side facing the middle of the screen is what you see move
    how = {"h": h, "scale": h, "y": smooth(at(height)), "gap": s, "w": s, "tail": s, "radius": smooth(at("swipe")),
           "buttons": smooth(at("buttons")), "tab": smooth(at("tab"))}
    return {k: a[k] + (b[k] - a[k]) * how[k] for k in a}


def knots(hiding: bool, step: str, springy: bool) -> list:
    """The moments that describe one step: between each two of them a value only eases from one to the other. So Core
    Animation needs no more than these (and building the animation costs next to nothing)."""
    start, end = (HIDE if hiding else SHOW)[step]
    inner = [start, start + PEAK * (end - start), end] if springy else [start, end]
    return sorted({0.0, duration(hiding), *inner})


def glide_duration(distance: float) -> float:
    return GLIDE[0] + (GLIDE[1] - GLIDE[0]) * min(distance / FAR, 1.0)


def glide_at(a: dict, b: dict, t: float) -> dict:
    """Where everything is t seconds into the glide from where you let go (pose a) to the edge (pose b): in a straight line,
    on the same curve as hiding and showing. The size stays; a tab squares off against the edge as it arrives."""
    distance = math.hypot(b["gap"] - a["gap"], b["y"] - a["y"])
    s = bounce(t / glide_duration(distance), min(BOUNCE["glide"] / distance, MOST) if distance else 0.0)
    return {k: a[k] + (b[k] - a[k]) * s for k in a}


def depart_pose(a: dict, b: dict, steps: dict, t: float) -> dict:
    """Where everything is t seconds into leaving, from pose a (standing) to pose b (off the screen). A bar narrows about
    its middle as it closes up. The way out has the same curve as hiding, with its bounce played backwards: first it draws
    back a little from the edge, then it goes."""

    def at(step):
        start, end = steps[step]
        return (t - start) / (end - start)

    def over(step, way):
        return min(BOUNCE[step] / way, MOST) if way else 0.0

    h = bounce(at("close"), over("close", abs(b["h"] - a["h"])))
    closing = smooth(at("close"))
    travel = b["gap"] - a["gap"] - (a["w"] - b["w"]) / 2  # how far its middle goes
    gone = 1 - bounce(1 - at("leave"), over("leave", abs(travel)))
    how = {"h": h, "scale": h, "w": closing, "radius": closing, "tail": closing, "buttons": smooth(at("buttons")), "tab": smooth(at("tab"))}
    pose = {k: a[k] + (b[k] - a[k]) * how.get(k, 0.0) for k in a}
    pose["gap"] = a["gap"] + (a["w"] - pose["w"]) / 2 + travel * gone
    return pose


def gone_pose(a: dict, tab_size: tuple = None) -> dict:
    """Off the screen, past the edge, from where a bar or a tab stands. A bar has closed up into the tab (of that size,
    rounded all round, since it is away from the edge)."""
    if a["tab"] < 0.5:
        a = {**rest_pose(True, a["gap"] + (a["w"] - tab_size[0]) / 2, a["y"], *tab_size), "tail": 0.0}
    return {**a, "gap": -(a["w"] + SLACK)}


def arrive_pose(a: dict, b: dict, steps: dict, t: float) -> dict:
    """Where everything is t seconds into entering, from pose a (off the screen) to pose b (standing): it comes on, runs a
    little past its place (away from the edge) and settles; a bar opens up from the tab on the way, as when it is shown."""

    def at(step):
        start, end = steps[step]
        return (t - start) / (end - start)

    def over(step, way):
        return min(BOUNCE[step] / way, MOST) if way else 0.0

    h = bounce(at("open"), over("open", abs(b["h"] - a["h"])))
    opening = smooth(at("open"))
    travel = b["gap"] - a["gap"] - (a["w"] - b["w"]) / 2  # how far its middle comes
    came = bounce(at("slide"), over("leave", abs(travel)))
    how = {"h": h, "scale": h, "w": opening, "radius": opening, "tail": opening, "buttons": smooth(at("buttons")), "tab": smooth(at("tab"))}
    pose = {k: a[k] + (b[k] - a[k]) * how.get(k, 0.0) for k in a}
    pose["gap"] = a["gap"] + (a["w"] - pose["w"]) / 2 + travel * came
    return pose


class Arrival:
    """The movement of entering, as Core Animation needs to know it."""

    def __init__(self, tab: bool):
        self.steps = ENTER_TAB if tab else ENTER_BAR
        self.total = max(end for _start, end in self.steps.values())

    def pose(self, a: dict, b: dict, t: float) -> dict:
        return arrive_pose(a, b, self.steps, t)

    def track(self, what: str) -> tuple:
        return {"across": ("slide", True), "down": ("open", True), "buttons": ("buttons", False), "tab": ("tab", False)}.get(what, ("open", False))

    def knots(self, step: str, springy: bool) -> list:
        start, end = self.steps[step]
        inner = [start, start + PEAK * (end - start), end] if springy else [start, end]
        return sorted({0.0, self.total, *inner})


class Departure:
    """The movement of leaving, as Core Animation needs to know it."""

    def __init__(self, tab: bool):
        self.steps = LEAVE_TAB if tab else LEAVE_BAR
        self.total = max(end for _start, end in self.steps.values())

    def pose(self, a: dict, b: dict, t: float) -> dict:
        return depart_pose(a, b, self.steps, t)

    def track(self, what: str) -> tuple:
        return {"across": ("leave", True), "down": ("close", True), "buttons": ("buttons", False), "tab": ("tab", False)}.get(what, ("close", False))

    def knots(self, step: str, springy: bool) -> list:
        start, end = self.steps[step]
        peak = 1 - PEAK if step == "leave" else PEAK  # backwards: its furthest point comes early
        inner = [start, start + peak * (end - start), end] if springy else [start, end]
        return sorted({0.0, self.total, *inner})


class Fold:
    """The movement of hiding or showing, as Core Animation needs to know it."""

    def __init__(self, hiding: bool):
        self.hiding, self.total = hiding, duration(hiding)

    def pose(self, a: dict, b: dict, t: float) -> dict:
        return pose_at(a, b, self.hiding, t)

    def track(self, what: str) -> tuple:
        """(the step a property moves with, whether that step bounces it)"""
        height = "close" if self.hiding else "open"
        return {"across": ("swipe", True), "width": ("swipe", True), "down": (height, True), "middle": (height, False),
                "corners": ("swipe", False)}.get(what, (what, False))

    def knots(self, step: str, springy: bool) -> list:
        return knots(self.hiding, step, springy)


class Travel:
    """The movement of a glide: everything moves together."""

    def __init__(self, a: dict, b: dict):
        self.total = glide_duration(math.hypot(b["gap"] - a["gap"], b["y"] - a["y"]))

    def pose(self, a: dict, b: dict, t: float) -> dict:
        return glide_at(a, b, t)

    def track(self, what: str) -> tuple:
        return "glide", True

    def knots(self, step: str, springy: bool) -> list:
        return [0.0, PEAK * self.total, self.total]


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
