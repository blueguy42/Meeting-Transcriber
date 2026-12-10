"""What passes between the app and its pages (web/), in one place: every message a page may post, and the shape of the
state the app sends each page. tests/test_ui_contract.py checks both against the pages' scripts, without a window: a
message a page posts must be listed here, and a field a page reads must be in the payload it reads it from.

Pages post {"op": <name>, ...} (web/shared/bridge.js); the app renders a page by sending it one payload."""

from typing import Literal, NotRequired, TypedDict

# ---- messages, by the surface whose page posts them (each Python handler checks against its own set)

BAR_ACTIONS = frozenset({"toggle", "shot", "notes", "docs_add", "mute_mic", "mute_system", "perm", "quit", "pause", "cancel_rec"})  # -> the app
BAR = BAR_ACTIONS | {"docs", "ready", "size", "drag", "hit", "tip_hide", "more", "status", "hide", "unhide"}  # web/overlay
POPUP = frozenset({"ready", "size", "rects"})  # every popup page (web/popup/page.js)
MENU = POPUP | {"menu_click"}
CTL = POPUP | {"ctl_pause", "ctl_cancel"}  # the pause / stop buttons that slide out of the bar while recording
DOCS = POPUP | {"docs_tab", "docs_preview", "docs_delete", "docs_delete_shot", "docs_add", "docs_shot", "docs_close"}
NOTES = POPUP | {"notes_resize", "notes_save", "notes_close"}

# the processing panel: "status_" + an action; the job ones carry the job's id (and, for JOB_ACTS, the state it was drawn in)
JOB_ACTS = ("pause", "resume", "cancel", "again")
STATUS_ACTS = frozenset({"summary", "folder", "record", "dismiss", *JOB_ACTS,
                         "play", "open", "prev", "next", "pick", "map", "seek", "order", "more", "through", "list", "stopsound",
                         "rename", "resummarize", "namespeakers"})
STATUS = POPUP | {"status_close"} | {"status_" + a for a in STATUS_ACTS}


# ---- payloads

JobStateName = Literal["queued", "active", "paused", "cancelled", "done", "failed"]


class StepChild(TypedDict):
    """A part of a step: a track being transcribed, the speakers, the model download."""
    key: str
    label: str
    state: str  # "todo" | "now" | "paused" | "done" | "cancelled"
    sub: str
    fraction: float


class Step(TypedDict):
    key: str  # "recorded" | "readdocs" | "transcribe" | "naming" | "summarize" | "save"
    label: str
    state: str
    sub: str
    children: list[StepChild]
    detail: NotRequired[str]  # what the summary will use besides the transcript


class Job(TypedDict):
    """One meeting in the job list (processing/jobs.py Tracker.snapshot)."""
    id: int
    folder: str
    name: str
    when: str
    state: JobStateName
    steps: list[Step]
    diarize: bool
    out: str | None
    error: str
    seen: bool
    finished: float
    mode: str  # "full" | "transcribe" | "summarize" | "name"
    paused_at: str | None
    note: str
    stopping: str  # "" | "pause" | "cancel"
    labels: tuple[str, str]
    audio: float | None
    bursts: dict | None
    documents: int
    part: str | None
    part_at: float | None
    since: float
    shown: float
    progress: float  # 0..1
    stage: str  # what the bar's ring says: "queued", "transcribing", "summarizing", "saving", "done"...


class SpeakerSample(TypedDict):
    start: float
    at: str
    clear: bool
    text: str


class SpeakerNow(TypedDict):
    text: str
    at: str
    clear: bool
    len: float


class OpenSpeaker(TypedDict):
    """The samples of the speaker whose row is open (app/speaker_controller.py)."""
    order: str  # "clear" | "time"
    pos: int
    count: int
    total: float
    before: int
    after: int
    lead: float
    tail: float
    through: bool
    listOpen: bool
    secs: float
    now: SpeakerNow
    samples: list[SpeakerSample]
    peaks: list[float] | None
    at: float | None


class SpeakerRow(TypedDict):
    label: str
    name: str | None
    by: str | None  # "user" | "claude"
    evidence: object
    lines: int
    count: int
    playing: bool
    paused: bool
    open: NotRequired[OpenSpeaker]
    at: NotRequired[str]


class StatusJob(Job):
    """A job as the processing panel gets it: a finished one also has its speakers."""
    speakers: NotRequired[list[SpeakerRow]]
    speakersStale: NotRequired[bool]
    speakersChecked: NotRequired[bool]
    canPlay: NotRequired[bool]
    canName: NotRequired[bool]


class StatusPayload(TypedDict):
    kind: Literal["status"]
    side: str
    maxH: float
    jobs: list[StatusJob]
    canRecord: bool


class BarJob(TypedDict):
    progress: float
    stage: str


class BarState(TypedDict):
    """What the app says the bar shows (app/bar_presenter.py state())."""
    recording: bool
    paused: bool
    elapsed: int
    micMuted: bool
    sysMuted: bool
    busy: int
    job: BarJob | None
    perm: bool
    restart: bool
    notesLines: int
    docsCount: int
    docsReady: int
    shotsCount: int


class BarPage(BarState):
    """BarState plus what the bar itself knows (bar/bar.py page_state())."""
    side: str
    hidden: bool
    menuOpen: bool
    notesOpen: bool
    docsOpen: bool


class DocItem(TypedDict):
    id: str
    name: str
    kind: str
    meta: str
    status: str
    pct: NotRequired[int]


class DocsPayload(TypedDict):
    kind: Literal["docs"]
    side: str
    maxH: float
    tab: str  # "docs" | "shots"
    reveal: object
    shown: object
    docs: list[DocItem]
    shots: list[DocItem]
    paused: bool
    addKey: str
    shotKey: str


class MenuItem(TypedDict, total=False):
    id: str
    label: str
    hint: str
    sub: list["MenuItem"]
    divider: bool
    checked: bool


class MenuPayload(TypedDict):
    kind: Literal["menu"]
    side: str
    items: list[MenuItem]
    fresh: bool


def keys(payload: type) -> frozenset[str]:
    """Every field a payload type may have (its own and those it inherits, required or not)."""
    return frozenset(payload.__required_keys__) | frozenset(payload.__optional_keys__)


def required(payload: type) -> frozenset[str]:
    return frozenset(payload.__required_keys__)
