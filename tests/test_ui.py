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
