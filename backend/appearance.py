"""Desktop-wide preference, stored outside every study workspace."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, get_args

Mode = Literal["light", "dark", "system"]
FILE = Path(
    os.environ.get(
        "TRACKER_APPEARANCE_FILE",
        str(Path(__file__).resolve().parents[1] / ".desktop" / "appearance"),
    )
)


def read():
    try:
        mode = FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "dark"
    return mode if mode in get_args(Mode) else "dark"


def save(mode):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=FILE.parent, mode="w", encoding="utf-8", delete=False
    ) as temp:
        path = Path(temp.name)
        try:
            temp.write(f"{mode}\n")
            temp.close()
            path.replace(FILE)
        finally:
            path.unlink(missing_ok=True)
