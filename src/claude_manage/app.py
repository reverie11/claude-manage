"""The interactive menu: new, resume, rename and delete sessions."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import procs
from .store import ClaudeHome, Session, human, short


class App:
    def __init__(self, home: ClaudeHome, ui, dry_run: bool = False,
                 start_dir: Optional[str] = None, term_timeout: float = 10,
                 banner: Optional[str] = None):
        self.home = home
        self.banner = banner
        self.ui = ui
        self.dry = dry_run
        self.start_dir = start_dir or os.getcwd()
        self.term_timeout = term_timeout

    # ---- main loop ---------------------------------------------------
    def run(self) -> None:
        actions: Dict[str, Callable[[List[Session]], None]] = {
            "new": self.new, "resume": self.resume,
            "delete": self.delete, "rename": self.rename,
        }
        items = [
            ("new", "New session"),
            ("resume", "Resume a session"),
            ("delete", "Delete sessions"),
            ("rename", "Rename a session"),
            ("quit", "Quit"),
        ]
        while True:
            sessions = self.home.sessions()
            title = f"Claude Code sessions ({len(sessions)})" + (" [dry run]" if self.dry else "")
            choice = self.ui.menu(title, lambda: self.with_banner("What do you want to do?", len(items)),
                                  items, compact=True)
            if choice in (None, "quit"):
                return
            if not sessions and choice != "new":
                self.ui.message("No sessions yet.")
                continue
            actions[choice](sessions)

    # ---- helpers -----------------------------------------------------
    def with_banner(self, text: str, n_items: int) -> str:
        """text under the banner, if the banner fits the terminal."""
        if not self.banner:
            return text
        rows, cols = self.ui.size()
        lines = self.banner.split("\n")
        # menu box: borders, text, blank line, items, buttons
        bw = max(map(len, lines))
        if bw + 8 > cols or len(lines) + n_items + 13 > rows:
            return text
        return f"{self.banner}\n\n{text.center(bw).rstrip()}"

    def labels(self, sessions: Sequence[Session]) -> List[Tuple[str, str]]:
        """One line per session: [RUN] name  |  date size project."""
        _, cols = self.ui.size()
        width = max(60, cols - 14)
        out = []
        for i, s in enumerate(sessions, 1):
            tag = "RUN " if s.live else ""
            meta = f"{s.date}  {human(s.size):>5}  {s.project}"
            room = max(10, width - len(meta) - len(tag) - 4)
            name = s.title if len(s.title) <= room else s.title[:room - 1] + "…"
            out.append((str(i), f"{tag}{name}  |  {meta}"))
        return out

    def pick(self, sessions: List[Session], title: str, verb: str) -> Optional[Session]:
        tag = self.ui.menu(title, f"ENTER = {verb} the highlighted session, ESC = back.",
                           lambda: self.labels(sessions))
        return sessions[int(tag) - 1] if tag else None

    def run_claude(self, args: List[str], cwd: str) -> None:
        """Run claude in cwd as a child, so the menu comes back when it exits."""
        claude = shutil.which("claude")
        if not claude:
            self.ui.message("'claude' isn't on PATH.")
            return
        if self.dry:
            self.ui.message(f"Dry run, would run in {short(cwd)}:\n"
                            + " ".join(["claude", *args]))
            return
        # Ctrl+C goes to the whole terminal process group: ignore it here while
        # claude runs, or claude's own Ctrl+C presses would kill the menu.
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            subprocess.run([claude, *args], cwd=cwd,
                           preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        finally:
            signal.signal(signal.SIGINT, old)

    # ---- actions -----------------------------------------------------
    def new(self, sessions: List[Session]) -> None:
        dirs = [self.start_dir]
        for s in sessions:   # newest first, so recently used projects come first
            if s.dir and s.dir not in dirs and os.path.isdir(s.dir):
                dirs.append(s.dir)
        items = [(str(i), short(d) + ("   (current directory)" if d == self.start_dir else ""))
                 for i, d in enumerate(dirs, 1)]
        items.append(("o", "Other directory..."))
        tag = self.ui.menu("New session", "Start Claude Code in which directory?", items)
        if tag is None:
            return
        if tag == "o":
            d = self.ui.input("New session", "Directory:", short(self.start_dir))
            d = os.path.expanduser((d or "").strip())
            if not d:
                return
            if not os.path.isdir(d):
                self.ui.message(f"No such directory:\n{d}")
                return
        else:
            d = dirs[int(tag) - 1]
        self.run_claude([], os.path.abspath(d))

    def resume(self, sessions: List[Session]) -> None:
        s = self.pick(sessions, "Resume a session", "resume")
        if s is None:
            return
        if s.live and not self.take_over(s):
            return
        # `claude --resume` only finds a session from its own project directory.
        if not s.dir or not os.path.isdir(s.dir):
            self.ui.message(f"Can't find the session's directory:\n{s.dir or s.project}")
            return
        self.run_claude(["--resume", s.id], s.dir)

    def take_over(self, s: Session) -> bool:
        """Close the session where it is open. True when it's closed."""
        if any(p.pid in procs.ancestors() for p in s.procs):
            self.ui.message("That's the session this menu was started from.\n"
                            "Exit it and run cm from a plain shell.")
            return False
        where = "\n".join(p.describe() for p in s.procs)
        if not self.ui.yesno("Session is open elsewhere",
                             f"{s.title}\n\nis open in:\n{where}\n\n"
                             "Close it there and open it here?"):
            return False
        if self.dry:
            self.ui.message(f"Dry run, would close:\n{where}")
            return False
        left = procs.terminate(s.procs, self.term_timeout)
        if left:
            stuck = "\n".join(p.describe() for p in left)
            if not self.ui.yesno("Still running",
                                 f"The other session didn't exit within "
                                 f"{self.term_timeout:g} s:\n{stuck}\n\n"
                                 "Force-kill it? A reply in progress there is lost."):
                return False
            if not procs.kill(left):
                self.ui.message("The other session is still running; not opening it twice.")
                return False
        return True

    def rename(self, sessions: List[Session]) -> None:
        s = self.pick(sessions, "Rename a session", "rename")
        if s is None:
            return
        if s.live:
            self.ui.message("This session is open right now.\n"
                            "Rename it there with /rename, or exit it first.")
            return
        new = self.ui.input("Rename", f"New name for:\n{s.title}", s.title)
        new = " ".join((new or "").split())
        if not new or new == s.title:
            return
        if self.dry:
            self.ui.message(f"Dry run, would rename to:\n{new}")
            return
        self.home.rename(s, new)
        self.ui.message(f"Renamed to:\n{new}")

    def delete(self, sessions: List[Session]) -> None:
        tags = self.ui.checklist(
            "Delete sessions",
            "SPACE = select, ENTER = delete selected, ESC = back.\n"
            "RUN = session is open right now (won't be deleted).",
            lambda: self.labels(sessions))
        if not tags:
            return
        chosen = [sessions[int(t) - 1] for t in tags]
        skipped = [s for s in chosen if s.live]
        chosen = [s for s in chosen if not s.live]
        note = ""
        if skipped:
            note = ("Skipped (still open, exit it first):\n"
                    + "\n".join(f"- {s.title[:70]}" for s in skipped) + "\n\n")
        if not chosen:
            self.ui.message(note.strip())
            return
        listing = "\n".join(f"- {s.title[:70]}" for s in chosen)
        if not self.ui.yesno("Confirm", f"{note}Delete {len(chosen)} session(s)? "
                                        f"This can't be undone.\n\n{listing}"):
            return
        if self.dry:
            paths = "\n".join(short(str(p)) for s in chosen for p in self.home.paths(s))
            self.ui.message(f"Dry run, would delete:\n{listing}\n\nFiles:\n{paths}")
            return
        for s in chosen:
            self.home.delete(s)
        self.ui.message(f"Deleted:\n{listing}")
