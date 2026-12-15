"""Thin wrapper around whiptail dialogs."""
from __future__ import annotations

import fcntl
import os
import pty
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time
import tty
from typing import Callable, List, Optional, Sequence, Tuple, TypeVar, Union

T = TypeVar("T")
Lazy = Union[T, Callable[[], T]]   # a value, or a function giving it for the current size


def _get(x: Lazy[T]) -> T:
    return x() if callable(x) else x


# vim keys -> the keys whiptail knows
_UP, _DOWN, _LEFT, _RIGHT = b"\x1b[A", b"\x1b[B", b"\x1b[D", b"\x1b[C"
_HOME, _END, _PGUP, _PGDN = b"\x1b[1~", b"\x1b[4~", b"\x1b[5~", b"\x1b[6~"
VIM_KEYS = {
    ord("j"): _DOWN, ord("k"): _UP, ord("h"): _LEFT, ord("l"): _RIGHT,
    ord("g"): _HOME, ord("G"): _END,
    ord("q"): b"\x1b",          # Esc: back, or out of the main menu
    0x04: _PGDN, 0x06: _PGDN,   # Ctrl-D, Ctrl-F
    0x15: _PGUP, 0x02: _PGUP,   # Ctrl-U, Ctrl-B
}


def vim_keys(data: bytes) -> bytes:
    """Translate vim keys in a read from the keyboard. A read that starts with
    ESC is an escape sequence (arrow key, ...) and passes unchanged."""
    if data.startswith(b"\x1b"):
        return data
    return b"".join(VIM_KEYS.get(c, bytes([c])) for c in data)


def _write_all(fd: int, data: bytes) -> None:
    while data:
        data = data[os.write(fd, data):]


class Whiptail:
    """Each method returns None when the user cancels (ESC / Cancel).

    whiptail sizes a dialog once, when it starts. When the terminal is resized
    while a dialog is open, the dialog is closed and shown again at the new
    size: text and items may be functions, called again for each showing.
    Lists and buttons also take vim keys; text input takes every key as typed.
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

    def _show(self, build: Callable[[], List[str]], vim: bool = True) -> Tuple[int, str]:
        """Run whiptail with build()'s arguments; on resize, rebuild and rerun.

        On a terminal, whiptail runs in a pty of its own, so its keys can be
        translated (vim: hjkl, g/G, Ctrl-D/U/F/B, q) and killing it on a resize
        can't leave the real terminal in whiptail's raw mode.
        """
        resized = False

        def on_winch(*_):
            nonlocal resized
            resized = True

        on_tty = sys.stdin.isatty() and sys.stdout.isatty()
        old = signal.signal(signal.SIGWINCH, on_winch)
        try:
            while True:
                resized = False
                args = ["whiptail", *build()]
                result = (self._in_pty(args, vim, lambda: resized) if on_tty
                          else self._direct(args, lambda: resized))
                if result is not None:
                    return result
                while resized:          # wait for the resizing to stop
                    resized = False
                    time.sleep(self.SETTLE)
        finally:
            signal.signal(signal.SIGWINCH, old)

    def _direct(self, args: List[str], resized: Callable[[], bool]) -> Optional[Tuple[int, str]]:
        """whiptail on our own stdin/stdout; None if killed for a resize."""
        p = subprocess.Popen(args, stderr=subprocess.PIPE, text=True, env=self.env)
        while True:
            try:
                _, err = p.communicate(timeout=0.05)
                return p.returncode, err
            except subprocess.TimeoutExpired:
                if resized():
                    p.terminate()
                    p.communicate()
                    return None

    def _in_pty(self, args: List[str], vim: bool,
                resized: Callable[[], bool]) -> Optional[Tuple[int, str]]:
        """whiptail in a pty of its own, with its screen passed through to ours
        and our keys passed (translated) to it; None if killed for a resize.
        Ctrl-C raises KeyboardInterrupt."""
        stdin, stdout = sys.stdin.fileno(), sys.stdout.fileno()
        master, slave = pty.openpty()
        winsize = fcntl.ioctl(stdout, termios.TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0))
        fcntl.ioctl(slave, termios.TIOCSWINSZ, winsize)

        def own_terminal():   # in the child: the pty is its controlling terminal
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        sys.stdout.flush()
        p = subprocess.Popen(args, stdin=slave, stdout=slave, stderr=subprocess.PIPE,
                             env=self.env, preexec_fn=own_terminal)
        os.close(slave)
        saved = termios.tcgetattr(stdin)
        tty.setraw(stdin)
        try:
            while True:
                if resized():
                    p.kill()
                    p.wait()
                    return None
                ready, _, _ = select.select([stdin, master], [], [], 0.05)
                if master in ready:
                    try:
                        data = os.read(master, 65536)
                    except OSError:   # EIO: whiptail is gone and its output read
                        data = b""
                    if not data:
                        break
                    _write_all(stdout, data)
                if stdin in ready:
                    keys = os.read(stdin, 1024)
                    if b"\x03" in keys:   # Ctrl-C
                        p.kill()
                        p.wait()
                        raise KeyboardInterrupt
                    _write_all(master, vim_keys(keys) if vim else keys)
        finally:
            termios.tcsetattr(stdin, termios.TCSADRAIN, saved)
            os.close(master)
        p.wait()
        return p.returncode, p.stderr.read().decode(errors="replace")

    def menu(self, title: str, text: Lazy[str], items: Lazy[Sequence[Tuple[str, str]]],
             compact: bool = False, notags: bool = False) -> Optional[str]:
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
            hide = ["--notags"] if compact or notags else []   # labels only
            return ["--title", title, *hide, "--menu", txt,
                    str(height), str(width), str(rows), *flat]
        rc, out = self._show(build)
        return out.strip() if rc == 0 and out.strip() else None

    def checklist(self, title: str, text: Lazy[str],
                  items: Lazy[Sequence[Tuple[str, str]]]) -> Optional[List[str]]:
        def build() -> List[str]:
            h, cols = self.size()
            its = list(_get(items))
            flat = [x for tag, label in its for x in (tag, label, "OFF")]
            return ["--title", title, "--notags", "--separate-output", "--checklist", _get(text),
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
        rc, out = self._show(build, vim=False)   # typed text: no key translation
        return out if rc == 0 else None

    def message(self, text: str) -> None:
        def build() -> List[str]:
            h, cols = self.size()
            return ["--title", self.title, "--msgbox", text,
                    str(min(h - 2, text.count("\n") + 8)), str(cols - 4)]
        self._show(build)
