"""The list of this recording's documents and screenshots, in two tabs."""

from Foundation import NSMakePoint, NSMakeRect

from .constants import POPUP_PAD
from .popup import Popup
from .preview import Preview
from .surfaces import screen_of


class DocsPopup(Popup):
    """The documents and screenshots list popup. Clicking a row shows its file in Quick Look."""

    kind = "docs"

    def __init__(self, bar):
        super().__init__(bar)
        self.tab = "docs"  # "docs" | "shots": the one you used last
        self.reveal = None  # the item just added: the list scrolls to it (a new screenshot is also marked)
        self.preview = Preview(self._preview_closed)
        self.pictures = {}  # row id -> its picture or file icon (x, y, w, h in the page), for the preview's zoom

    def build(self) -> None:
        self.surface = self.bar.popup_surface(self.kind)

    def reset_hit_state(self) -> None:
        self.rows = []
        self.pictures = {}
        self.hover = -2

    def toggle(self) -> None:
        self.close() if self.wanted else self.open()

    def open(self, tab: str | None = None, reveal: str | None = None) -> None:
        bar = self.bar
        if bar.hidden:
            bar.set_hidden(False, animate=False)
        if not self._anchor_to_button():
            return
        bar.tip.hide()
        bar.menu.close()
        bar.status.close()
        bar.notes.close()
        self.tab = tab or self.tab
        self.reveal = reveal
        self.wanted = True
        self.hover = -2
        self.render_list()
        bar.refresh()  # the list button stays lit while its list is open

    def close(self) -> None:
        if not self.wanted:
            return
        self.wanted = False
        self.reveal = None
        self.preview.close()
        self.hide()
        self.bar.refresh()

    def _anchor_to_button(self) -> bool:
        item = next((i for i in self.bar.items if i[0] == "doclist"), None)
        if item is None:
            return False
        self.anchor = {"top": item[2], "bottom": item[2] + item[4]}
        return True

    def follow(self) -> None:
        """The bar's buttons were measured again: the list button grows when its first number appears."""
        before = self.anchor
        if self.wanted and self._anchor_to_button() and self.anchor != before:
            self.render_list()

    def render_list(self) -> None:
        """The list never grows taller than the bar (its top edge stops level with the bar's top, or the screen's): past that it scrolls."""
        bar = self.bar
        f = bar.frame()
        v = screen_of(NSMakePoint(f.origin.x + f.size.width / 2, f.origin.y + f.size.height / 2)).visibleFrame()
        card_bottom = f.origin.y + f.size.height - self.anchor.get("bottom", 0)
        max_h = min(self.anchor.get("bottom", 420), v.origin.y + v.size.height - card_bottom - 2 * POPUP_PAD)
        data = bar.host.overlay_docs()
        if self.preview.key is not None and not self._listed(data, *self.preview.key):
            self.preview.close()  # its row is gone (the file was deleted)
        shown = self.preview.key[1] if self.preview.key and self.preview.key[0] == self.tab else None
        self.render({"kind": "docs", "side": bar.side, "maxH": max_h, "tab": self.tab, "reveal": self.reveal, "shown": shown, **data})

    @staticmethod
    def _listed(data: dict, tab: str, item_id: str) -> bool:
        return any(i["id"] == item_id for i in data.get(tab, []))

    def _preview_closed(self) -> None:
        if self.wanted:
            self.render_list()

    def _toggle_preview(self, item_id: str) -> None:
        key = (self.tab, item_id)
        if self.preview.key == key:
            self.preview.close()
            return
        path = self.bar.host.overlay_docs_file(*key)
        if path is not None:
            self.preview.show(key, path, self.bar.capturable, self._picture_on_screen(item_id))
            self.render_list()

    def _picture_on_screen(self, item_id: str):
        if item_id not in self.pictures:
            return None
        x, y, w, h = self.pictures[item_id]
        f = self.surface.panel.frame()  # (the page's y runs down from the panel's top, the screen's up)
        return NSMakeRect(f.origin.x + x, f.origin.y + f.size.height - (y + h), w, h)

    def position(self, x, w, h, f, top, bottom):
        return x, bottom - self.bar.pad  # the list's bottom edge lines up with its button's

    def hovering(self) -> bool:
        return self.hover >= 0

    def pointer(self) -> None:
        row = self.row_under_pointer(self.rows)
        if row != self.hover:
            self.hover = row
            self.set_hover_row(row)

    def on_message(self, msg) -> None:
        op = msg["op"]
        if op == "rects":
            self.rows = self.parse_rows(msg)
            self.pictures = {r["from"]["id"]: tuple(float(r["from"][k]) for k in "xywh") for r in msg.get("rows", []) if r.get("from")}
            if self.wanted:
                self.hover = -2  # the page was redrawn: light up what is under the pointer again
                self.pointer()
        elif op == "docs_tab":
            self.tab = "shots" if msg.get("id") == "shots" else "docs"
            self.reveal = None
            self.render_list()
        elif op == "docs_preview":
            self._toggle_preview(str(msg.get("id")))
        elif op in ("docs_delete", "docs_delete_shot"):
            self.bar.host.overlay_docs_action(op.removeprefix("docs_"), str(msg.get("id")))
            self.render_list()
        elif op in ("docs_add", "docs_shot"):
            self.bar.host.overlay_docs_action(op.removeprefix("docs_"))
        elif op == "docs_close":
            self.close()
        else:
            super().on_message(msg)
