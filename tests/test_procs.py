import os
import subprocess
import sys
import time

from claude_manage import procs
from claude_manage.procs import Proc, proc_start


def spawn(ignore_term=False):
    code = ("import signal,time\n"
            + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if ignore_term else "")
            + "print('ready', flush=True)\ntime.sleep(60)\n")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    p.stdout.readline()        # signal handler installed
    return p, Proc(pid=p.pid, start=proc_start(p.pid))


def test_running_checks_start_time(fake):
    me = os.getpid()
    fake.register("live", me, proc_start(me), tmux="1:@2.%7")
    fake.register("reused", me, "123")
    fake.register("dead", 2 ** 22 + 1, "1")
    live = procs.running(fake.root / "sessions")
    assert list(live) == ["live"]
    assert live["live"][0].describe() == "interactive session (pid %d, tmux pane %%7)" % me


def test_ancestors_contains_self_and_parent():
    a = procs.ancestors()
    assert os.getpid() in a and os.getppid() in a


def test_terminate_and_kill():
    polite, p1 = spawn()
    stubborn, p2 = spawn(ignore_term=True)
    try:
        t = time.monotonic()
        left = procs.terminate([p1, p2], timeout=1)
        assert left == [p2] and time.monotonic() - t < 3
        assert procs.kill(left)
        assert not p1.alive() and not p2.alive()
    finally:
        for p in (polite, stubborn):
            p.kill()
            p.wait()
