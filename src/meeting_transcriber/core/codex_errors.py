"""Why a Codex run failed, in words for the user and the log.

Codex is run with `--json`: its own errors are `error` and `turn.failed` events, or a few `Error: ...` lines it prints before
the first event. Only those are read. Everything else on either stream can hold meeting content (the answer, a tool call),
so it must never reach an error message, a notification or the log.
"""

import json
import re

MAX_LINE = 300
_UNKNOWN = re.compile(r"unexpected argument '(--[\w-]+)'|unknown feature flag: ([\w-]+)|unknown configuration field [`']?([\w.-]+)", re.I)
TOO_OLD = "This Codex version does not work with the app (it does not know {option}). Update Codex and the app, then try again."
SIGN_IN = "Codex needs you to sign in again. Run `codex login` in a terminal, then try again."
NETWORK = "Codex could not reach OpenAI: check the internet connection, proxy or certificates, then try again."
# The failures that have a fix, in the order they are tried (the first that matches wins).
KNOWN = (
    (re.compile(r"error loading config\.toml|error finding codex home|model provider .{0,80} not found", re.I),
     "Codex could not read its own settings (config.toml). Run `codex` in a terminal to see what is wrong."),
    (re.compile(r"not (?:currently )?authori[sz]ed to use Codex|workspace_access_denied|invalid_workspace_selected|deactivated_workspace|must use one of workspace", re.I),
     "Your ChatGPT workspace does not allow Codex. Ask the workspace administrator, or sign in to another account with `codex login`."),
    (re.compile(r"To use Codex with your ChatGPT plan|usage.?not.?included", re.I), "Your ChatGPT plan does not include Codex."),
    (re.compile(r"not logged in|access token could not be refreshed|sign in again|token data is not available|401 Unauthorized|invalid_api_key|incorrect API key", re.I),
     SIGN_IN),
    (re.compile(r"model is not supported|model_not_found|model\b.{0,80}(?:not found|does not exist|not supported|do(?:es)? not have access)", re.I),
     "The Codex model chosen in Settings is not available to your account. Pick another one in Settings → Summaries."),
    (re.compile(r"reasoning\.effort|ReasoningEffortParam", re.I),
     "The chosen Codex model does not support your reasoning effort. Pick another model in Settings → Summaries."),
    (re.compile(r"hit your usage limit|out of credits|credit limit|spend cap|spend limit|quota exceeded|usage limit", re.I),
     "Your Codex usage limit has been reached. Try again after it resets."),
    (re.compile(r"at capacity|high demand|capacity (?:is )?unavailable|rate limit exceeded|last status: (?:429|5\d\d)|unexpected status (?:429|5\d\d)|server_is_overloaded", re.I),
     "Codex is busy (rate limited or overloaded). Try again in a few minutes."),
    (re.compile(r"input exceeds the maximum length|input_too_large|room in the model's context window|context_length_exceeded|context window exceeded", re.I),
     "This meeting is too long for Codex to take in one go."),
    (re.compile(r"content_filter|policy violation|cybersecurity risk|flagged", re.I),
     "OpenAI declined to answer for this meeting (content policy)."),
    (re.compile(r"blocked by Cloudflare", re.I), "OpenAI blocked the connection. This usually means the region or network is restricted."),
    (re.compile(r"connection failed|error sending request|stream disconnected before completion|connection refused|waiting for network|timed out|idle timeout|certificate|proxy", re.I),
     NETWORK),
    (re.compile(r"required MCP servers failed", re.I),
     "Codex could not start the part of the app that hands it your screenshots and documents. Rebuild or reinstall the app, then try again."),
)
_DETAIL = re.compile(r",? (?:url|cf-ray|request id|auth error(?: code)?): [^,)\s]+")
_LOG = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s+(?:TRACE|DEBUG|INFO|WARN|ERROR)\b")
_STARTUP = re.compile(r"^(?:Error\b|error:|Not inside a trusted|No prompt provided|Failed to )")


def reason(stdout: str | None, stderr: str | None) -> str:
    """Codex's own words about the failure ("" when it gave none): never the answer, never a log or echoed line."""
    failed, errors = "", []
    for line in (stdout or "").splitlines():
        try:
            event = json.loads(line)
            if event["type"] == "turn.failed":
                failed = str(event["error"]["message"])
            elif event["type"] == "error":
                errors.append(str(event["message"]))
        except (ValueError, KeyError, TypeError):
            continue
    start = [x.strip() for x in (stderr or "").splitlines() if not _LOG.match(x) and _STARTUP.match(x)]
    return failed or (errors[-1] if errors else "") or (start[0] if start else "")


def failure(returncode: int, stdout: str | None, stderr: str | None) -> str:
    """The reason to show for a run that exited with `returncode` or answered nothing."""
    text = reason(stdout, stderr)
    m = _UNKNOWN.search(text)
    if m:  # every option the app passes is fixed: one Codex does not know means the two do not match
        return TOO_OLD.format(option=next(g for g in m.groups() if g))
    text = _DETAIL.sub("", text).strip()
    for pattern, message in KNOWN:
        if pattern.search(text):
            return message
    if text.startswith("{"):  # (a rejected request can quote what was sent: give only the status)
        try:
            return f"OpenAI rejected the request (HTTP {int(json.loads(text)['status'])})."
        except (ValueError, TypeError, KeyError):
            return "OpenAI rejected the request."
    if text:
        return text.splitlines()[0][:MAX_LINE]
    if returncode == 0:
        return "Codex gave an empty answer."
    return f"Codex stopped (exit code {returncode}) without saying why."
