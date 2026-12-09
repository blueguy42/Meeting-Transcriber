"""The packages of the app form layers: each may import only from layers below it, so there is no cycle and the lower
parts (file writes, settings, transcription) can be used and tested without the user interface. Every import counts,
also one inside a function. Read from the source with `ast`: nothing is imported or run."""

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "meeting_transcriber"

# Lowest first. A package may import from a lower rank only: two packages of the same rank are independent of each other.
RANK = {
    "core": 0,            # safe file writes, job control and progress, errors, WAV loading, the app's own paths
    "platforms": 1,       # what differs per operating system, behind one interface
    "settings": 2,        # the settings, their rules, config.toml (no window: that is the app's)
    "desktop": 3,         # macOS services: notifications, permissions, hotkeys
    "meetings": 3,        # a meeting folder and what is in it
    "transcription": 4,
    "recording": 4,
    "summary": 5,
    "processing": 6,      # the whole pipeline and the job list
    "web": 7,             # the pages the windows show
    "log": 7,
    "bar": 8,             # the floating bar and its popups
    "app": 9,             # puts everything together
    "cli": 9,
    "integrations": 9,
    "__main__": 10,
    "__init__": 10,
}


def _package_of(path: Path) -> str:
    rel = path.relative_to(PACKAGE)
    return rel.parts[0] if len(rel.parts) > 1 else rel.stem


def _imports(path: Path):
    """(line, imported package) for every import of meeting_transcriber in the file."""
    module = ".".join(path.relative_to(PACKAGE.parent).with_suffix("").parts)
    here = module.split(".")[:-1] if path.name != "__init__.py" else module.split(".")[:-1]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level:
            base = here[: len(here) - node.level + 1]
            targets = [".".join(base + node.module.split("."))] if node.module else [".".join(base + [a.name]) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            targets = [node.module or ""]
        elif isinstance(node, ast.Import):
            targets = [a.name for a in node.names]
        else:
            continue
        for t in targets:
            parts = t.split(".")
            if parts[0] == "meeting_transcriber" and len(parts) > 1:
                yield node.lineno, parts[1]


class Layers(unittest.TestCase):
    def test_every_package_has_a_layer(self):
        found = {_package_of(p) for p in PACKAGE.rglob("*.py")}
        self.assertEqual(found - set(RANK), set(), "a new package or top-level module needs a place in RANK")

    def test_imports_only_go_down(self):
        wrong = []
        for path in sorted(PACKAGE.rglob("*.py")):
            src = _package_of(path)
            for line, dst in _imports(path):
                if dst != src and RANK[dst] >= RANK[src]:
                    wrong.append(f"{path.relative_to(PACKAGE)}:{line} ({src}, layer {RANK[src]}) imports {dst} (layer {RANK[dst]})")
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))

    def test_core_uses_nothing_of_the_app(self):
        used = {dst for p in (PACKAGE / "core").rglob("*.py") for _, dst in _imports(p) if dst != "core"}
        self.assertEqual(used, set())


if __name__ == "__main__":
    unittest.main()
