"""Thin wrapper around whiptail dialogs."""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import List, Optional, Sequence, Tuple


class Whiptail:
    """Each method returns None when the user cancels (ESC / Cancel)."""

    def __init__(self, title: str = "cm", colors: Optional[str] = None):
        """colors: NEWT_COLORS for whiptail; None keeps the environment's."""
        self.title = title
        self.env = None
        if colors:
            # slang only sends #rrggbb colors when it knows the terminal does 24-bit
            self.env = {**os.environ, "NEWT_COLORS": colors, "COLORTERM": "truecolor"}
        if not shutil.which("whiptail"):
            raise RuntimeError("whiptail not found (Debian/Ubuntu: apt install whiptail)")

    @staticmethod
    def size() -> Tuple[int, int]:
        sz = shutil.get_terminal_size((120, 40))
        return sz.lines, sz.columns

    def _run(self, *args: str) -> Tuple[int, str]:
        r = subprocess.run(["whiptail", *args], stderr=subprocess.PIPE, text=True,
                           env=self.env)
        return r.returncode, r.stderr

    def menu(self, title: str, text: str, items: Sequence[Tuple[str, str]],
             compact: bool = False) -> Optional[str]:
        h, cols = self.size()
        n = len(items)
        if compact:
            # roomy box with the text block centered in it
            lines = text.split("\n")
            tw = max(map(len, lines))
            width = min(cols - 4, max(80, tw + 24))
            pad = " " * max(0, (width - 4 - tw) // 2)
            text = "\n".join(pad + line if line else line for line in ["", *lines])
            height = min(h - 2, n + 9 + len(lines))
            rows = n
            items = [(tag, "    " + label) for tag, label in items]   # gap after the tag
        else:
            height, width, rows = h - 2, cols - 4, max(5, min(n, h - 10))
        flat = [x for pair in items for x in pair]
        rc, out = self._run("--title", title, "--menu", text,
                            str(height), str(width), str(rows), *flat)
        return out.strip() if rc == 0 and out.strip() else None

    def checklist(self, title: str, text: str,
                  items: Sequence[Tuple[str, str]]) -> Optional[List[str]]:
        h, cols = self.size()
        flat = [x for tag, label in items for x in (tag, label, "OFF")]
        rc, out = self._run("--title", title, "--separate-output", "--checklist", text,
                            str(h - 2), str(cols - 4), str(max(5, min(len(items), h - 10))),
                            *flat)
        return out.split() if rc == 0 else None

    def yesno(self, title: str, text: str) -> bool:
        h, cols = self.size()
        rc, _ = self._run("--title", title, "--yesno", text,
                          str(min(h - 2, text.count("\n") + 8)), str(cols - 4))
        return rc == 0

    def input(self, title: str, text: str, default: str = "") -> Optional[str]:
        h, cols = self.size()
        rc, out = self._run("--title", title, "--inputbox", text,
                            str(text.count("\n") + 8), str(cols - 4), default)
        return out if rc == 0 else None

    def message(self, text: str) -> None:
        h, cols = self.size()
        self._run("--title", self.title, "--msgbox", text,
                  str(min(h - 2, text.count("\n") + 8)), str(cols - 4))
