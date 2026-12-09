"""What the bar needs from the app: a few questions it asks and a few things it reports. The app's BarPresenter implements this."""

from pathlib import Path
from typing import Protocol


class BarHost(Protocol):
    def overlay_in_captures(self) -> bool:
        """Should the bar show up in screenshots and screen shares?"""

    def overlay_action(self, op: str) -> None:
        """A toolbar button was used: "toggle" | "shot" | "notes" | "docs_add" | "mute_mic" | "mute_system" | "pause" |
        "cancel_rec" | "perm" | "quit"."""

    def overlay_tip(self, tip_id: str) -> dict | None:
        """{"text", "hotkey"} for a tooltip, or None."""

    def overlay_menu(self) -> list:
        """The More menu: [{"id", "label", "hint"?, "sub"?: [{"id", "label", "checked"}]} | {"divider": True}]."""

    def overlay_menu_click(self, item_id: str) -> None: ...

    def overlay_status(self) -> dict:
        """The processing panel: {"jobs": [...], "canRecord": bool}."""

    def overlay_status_action(self, act: str, job_id: int | None, arg: str | None = None) -> None:
        """A button in the processing panel: "summary" | "folder" | "record" | "close" | "pause" | "resume" | "cancel" | "again" | "dismiss",
        or one in a finished meeting's speakers (arg is the speaker's label): "stopsound" (the panel or the tab on show went away) | "open" | "play" | "prev" | "next" | "pick" | "map" | "seek" | "order" | "more" | "through" | "list" | "rename" | "resummarize" | "namespeakers"
        (some carry a value after the label, separated by a tab)."""

    def overlay_docs(self) -> dict:
        """The list popup's two tabs: {"docs": [...], "shots": [...], "paused", "addKey", "shotKey"}."""

    def overlay_docs_action(self, act: str, item_id: str | None = None) -> None:
        """A button in the list: "delete" (a document) | "delete_shot" | "add" (documents) | "shot" (take a screenshot)."""

    def overlay_docs_file(self, tab: str, item_id: str) -> Path | None:
        """The file behind a row (tab: "docs" | "shots"), for the preview."""

    def overlay_notes_info(self) -> dict:
        """How the notes panel inserts the time: {"timeKey", "timeLabel"}."""

    def overlay_notes_save(self, text: str) -> str | None:
        """Everything typed so far; returns an error message, or None."""
