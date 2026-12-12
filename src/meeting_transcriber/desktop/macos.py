"""Small macOS helpers every part of the app shares: the main thread, notifications, dialogs, timers and the app's own icon."""

import json
import logging
import os

from PyObjCTools import AppHelper

from ..settings import config

log = logging.getLogger(__name__)


def on_main(fn, *args):
    """AppKit objects must only be touched from the main thread (hotkeys/workers run elsewhere)."""
    AppHelper.callAfter(fn, *args)


# Notifications are shown by the launcher (native/launcher), the process macOS knows as Meeting Transcriber: this Python
# runs as Python.app, so a notification of its own would be shown, and asked for, as "Python". The launcher reads this
# process's stdout; each notification is one JSON line there ({"notification": {"title", "body", "folder"}}), and anything
# else written to stdout goes on to the log as before.
LAUNCHER_ENV = "MT_NOTIFICATIONS"  # set to "launcher" by the launcher
FIELD_MAX = 600  # characters per field: a line stays far below PIPE_BUF (4096 bytes), so each one is written in one piece


def notification_line(title: str, message: str = "", folder=None) -> bytes:
    """folder: a meeting folder that clicking the notification shows in Finder."""
    fields = {k: str(v)[:FIELD_MAX] for k, v in {"title": title, "body": message}.items()}
    if folder is not None and len(str(folder)) <= FIELD_MAX:  # (a path that was cut would point somewhere else)
        fields["folder"] = str(folder)
    return (json.dumps({"notification": fields}, ensure_ascii=True) + "\n").encode()


def notify(title, message="", folder=None):
    """Show a notification (through the launcher). Run from a terminal, without the launcher, it is only logged."""
    log.info("Notification: %s", f"{title}: {message}" if message else title)
    if os.environ.get(LAUNCHER_ENV) != "launcher":
        return
    try:
        os.write(1, notification_line(title, message, folder))
    except OSError:
        log.warning("Could not hand a notification to the launcher", exc_info=True)


def alert(title: str, message: str, ok: str = "OK", cancel: str | None = None, destructive_second: bool = False):
    """A modal dialog. True if the first button (ok) was pressed. With destructive_second the answer is "first" or "second"
    instead, and the second button is drawn as the dangerous one (the first stays the default)."""
    from AppKit import NSAlert

    a = NSAlert.alloc().init()
    a.setMessageText_(title)
    a.setInformativeText_(message)
    icon = app_icon()
    if icon is not None:
        a.setIcon_(icon)
    a.addButtonWithTitle_(ok)
    if cancel:
        a.addButtonWithTitle_(cancel)
    if destructive_second:
        try:
            a.buttons()[1].setHasDestructiveAction_(True)
        except Exception:
            log.debug("Could not mark the alert's second button as destructive", exc_info=True)
        return "first" if a.runModal() == 1000 else "second"
    return a.runModal() == 1000  # NSAlertFirstButtonReturn


_timers = []  # NSTimers are kept alive here


def every(seconds: float, fn) -> None:
    """Call fn() every `seconds` on the main thread, also while a dialog (open panel, alert) is showing."""
    from AppKit import NSRunLoop, NSRunLoopCommonModes
    from Foundation import NSTimer

    t = NSTimer.timerWithTimeInterval_repeats_block_(seconds, True, lambda _t: fn())
    NSRunLoop.mainRunLoop().addTimer_forMode_(t, NSRunLoopCommonModes)
    _timers.append(t)


def bring_to_front():
    from AppKit import NSApp

    NSApp.activateIgnoringOtherApps_(True)  # an app without a Dock icon opens its dialogs behind other windows otherwise


def app_icon():
    """The app's logo (resources/icons/AppIcon.icns). The app runs inside Python, so without this its dialogs show Python's rocket."""
    from AppKit import NSImage

    path = config.RESOURCES / "icons" / "AppIcon.icns"
    return NSImage.alloc().initWithContentsOfFile_(str(path)) if path.exists() else None


def hide_dock_icon():
    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    icon = app_icon()
    if icon is not None:
        app.setApplicationIconImage_(icon)  # alerts, open panels and the app switcher use this


_activity = None  # keeps the "do not nap" assertion alive for the life of the app


def stay_responsive():
    """An app that is never frontmost (this one has no Dock icon and its panels never take focus) is a prime
    candidate for App Nap: after a while macOS coalesces its timers and delays its events, which showed up as hover
    that got slower and slower. Ask not to be napped."""
    global _activity
    from Foundation import NSProcessInfo

    user_initiated, latency_critical = 0x00EFFFFF, 0xFF00000000  # NSActivityUserInitiatedAllowingIdleSystemSleep / NSActivityLatencyCritical
    _activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
        user_initiated | latency_critical, "The floating control bar has to react instantly"
    )


def ask_name(title: str, message: str, suggestions: list[str], current: str = "") -> str | None:
    """A modal dialog with a text box that also offers `suggestions` (a drop-down you can type over). -> the text, or None if cancelled."""
    from AppKit import NSAlert, NSComboBox
    from Foundation import NSMakeRect

    a = NSAlert.alloc().init()
    a.setMessageText_(title)
    a.setInformativeText_(message)
    icon = app_icon()
    if icon is not None:
        a.setIcon_(icon)
    a.addButtonWithTitle_("Save")
    a.addButtonWithTitle_("Cancel")
    box = NSComboBox.alloc().initWithFrame_(NSMakeRect(0, 0, 260, 26))
    box.addItemsWithObjectValues_(list(suggestions))
    box.setCompletes_(True)
    box.setStringValue_(current)
    a.setAccessoryView_(box)
    a.window().setInitialFirstResponder_(box)
    if a.runModal() != 1000:
        return None
    return str(box.stringValue()).strip()
