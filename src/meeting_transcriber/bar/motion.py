"""The bar's movements as numbers, without any window: when each part of a movement starts and ends, the easing and the
bounce, and the pose (size, place, how far the buttons and the tab have faded) at any moment. morph.py hands them to Core
Animation."""

import math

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
