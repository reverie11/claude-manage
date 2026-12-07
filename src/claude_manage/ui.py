"""Thin wrapper around whiptail dialogs."""
from __future__ import annotations

import shutil
import subprocess
from typing import List, Optional, Sequence, Tuple


class Whiptail:
    """Each method returns None when the user cancels (ESC / Cancel)."""

    def __init__(self, title: str = "cc-sessions"):
        self.title = title
        if not shutil.which("whiptail"):
            raise RuntimeError("whiptail not found (Debian/Ubuntu: apt install whiptail)")

    @staticmethod
    def size() -> Tuple[int, int]:
        sz = shutil.get_terminal_size((120, 40))
        return sz.lines, sz.columns

    def _run(self, *args: str) -> Tuple[int, str]:
        r = subprocess.run(["whiptail", *args], stderr=subprocess.PIPE, text=True)
        return r.returncode, r.stderr

    def menu(self, title: str, text: str, items: Sequence[Tuple[str, str]],
             compact: bool = False) -> Optional[str]:
        h, cols = self.size()
        n = len(items)
        if compact:
            height, width, rows = min(h - 2, n + 9), min(cols - 4, 60), n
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
