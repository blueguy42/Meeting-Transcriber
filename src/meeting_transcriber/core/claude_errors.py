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
TOO_OLD = "Claude Code is too old for this app (it does not know {option}). Update Claude Code, then try again."
SIGN_IN = "Claude Code needs you to sign in again. Run `claude auth login` in a terminal, then try again."
# What Claude Code says for the failures that have a fix, in the order they are tried (the first that matches wins).
KNOWN = (
    (re.compile(r"disabled (?:this )?organi[sz]ation|organi[sz]ation (?:has )?disabled|organi[sz]ation (?:does not|doesn't) allow|managed settings don't allow", re.I),
     "Your organization does not allow this Claude Code sign-in or API key. If ANTHROPIC_API_KEY is set, remove it and sign in with `claude auth login`."),
    (re.compile(r"failed to authenticate|invalid api key|please run /login|claude auth login|not logged in|login expired|session has expired", re.I), SIGN_IN),
    (re.compile(r"issue with the selected model|not a recognized model|model\b.{0,80}\bnot found|unrecognized_model", re.I),
     "The Claude model chosen in Settings is not available to your account. Pick another one in Settings → Summaries."),
    (re.compile(r"hit your .{0,30}limit|usage limit|spend limit|credit balance|usage credits required", re.I),
     "Your Claude usage limit has been reached. Try again after it resets."),
    (re.compile(r"\b429\b|\b529\b|overloaded|rate.?limit|limiting requests|at capacity", re.I),
     "Claude is busy (rate limited or overloaded). Try again in a few minutes."),
    (re.compile(r"unable to connect|connection refused|econnrefused|enotfound|no response from api|timed out|certificate|proxy", re.I),
     "Claude Code could not reach Anthropic: check the internet connection, proxy or certificates, then try again."),
    (re.compile(r"prompt is too long|request too large|context length", re.I),
     "This meeting is too long for Claude to take in one go."),
)
# Lines that are noise next to the reason: Claude Code's own debug tags and its warnings.
_NOISE = re.compile(r"^\s*(?:\[[\w-]+:[\w-]+\]|warn(?:ing)?\b)", re.I)
_REASON = re.compile(r"error|fail|cannot|can't|unable|invalid|denied|not found|refused", re.I)


def failure(returncode: int, stdout: str | None, stderr: str | None) -> str:
    """The reason to show for a run that exited with `returncode` or answered nothing."""
    err = (stderr or "").strip()
    out = (stdout or "").strip()
    out = out if out and "\n" not in out and len(out) <= MAX_LINE else ""  # (an answer is meeting content: only a one-line error is taken)
    m = _UNKNOWN.search(err or out)
    if m and m.group(1) in NEEDED_OPTIONS:
        return TOO_OLD.format(option=m.group(1))
    for pattern, message in KNOWN:
        if pattern.search(out) or pattern.search(err):
            return message
    lines = [x.strip() for x in err.splitlines() if x.strip() and not _NOISE.match(x)]
    if lines:
        line = next((x for x in reversed(lines) if _REASON.search(x)), lines[-1])
        return line[:MAX_LINE]
    if out:
        return out
    if returncode == 0:
        return "Claude Code gave an empty answer."
    return f"Claude Code stopped (exit code {returncode}) without saying why."
