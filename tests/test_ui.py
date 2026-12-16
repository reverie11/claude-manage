import os
import signal
import stat
import threading

from claude_manage.ui import Whiptail


def test_resize_reopens_the_dialog(tmp_path, monkeypatch):
    """A resize while whiptail runs kills it and shows the dialog again, rebuilt."""
    exe = tmp_path / "whiptail"
    # 1st run: hangs until killed. 2nd run: answers with its first argument.
    exe.write_text(f'#!/bin/sh\nif [ ! -e {tmp_path}/ran ]; then touch {tmp_path}/ran; '
                   f'exec sleep 30; fi\nprintf %s "$1" >&2\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    ui = Whiptail()
    ui.SETTLE = 0.01
    builds = []

    def build():
        builds.append(len(builds))
        return [f"build{len(builds)}"]

    timer = threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGWINCH))
    timer.start()
    try:
        assert ui._show(build) == (0, "build2")
    finally:
        timer.cancel()
    assert builds == [0, 1]
    assert signal.getsignal(signal.SIGWINCH) in (signal.SIG_DFL, None)


def test_vim_keys():
    from claude_manage.ui import vim_keys
    assert vim_keys(b"j") == b"\x1b[B" and vim_keys(b"k") == b"\x1b[A"
    assert vim_keys(b"h") == b"\x1b[D" and vim_keys(b"l") == b"\x1b[C"
    assert vim_keys(b"gG") == b"\x1b[1~\x1b[4~"
    assert vim_keys(b"q") == b"\x1b"
    assert vim_keys(b"\x04\x15") == b"\x1b[6~\x1b[5~"     # Ctrl-D, Ctrl-U
    assert vim_keys(b" \r\t") == b" \r\t"                   # space, enter, tab as is
    assert vim_keys(b"\x1b[A") == b"\x1b[A"                 # arrow key untouched
    assert vim_keys(b"\x1bj") == b"\x1bj"                   # Alt-j untouched


def test_screen_switches_are_dropped_even_when_split():
    from claude_manage.ui import _NoScreenSwitch
    f = _NoScreenSwitch()
    assert f(b"a\x1b[?1049hb\x1b[?1049lc") == b"abc"
    assert f(b"x\x1b[?10") == b"x"          # maybe a switch: held back
    assert f(b"49ly") == b"y"               # it was one: dropped
    assert f(b"x\x1b[?10") == b"x"
    assert f(b"0h") == b"\x1b[?100h"        # it wasn't: passed on
    assert f(b"\x1b[1;1H") == b"\x1b[1;1H"  # other sequences untouched


def test_program_screen_filter():
    from claude_manage.ui import _ProgramScreen
    f = _ProgramScreen()
    assert f(b"\x1b[c\x1b[?1049hUI") == b"\x1b[c\x1b[0m\x1b[H\x1b[2JUI"  # entry -> clear
    assert f(b" more\x1b[?10") == b" more"                                 # partial switch held
    # claude's exit: its text is dropped, the sequences undoing its modes pass
    assert f(b"49l\x1b[<u\x1b[?2031l\x1b(B\x0f\x1b]0;\x07\r\nResume this session") == \
        b"\x1b[<u\x1b[?2031l\x1b(B\x0f\x1b]0;\x07"
    assert f(b" with:\r\nclaude --resume x\r\n\x1b[?20") == b""          # cut-off sequence waits
    assert f(b"04l") == b"\x1b[?2004l"

    g = _ProgramScreen()                                                      # an editor inside
    assert g(b"\x1b[?1049hA\x1b[?1049hVIM\x1b[?1049lB") == b"\x1b[0m\x1b[H\x1b[2JAVIMB"
    assert g(b"\x1b[?1049lgap\x1b[?25h\x1b[?1049hC") == b"\x1b[?25h\x1b[H\x1b[2JC"

    h = _ProgramScreen(start=b"<colors>")                                     # never full-screen
    assert h(b"\x1b[c") == b"\x1b[c"                                         # a query: not yet
    assert h(b"plain\x1b[?1049loutput") == b"<colors>\x1b[0m\x1b[H\x1b[2Jplainoutput"

    k = _ProgramScreen(start=b"<colors>")                                     # full-screen
    assert k(b"\x1b[?u\x1b[c") == b"\x1b[?u\x1b[c"                          # queries: not yet
    assert k(b"\x1b[?1049hUI") == b"<colors>\x1b[0m\x1b[H\x1b[2JUI"          # starts drawing
