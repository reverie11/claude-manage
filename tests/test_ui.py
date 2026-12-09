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
