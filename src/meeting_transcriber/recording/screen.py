"""Looking at the screen: the pointer, grabbing a display at its real resolution (both through the platform layer), and
whether Screen Recording is allowed."""

import logging
import sys

from .. import platforms
from ..desktop import permissions

log = logging.getLogger(__name__)


def mouse_position() -> tuple[float, float]:
    """Cursor position in points with a top-left origin: the same grid as the display bounds."""
    return platforms.current().screen.pointer()


def grab_display(x: float, y: float):
    """The display under (x, y) at its real pixel resolution (a Retina screen is 2x its point size), as a Pillow image."""
    return platforms.current().screen.grab_display(x, y)


def cg_to_pil(cg):
    """A Quartz picture (CGImage) as a Pillow image (the area chosen on a frozen screen; macOS only)."""
    return platforms.current().screen.to_image(cg)


def screen_access() -> bool:
    """macOS silently hands screenshot tools just the wallpaper when Screen Recording is not allowed."""
    if sys.platform != "darwin" or permissions.screen_granted():
        return True
    permissions.request_screen()  # shows the system prompt the first time
    return False
