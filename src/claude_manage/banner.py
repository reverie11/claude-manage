"""The figlet banner shown above the main menu."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Iterable, Optional

BUNDLED = Path(__file__).parent / "fonts"


def resolve_font(name: str, dirs: Iterable[Path] = ()) -> str:
    """A font path or name for `figlet -f`.

    Looks for NAME.flf in each of dirs, then in the fonts bundled with
    claude-manage; otherwise returns the name for figlet to find in its own
    font directory. A path to a .flf file is used as is.
    """
    p = Path(name).expanduser()
    if p.is_file():
        return str(p)
    for d in (*dirs, BUNDLED):
        f = Path(d) / f"{name}.flf"
        if f.is_file():
            return str(f)
    return name


def render(text: str, font: str) -> Optional[str]:
    """figlet's rendering of text, or None if figlet or the font is missing."""
    figlet = shutil.which("figlet")
    if not figlet:
        return None
    try:
        r = subprocess.run([figlet, "-w", "1000", "-f", font], input=text,
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    lines = [line.rstrip() for line in r.stdout.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return "\n".join(lines) or None
