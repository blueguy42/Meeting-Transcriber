"""Where the app's own files are: its resources (prompts, icons, the config template), which ship inside the package, and the
project folder when it runs from a source checkout."""

from importlib import resources
from pathlib import Path

# Inside the package, so an installed copy (a wheel, the app bundle) has them too. Read through importlib.resources; the
# package is always installed as plain files (never zipped), so the folder is a real path that can be globbed and copied.
RESOURCES = Path(str(resources.files("meeting_transcriber") / "resources"))


def _checkout() -> Path | None:
    """The repository folder when this code runs from a source checkout (src/meeting_transcriber/core/paths.py), else None."""
    root = Path(__file__).resolve().parents[3]
    return root if (root / "pyproject.toml").is_file() and (root / "src" / "meeting_transcriber").is_dir() else None


PROJECT_DIR = _checkout()  # only a developer's checkout has one; an installed copy needs nothing from it
