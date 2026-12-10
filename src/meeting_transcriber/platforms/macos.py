"""macOS implementations of the platform capabilities (Adapters over the tools the app always used).

Nothing here touches a macOS API at import time: every tool or library is reached when a method is called.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from ..core.errors import AppError, HelperError
from ..core.paths import PROJECT_DIR

TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")  # Homebrew (Apple silicon, Intel): where claude and friends usually are
NICE = 5  # a step below the app and the call it may be recording (the speaker models' process)
QOS_CLASS_UTILITY = 0x11  # <sys/qos.h>


class PosixProcessControl:
    def isolated(self) -> dict:
        return {"start_new_session": True}

    def terminate_tree(self, proc: subprocess.Popen, force: bool = False) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGTERM)  # the child and anything it started
        except OSError:
            pass  # already gone

    def tool_env(self, base: Mapping[str, str]) -> dict[str, str]:
        return {**base, "PATH": os.pathsep.join([base.get("PATH", ""), *TOOL_DIRS])}

    def lower_priority(self, whole_process: bool = False) -> None:
        if whole_process:
            os.nice(NICE)
            return
        import ctypes  # the thread's quality of service: macOS schedules it as background utility work

        if ctypes.CDLL("/usr/lib/libSystem.B.dylib").pthread_set_qos_class_self_np(QOS_CLASS_UTILITY, 0) != 0:
            raise OSError("pthread_set_qos_class_self_np refused")


class MacDesktop:
    """Finder and System Settings, through `open` (as the app always did)."""

    PANES = {
        "microphone": "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
        "screen": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    }

    def open(self, target: str | Path) -> None:
        subprocess.run(["open", str(target)], check=False)

    def reveal(self, path: str | Path) -> None:
        subprocess.run(["open", "-R", str(path)], check=False)

    def open_privacy_settings(self, which: str) -> None:
        subprocess.run(["open", self.PANES[which]], check=False)


class AfconvertCodec:
    """macOS's built-in afconvert / afinfo (no extra install)."""

    formats = {"aac": "m4a", "flac": "flac"}
    _ARGS = {"aac": ["-f", "m4af", "-d", "aac", "-b", "32000", "-c", "1"], "flac": ["-f", "flac", "-d", "flac"]}

    def available(self) -> bool:
        return True

    def duration(self, path: Path) -> float | None:
        r = subprocess.run(["afinfo", str(path)], capture_output=True, text=True)
        m = re.search(r"estimated duration:\s*([\d.]+)", r.stdout)
        return float(m.group(1)) if m else None

    def compress(self, wav: Path, dst: Path, mode: str) -> None:
        r = subprocess.run(["afconvert", *self._ARGS[mode], str(wav), str(dst)], capture_output=True, text=True)
        if r.returncode != 0:
            raise AppError(r.stderr.strip() or f"afconvert failed ({r.returncode})")

    def decode(self, src: Path, out: Path) -> None:
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(src), str(out)], check=True, capture_output=True)


def app_bundle(prefix: str | None = None) -> Path | None:
    """The .app this Python runs inside (build_app.sh puts its environment in <App>.app/Contents/Resources/venv), or None
    when it runs from a checkout or another install. `prefix`: the environment's folder (sys.prefix when not given)."""
    venv = Path(sys.prefix if prefix is None else prefix)
    for folder in venv.parents:
        if folder.suffix == ".app" and venv.is_relative_to(folder / "Contents" / "Resources"):
            return folder
    return None


def developer_mode() -> bool:
    """Running from a source checkout, not from the app. Only then may $MT_HELPER choose the helper: the app runs the one
    signed into its own bundle, whatever the environment says."""
    return PROJECT_DIR is not None and app_bundle() is None


def helper_path() -> Path | None:
    """The built `sck-audio` helper: in the app, the one in its Resources folder; from a checkout, $MT_HELPER if it is set
    and exists, else the one built in native/sck-audio."""
    candidates = []
    bundle = app_bundle()
    if bundle is not None:
        candidates.append(bundle / "Contents" / "Resources" / "sck-audio")
    elif developer_mode():
        if os.environ.get("MT_HELPER"):
            candidates.append(Path(os.environ["MT_HELPER"]))
        candidates.append(PROJECT_DIR / "native" / "sck-audio" / ".build" / "release" / "sck-audio")
    for c in candidates:
        if c.is_file():
            return c
    return None


class CoreAudioDevices:
    """The default devices, straight from CoreAudio (PortAudio's own list is a snapshot taken when it started)."""

    def default_input(self) -> int | None:
        from .coreaudio import default_input_id

        return default_input_id()

    def default_output(self) -> int | None:
        from .coreaudio import default_output_id

        return default_output_id()

    def name(self, device: int | None) -> str | None:
        from .coreaudio import device_name

        return device_name(device)


class ScreenCaptureKitAudio:
    """The Swift `sck-audio` helper (native/sck-audio), found by helper_path()."""

    def _executable(self) -> Path | None:
        return helper_path()

    def available(self) -> bool:
        return self._executable() is not None

    def start(self, out: Path, muted: bool):
        from .helper_protocol import HelperProcess

        exe = self._executable()
        if exe is None:
            raise HelperError("The system audio helper (sck-audio) was not found.")
        return HelperProcess(exe, out, muted)
