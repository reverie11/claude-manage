"""Finding and stopping running Claude Code processes (Linux /proc)."""
from __future__ import annotations

import json
import os
import signal
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set


@dataclass(frozen=True)
class Proc:
    """A running Claude Code process, as recorded in ~/.claude/sessions/<pid>.json."""
    pid: int
    start: str              # start time from /proc/<pid>/stat, guards against pid reuse
    kind: str = "?"         # "interactive", "bg", ...
    tmux: Optional[str] = None

    def alive(self) -> bool:
        return proc_start(self.pid) == self.start

    def describe(self) -> str:
        if self.kind == "bg":
            return f"background session (pid {self.pid})"
        pane = f", tmux pane {self.tmux.split('.')[-1]}" if self.tmux else ""
        return f"{self.kind} session (pid {self.pid}{pane})"


def proc_start(pid: int) -> Optional[str]:
    """Process start time (clock ticks since boot), None if it's gone.

    A zombie (exited, not yet reaped by its parent) counts as gone.
    """
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] in ("Z", "X") else fields[19]
    except (OSError, IndexError):
        return None


def running(sessions_dir: Path) -> Dict[str, List[Proc]]:
    """{session id: [Proc]} for Claude Code processes that are still alive.

    The recorded start time must match too, so a pid reused by another
    program isn't mistaken for the session.
    """
    live: Dict[str, List[Proc]] = {}
    for f in sessions_dir.glob("*.json"):
        try:
            d = json.loads(f.read_text())
            pid = int(d["pid"])
            start = proc_start(pid)
            if start is None or str(d.get("procStart", start)) != start:
                continue
            live.setdefault(d["sessionId"], []).append(
                Proc(pid=pid, start=start, kind=d.get("kind", "?"), tmux=d.get("tmux")))
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return live


def ancestors(pid: Optional[int] = None) -> Set[int]:
    """This process and all its parents."""
    pids: Set[int] = set()
    pid = os.getpid() if pid is None else pid
    while pid > 1:
        pids.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return pids


def _signal(procs: List[Proc], sig: int) -> None:
    for p in procs:
        if p.alive():
            try:
                os.kill(p.pid, sig)
            except ProcessLookupError:
                pass


def terminate(procs: List[Proc], timeout: float = 10) -> List[Proc]:
    """SIGTERM the processes and wait up to timeout s. Returns those still alive."""
    _signal(procs, signal.SIGTERM)
    deadline = time.monotonic() + timeout
    while True:
        left = [p for p in procs if p.alive()]
        if not left or time.monotonic() >= deadline:
            return left
        time.sleep(0.2)


def kill(procs: List[Proc]) -> bool:
    """SIGKILL the processes. Returns True when all are gone."""
    _signal(procs, signal.SIGKILL)
    deadline = time.monotonic() + 2
    while any(p.alive() for p in procs) and time.monotonic() < deadline:
        time.sleep(0.1)
    return not any(p.alive() for p in procs)
