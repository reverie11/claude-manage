"""Thin wrapper around whiptail dialogs."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import termios
import time
from typing import Callable, List, Optional, Sequence, Tuple, TypeVar, Union

T = TypeVar("T")
Lazy = Union[T, Callable[[], T]]   # a value, or a function giving it for the current size


def _get(x: Lazy[T]) -> T:
    return x() if callable(x) else x


class Whiptail:
    """Each method returns None when the user cancels (ESC / Cancel).

    whiptail sizes a dialog once, when it starts. When the terminal is resized
    while a dialog is open, the dialog is closed and shown again at the new
    size: text and items may be functions, called again for each showing.
    """

    SETTLE = 0.15   # seconds without resize events before redrawing
    PAD = 2         # spaces left and right of each main-menu label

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
        return self._show(lambda: list(args))

    def _show(self, build: Callable[[], List[str]]) -> Tuple[int, str]:
        """Run whiptail with build()'s arguments; on resize, rebuild and rerun."""
        resized = False

        def on_winch(*_):
            nonlocal resized
            resized = True

        tty = sys.stdin.fileno() if sys.stdin.isatty() else None
        saved = termios.tcgetattr(tty) if tty is not None else None
        old = signal.signal(signal.SIGWINCH, on_winch)
        try:
            while True:
                resized = False
                p = subprocess.Popen(["whiptail", *build()], stderr=subprocess.PIPE,
                                     text=True, env=self.env)
                while True:
                    try:
                        _, err = p.communicate(timeout=0.05)
                        return p.returncode, err
                    except subprocess.TimeoutExpired:
                        if resized:
                            break
                p.terminate()
                p.communicate()
                if saved is not None:   # whiptail had no chance to restore the tty
                    termios.tcsetattr(tty, termios.TCSADRAIN, saved)
                while resized:          # wait for the resizing to stop
                    resized = False
                    time.sleep(self.SETTLE)
        finally:
            signal.signal(signal.SIGWINCH, old)

    def menu(self, title: str, text: Lazy[str], items: Lazy[Sequence[Tuple[str, str]]],
             compact: bool = False) -> Optional[str]:
        def build() -> List[str]:
            h, cols = self.size()
            txt, its = _get(text), list(_get(items))
            n = len(its)
            if compact:
                # roomy box with the text block centered in it
                lines = txt.split("\n")
                tw = max(map(len, lines))
                width = min(cols - 4, max(80, tw + 24))
                pad = " " * max(0, (width - 4 - tw) // 2)
                txt = "\n".join(pad + line if line else line for line in ["", *lines])
                height = min(h - 2, n + 9 + len(lines))
                rows = n
                # labels padded to one width, so the highlight bar has room around the text
                lw = max(len(label) for _, label in its)
                its = [(tag, f"{' ' * self.PAD}{label:<{lw}}{' ' * self.PAD}") for tag, label in its]
            else:
                height, width, rows = h - 2, cols - 4, max(5, min(n, h - 10))
            flat = [x for pair in its for x in pair]
            notags = ["--notags"] if compact else []   # labels only
            return ["--title", title, *notags, "--menu", txt,
                    str(height), str(width), str(rows), *flat]
        rc, out = self._show(build)
        return out.strip() if rc == 0 and out.strip() else None

    def checklist(self, title: str, text: Lazy[str],
                  items: Lazy[Sequence[Tuple[str, str]]]) -> Optional[List[str]]:
        def build() -> List[str]:
            h, cols = self.size()
            its = list(_get(items))
            flat = [x for tag, label in its for x in (tag, label, "OFF")]
            return ["--title", title, "--separate-output", "--checklist", _get(text),
                    str(h - 2), str(cols - 4), str(max(5, min(len(its), h - 10))), *flat]
        rc, out = self._show(build)
        return out.split() if rc == 0 else None

    def yesno(self, title: str, text: str) -> bool:
        def build() -> List[str]:
            h, cols = self.size()
            return ["--title", title, "--yesno", text,
                    str(min(h - 2, text.count("\n") + 8)), str(cols - 4)]
        rc, _ = self._show(build)
        return rc == 0

    def input(self, title: str, text: str, default: str = "") -> Optional[str]:
        def build() -> List[str]:
            h, cols = self.size()
            return ["--title", title, "--inputbox", text,
                    str(text.count("\n") + 8), str(cols - 4), default]
        rc, out = self._show(build)
        return out if rc == 0 else None

    def message(self, text: str) -> None:
        def build() -> List[str]:
            h, cols = self.size()
            return ["--title", self.title, "--msgbox", text,
                    str(min(h - 2, text.count("\n") + 8)), str(cols - 4)]
        self._show(build)
