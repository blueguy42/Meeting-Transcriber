"""Why a Claude Code run failed, in words for the user and the log.

Claude Code prints its answer on stdout, and the answer is meeting content (a summary, speaker names): it must not end up in
an error message, a notification or the log. Its own errors go to stderr, except a few one-line ones (a sign-in problem)
that it prints on stdout instead; only such a single short line is taken from there.
"""

import re

# The options the app relies on; a Claude Code that does not know one of them is older than the app.
NEEDED_OPTIONS = ("--tools", "--strict-mcp-config", "--setting-sources", "--allowedTools", "--no-session-persistence",
                  "--input-format", "--output-format")
_UNKNOWN = re.compile(r"unknown option '?(--[\w-]+)'?", re.I)
MAX_LINE = 300
# Claude Code's sign-in complaints ("Failed to authenticate: this login reached its time limit...", "Invalid API key · Please run /login").
_SIGN_IN = re.compile(r"failed to authenticate|invalid api key|please run /login|claude auth login|not logged in", re.I)
SIGN_IN = "Claude Code needs you to sign in again. Run `claude auth login` in a terminal, then try again."
TOO_OLD = "Claude Code is too old for this app (it does not know {option}). Update Claude Code, then try again."


def failure(returncode: int, stdout: str | None, stderr: str | None) -> str:
    """The reason to show for a run that exited with `returncode` or answered nothing."""
    err = (stderr or "").strip()
    if not err:
        out = (stdout or "").strip()
        err = out if out and "\n" not in out and len(out) <= MAX_LINE else ""
    m = _UNKNOWN.search(err)
    if m and m.group(1) in NEEDED_OPTIONS:
        return TOO_OLD.format(option=m.group(1))
    if _SIGN_IN.search(err):
        return SIGN_IN
    if err:
        return err.splitlines()[-1][:MAX_LINE] if len(err) > MAX_LINE else err
    if returncode == 0:
        return "Claude Code gave an empty answer."
    return f"Claude Code stopped (exit code {returncode}) without saying why."
