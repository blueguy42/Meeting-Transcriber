"""The geometry of choosing a screenshot area, without any window: where the buttons go, which part of the frame the pointer
is on, and how a chosen area in points becomes a crop box in the picture's pixels. Rectangles are (x, y, w, h) in points
with the origin at the top left; `bounds` is the screen's (w, h). screenshot.py draws and handles the events."""

BUTTON = 28.0  # size of the ✕ and ✓ buttons (rounded squares in a dark box)
GAP = 7.0
INSET = 8.0
HANDLE = 9.0
EDGE = 14.0  # how close to an edge line the pointer grabs it (inside or outside the line)
CORNER_HIT = 20.0
HINT_TOP = 52.0  # the top hint sits below the camera notch / menu bar
MIN_SIDE = 6.0  # a drag shorter than this is a click, not an area
INSIDE_MIN = (100.0, 50.0)  # smaller areas have no room for the buttons inside: they sit just outside
# resize handles: name -> (x factor, y factor) along the rectangle
HANDLES = {"nw": (0, 0), "n": (.5, 0), "ne": (1, 0), "w": (0, .5), "e": (1, .5), "sw": (0, 1), "s": (.5, 1), "se": (1, 1)}

def button_rects(sel, bounds) -> tuple:
    """-> (cancel rect, add rect, "inside" | "below" | "above") for the finished selection (top-left origin, in points).
    Inside the frame at its bottom right when it is big enough; otherwise just outside it, below or above."""
    x, y, w, h = sel
    total = BUTTON * 2 + GAP
    if w >= INSIDE_MIN[0] and h >= INSIDE_MIN[1]:
        left, top, where = x + w - INSET - total, y + h - INSET - BUTTON, "inside"
    else:
        where = "below"
        top = y + h + INSET
        if top + BUTTON > bounds[1] - 4:
            where, top = "above", y - INSET - BUTTON
        left = x + w - total
    left = min(max(left, 4.0), bounds[0] - total - 4.0)
    top = min(max(top, 4.0), bounds[1] - BUTTON - 4.0)
    return (left, top, BUTTON, BUTTON), (left + BUTTON + GAP, top, BUTTON, BUTTON), where


def normalized(x0, y0, x1, y1, bounds):
    """A rectangle (x, y, w, h) between two corners, kept inside the screen."""
    x0, x1 = sorted((min(max(x0, 0.0), bounds[0]), min(max(x1, 0.0), bounds[0])))
    y0, y1 = sorted((min(max(y0, 0.0), bounds[1]), min(max(y1, 0.0), bounds[1])))
    return (x0, y0, x1 - x0, y1 - y0)


def to_pixels(sel, bounds, image_size) -> tuple:
    """A selection in points -> the crop box in the picture's pixels (x, y, w, h), at least one pixel."""
    sx, sy = image_size[0] / bounds[0], image_size[1] / bounds[1]
    x, y, w, h = sel
    px, py = int(round(x * sx)), int(round(y * sy))
    return px, py, max(1, min(int(round(w * sx)), image_size[0] - px)), max(1, min(int(round(h * sy)), image_size[1] - py))


def inside(r, p) -> bool:
    return r[0] <= p[0] <= r[0] + r[2] and r[1] <= p[1] <= r[1] + r[3]


def handle_point(sel, name: str) -> tuple:
    """Where a resize handle (see HANDLES) of the area is."""
    x, y, w, h = sel
    fx, fy = HANDLES[name]
    return x + w * fx, y + h * fy


def hit(sel, p, bounds, ready: bool):
    """What is under the pointer `p`: 'cancel' | 'add' (the buttons, once the area is chosen) | a handle name | 'inside' | None."""
    if sel is None:
        return None
    if ready:
        cancel, add, _where = button_rects(sel, bounds)
        if inside(cancel, p):
            return "cancel"
        if inside(add, p):
            return "add"
    x, y, w, h = sel
    for name in ("nw", "ne", "sw", "se"):  # corners first, with a generous reach
        hx, hy = handle_point(sel, name)
        if abs(p[0] - hx) <= CORNER_HIT and abs(p[1] - hy) <= CORNER_HIT:
            return name
    band = min(EDGE, w / 3, h / 3)  # a small area keeps some inside to move it by
    if x - EDGE <= p[0] <= x + w + EDGE and y - EDGE <= p[1] <= y + h + EDGE:
        dist = {"n": abs(p[1] - y), "s": abs(p[1] - (y + h)), "w": abs(p[0] - x), "e": abs(p[0] - (x + w))}
        name = min(dist, key=dist.get)  # the nearest edge line, along its whole length
        if dist[name] <= band:
            return name
    return "inside" if inside(sel, p) else None
