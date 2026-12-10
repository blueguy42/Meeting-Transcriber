"""The two macOS permissions the app needs, and how to ask for them.

  - Microphone                       -> your voice
  - Screen & System Audio Recording  -> other participants' audio, and screenshots

macOS shows each system prompt only once; after that the user has to flip the switch in System
Settings, so this module also opens the right Settings pane.
"""

import ctypes
import json
import logging

from .. import platforms
from ..core import fileio
from ..settings import config

log = logging.getLogger(__name__)

LABELS = {"microphone": "Microphone", "screen": "Screen & System Audio Recording"}

_cg_lib = None


def _cg():
    """CoreGraphics, loaded on first use rather than at import: importing this module (as the recorder does) must not need
    macOS, so the core can be imported and tested anywhere."""
    global _cg_lib
    if _cg_lib is None:
        lib = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        lib.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        lib.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
        _cg_lib = lib
    return _cg_lib


def mic_status() -> str:
    """'granted', 'denied', 'undetermined' (never asked) or 'unknown'. Never shows a prompt."""
    try:
        import AVFoundation as AV

        code = int(AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeAudio))
    except Exception:
        log.debug("Could not read the microphone permission", exc_info=True)
        return "unknown"
    return {0: "undetermined", 1: "denied", 2: "denied", 3: "granted"}.get(code, "unknown")


def request_mic(done) -> None:
    """Show the system microphone prompt; done(granted: bool) is called later, on a background thread."""
    import AVFoundation as AV

    AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(AV.AVMediaTypeAudio, lambda ok: done(bool(ok)))


def screen_granted() -> bool:
    return bool(_cg().CGPreflightScreenCaptureAccess())


def request_screen() -> None:
    """Shows the system prompt the first time (and adds the app to the Settings list); later calls do nothing."""
    _cg().CGRequestScreenCaptureAccess()


def missing() -> list[str]:
    """Permissions that are definitely not granted ('microphone' / 'screen')."""
    out = []
    if mic_status() in ("denied", "undetermined"):
        out.append("microphone")
    if not screen_granted():
        out.append("screen")
    return out


def open_settings(which: str) -> None:
    platforms.current().desktop.open_privacy_settings(which)


# ---- remembering that the welcome step has been shown
def _state_path():
    return config.settings_dir() / "state.json"


def welcomed() -> bool:
    try:
        return bool(json.loads(_state_path().read_text(encoding="utf-8")).get("welcomed"))
    except Exception:
        log.debug("No first-launch state yet (or it could not be read)", exc_info=True)
        return False


def mark_welcomed() -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fileio.write_json(path, {"welcomed": True})
