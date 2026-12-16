"""Thin wrapper around whiptail dialogs."""
from __future__ import annotations

import fcntl
import os
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time
import tty
from typing import Callable, List, Mapping, Optional, Sequence, Tuple, TypeVar, Union

from .claude_theme import RESET_TERMINAL_COLORS, set_terminal_colors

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


ALT_ON, ALT_OFF = b"\x1b[?1049h", b"\x1b[?1049l"   # alternate screen


_SWITCH = re.compile(re.escape(ALT_ON) + b"|" + re.escape(ALT_OFF))


def _cut_partial_switch(data: bytes) -> Tuple[bytes, bytes]:
    """(data, tail): tail is a switch's start at the end of data, which the
    next read will complete (or show not to be one)."""
    i = data.rfind(b"\x1b")
    if i >= 0 and len(data) - i < len(ALT_ON) and \
            (ALT_ON.startswith(data[i:]) or ALT_OFF.startswith(data[i:])):
        return data[:i], data[i:]
    return data, b""


class _NoScreenSwitch:
    """Drops whiptail's alternate-screen switches from its output, so cm keeps
    one alternate screen for all its dialogs."""

    def __init__(self) -> None:
        self.tail = b""

    def __call__(self, data: bytes) -> bytes:
        data, self.tail = _cut_partial_switch(self.tail + data)
        return _SWITCH.sub(b"", data)


# A whole escape sequence: CSI, OSC / DCS / APC / PM / SOS strings, or ESC + chars.
_ESCAPE = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]"
                     rb"|\x1b[\]P_^X][^\x07\x1b]*(?:\x07|\x1b\\)"
                     rb"|\x1b[ -/]+[0-~]"        # with intermediates: ESC ( B, ESC # 8
                     rb"|\x1b[\x30-\x4f\x51-\x57\x59\x5a\x5c\x60-\x7e]")   # not [ ] P X ^ _
_CONTROLS = re.compile(rb"[\x00-\x06\x0e-\x1a\x1c-\x1f]")   # not \b \t \n \v \f \r
_KEPT_OUTSIDE = re.compile(_ESCAPE.pattern + b"|" + _CONTROLS.pattern)   # in order


class _ProgramScreen:
    """Output filter for a program on cm's screen.

    Its alternate-screen switches are dropped; entering becomes a clear, as
    entering the alternate screen clears it. Once it has left its alternate
    screen, what it prints would go to the shell's screen, so its text is
    dropped (claude's "Resume this session with...", printed most of a second
    before it exits) but its escape sequences still go through: they undo the
    terminal modes it set (keyboard protocol, theme reports, bracketed paste,
    ...). Nested switches (an editor run from it) are counted, so only the
    outermost leave counts.
    """

    def __init__(self, start: bytes = b"") -> None:
        self.tail = b""
        self.depth = 0
        self.entered = False
        # written when it starts drawing (enters its alternate screen, or
        # shows text without one), not with its first output: that's
        # terminal queries, most of a second before it draws
        self.start = start + b"\x1b[0m\x1b[H\x1b[2J"
        self.started = False

    def _starting(self) -> bytes:
        if self.started:
            return b""
        self.started = True
        return self.start

    def _outside(self, data: bytes) -> bytes:
        """Only the escape sequences (and odd control chars) of data."""
        return b"".join(m.group() for m in _KEPT_OUTSIDE.finditer(data))

    def __call__(self, data: bytes) -> bytes:
        data, self.tail = _cut_partial_switch(self.tail + data)
        if self.entered and self.depth == 0 and not self.tail:
            # an escape sequence cut off at the end: wait for the rest
            i = data.rfind(b"\x1b")
            if i >= 0 and not _ESCAPE.match(data, i) and len(data) - i < 512:
                data, self.tail = data[:i], data[i:]
        out = []
        pos = 0
        for m in [*_SWITCH.finditer(data), None]:
            part = data[pos:m.start() if m else len(data)]
            if self.entered and self.depth == 0:
                part = self._outside(part)
            elif not self.started and _KEPT_OUTSIDE.sub(b"", part).strip():
                out.append(self._starting())   # text without an alternate screen
            out.append(part)
            if m is None:
                break
            pos = m.end()
            if m.group() == ALT_ON:
                self.depth += 1
                if self.depth == 1:
                    self.entered = True
                    out.append(self._starting() or b"\x1b[H\x1b[2J")
            else:
                self.depth = max(0, self.depth - 1)
        return b"".join(out)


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

    def __init__(self, title: str = "cm", colors: Optional[str] = None,
                 screen_colors: Optional[Tuple[str, str]] = None):
        """colors: NEWT_COLORS for whiptail; None keeps the environment's.
        screen_colors: (fg, bg) the terminal's own colors are set to while
        cm's screen is up, so whatever whiptail leaves in "default" colors
        (the line it clears on exit, the screen before it draws) matches."""
        self.title = title
        self.on_screen = False   # in cm's alternate screen
        self.screen_colors = screen_colors
        self.pending = b""       # goes out with the next dialog's first output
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

    # ---- cm's screen ----------------------------------------------------
    # On a terminal, everything cm shows, dialogs and claude alike, shares one
    # alternate screen: entered with the first dialog, left only at the end
    # (close). Their own switches to and from the alternate screen are dropped,
    # so the shell's screen never flashes up in between, and nothing they
    # print (like claude's "Resume this session with..." on exit, printed
    # most of a second before it exits) lands on the shell's screen.

    def _tty_write(self, text: str) -> None:
        if sys.stdout.isatty():
            sys.stdout.write(text)
            sys.stdout.flush()

    def _screen_colors(self) -> str:
        return set_terminal_colors(*self.screen_colors) if self.screen_colors else ""

    def _enter_screen(self) -> None:
        if not self.on_screen:
            self.on_screen = True
            self._tty_write(ALT_ON.decode() + self._screen_colors())

    def run_program(self, args: List[str], cwd: str, before: str = "", after: str = "",
                    preexec_fn: Optional[Callable[[], None]] = None,
                    env: Optional[Mapping[str, str]] = None) -> int:
        """Run a full-screen program (claude) on cm's screen; its exit status.

        It reads the keyboard directly; only its output goes through a pty of
        ours (see _ProgramScreen). `before` (e.g. terminal colors) and a clear
        go out when it starts drawing, `after` once it's done.
        """
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return subprocess.run(args, cwd=cwd, preexec_fn=preexec_fn, env=env).returncode
        stdout = sys.stdout.fileno()
        self._enter_screen()
        master, slave = pty.openpty()
        tty.setraw(slave)   # its output reaches the terminal byte for byte

        def copy_size() -> None:
            size = fcntl.ioctl(stdout, termios.TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0))
            fcntl.ioctl(master, termios.TIOCSWINSZ, size)

        resized = False

        def on_winch(*_):
            nonlocal resized
            resized = True

        copy_size()
        old = signal.signal(signal.SIGWINCH, on_winch)
        if not before and self.screen_colors:
            before = RESET_TERMINAL_COLORS   # its own colors are the terminal's
        # `before` and a clear go out when it starts drawing: the menu stays
        # up until then, instead of an empty screen in its colors
        screen_filter = _ProgramScreen(start=before.encode())
        try:
            p = subprocess.Popen(args, cwd=cwd, stdout=slave, stderr=slave,
                                 preexec_fn=preexec_fn, env=env)
            os.close(slave)
            slave = -1
            while True:
                if resized:   # it got the terminal's SIGWINCH, maybe before the pty's size
                    resized = False
                    copy_size()
                    p.send_signal(signal.SIGWINCH)
                exited = p.poll() is not None
                ready, _, _ = select.select([master], [], [], 0.02 if exited else 0.05)
                if master in ready:
                    try:
                        data = os.read(master, 65536)
                    except OSError:   # EIO: no one has the pty open any more
                        data = b""
                    if data:
                        _write_all(stdout, screen_filter(data))
                        continue
                    break
                if exited:   # and nothing more to read (a child of it may hold the pty)
                    break
            return p.wait()
        finally:
            signal.signal(signal.SIGWINCH, old)
            if slave >= 0:
                os.close(slave)
            os.close(master)
            if screen_filter.started:   # so `before` went out
                # its last frame stays up in its colors until the next dialog
                # draws; the colors change back with that, not before
                self.pending = ("\x1b[0m" + after + self._screen_colors()).encode()

    def close(self) -> None:
        """Leave cm's screen for good: the terminal's own colors back."""
        if self.on_screen:
            self.on_screen = False
            reset = RESET_TERMINAL_COLORS if self.screen_colors else ""
            self._tty_write(self.pending.decode() + reset + ALT_OFF.decode())
            self.pending = b""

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
        self._enter_screen()
        screen_filter = _NoScreenSwitch()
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
                    _write_all(stdout, self.pending + screen_filter(data))
                    self.pending = b""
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
