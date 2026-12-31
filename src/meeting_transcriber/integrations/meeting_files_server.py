"""The only files Codex can open while it summarizes: one meeting's screenshots and the text read from its documents.

Codex has no way to limit its own file reading to a folder, so the app switches its file tools off and hands it these two
instead. Started by Codex for a single run as `python -I -B meeting_files_server.py <meeting folder>`. This process is not
sandboxed: `_inside` is what keeps a name in a meeting from reaching anything else.
"""

import sys
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer


def _inside(meeting: Path, sub: str, name: str) -> Path:
    folder = meeting / sub
    path = (folder / Path(name).name).resolve()
    if path.parent != folder or not path.is_file():
        raise ValueError(f"no such file: {Path(name).name}")
    return path


def server(meeting: Path) -> MCPServer:
    meeting = meeting.resolve()
    mcp = MCPServer("meeting")

    @mcp.tool()
    def view_screenshot(name: str) -> Image:
        """Look at a screenshot of this meeting, by file name, e.g. shot_00754.jpg."""
        return Image(path=str(_inside(meeting, "shots", name)))

    @mcp.tool()
    def read_document(name: str) -> str:
        """Read the text of a document added to this meeting, by file name, e.g. agenda.pdf.txt."""
        return _inside(meeting, "documents/extracted", name).read_text(encoding="utf-8")

    return mcp


if __name__ == "__main__":
    server(Path(sys.argv[1])).run()
