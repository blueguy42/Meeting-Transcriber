"""The app's own exceptions.

They derive from RuntimeError on purpose: the pipeline and the controllers already catch RuntimeError and show its message
to the user, so the new, more specific errors are handled exactly as before while callers that care can tell them apart.
"""

import sys


class AppError(RuntimeError):
    """Something the user should be told about in plain words (the message is meant for them)."""


class PlatformNotSupportedError(AppError):
    """A capability the app needs is not implemented on this operating system yet (see platforms/)."""

    def __init__(self, capability: str, platform: str | None = None):
        self.capability = capability
        self.platform = platform or sys.platform
        super().__init__(f"{capability} is not available on this system ({self.platform}) yet.")


class HelperError(AppError):
    """The native helper that records system audio could not be started or broke its protocol."""
