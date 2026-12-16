"""The interactive menu: new, resume, rename, move and delete sessions."""
from __future__ import annotations

import os
import shutil
import signal
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import procs
from .claude_theme import RESET_TERMINAL_COLORS, program_env, set_terminal_colors, settings_arg
from .store import ClaudeHome, Session, human, short


def clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


class App:
    PROJECT_MIN = 30   # columns the project gets before long names are cut
    def __init__(self, home: ClaudeHome, ui, dry_run: bool = False,
                 start_dir: Optional[str] = None, term_timeout: float = 10,
                 banner: Optional[str] = None, claude_theme: Optional[str] = None,
                 terminal_colors: Optional[Tuple[str, str]] = None):
        self.home = home
        self.claude_theme = claude_theme   # slug of a theme in <claude dir>/themes
        self.terminal_colors = terminal_colors   # (fg, bg) under claude, the theme has none
        self.banner = banner
        self.ui = ui
        self.dry = dry_run
        self.start_dir = start_dir or os.getcwd()
        self.term_timeout = term_timeout

    # ---- main loop ---------------------------------------------------
    def run(self) -> None:
        actions: Dict[str, Callable[[List[Session]], None]] = {
            "new": self.new, "continue": self.continue_last, "resume": self.resume,
            "delete": self.delete, "rename": self.rename,
            "move": self.move,
        }
        while True:
            sessions = self.home.sessions()
            last = self.last(sessions)
            items = [
                ("new", "New session"),
                ("continue", "Continue" + (f": {clip(last.title, 40)}" if last else "")),
                ("resume", "Resume a session"),
                ("delete", "Delete sessions"),
                ("rename", "Rename a session"),
                ("move", "Move a session's location"),
                ("quit", "Quit"),
            ]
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
        """One line per session, in columns: [RUN] name | date size project.

        The [RUN] column is there, blank, for closed sessions too. The name
        column is as wide as the longest name, unless that leaves the project
        less than PROJECT_MIN: then long names are cut, and so are projects
        that still don't fit (from the left, keeping their last part).
        """
        _, cols = self.ui.size()
        width = max(60, cols - 12)
        fixed = len("[RUN] ") + len("  |  ") + 16 + 2 + 5 + 2   # tag, bar, date, size
        longest = max((len(s.title) for s in sessions), default=0)
        project = max((len(s.project) for s in sessions), default=0)
        nw = max(10, min(longest, width - fixed - min(project, self.PROJECT_MIN)))
        pw = max(10, width - fixed - nw)
        out = []
        for i, s in enumerate(sessions, 1):
            tag = "[RUN] " if s.live else "      "
            proj = s.project if len(s.project) <= pw else "…" + s.project[-(pw - 1):]
            out.append((str(i), f"{tag}{clip(s.title, nw):<{nw}}  |  "
                                f"{s.date}  {human(s.size):>5}  {proj}"))
        return out

    def pick(self, sessions: List[Session], title: str, verb: str) -> Optional[Session]:
        tag = self.ui.menu(title, f"ENTER = {verb} the highlighted session, ESC = back.",
                           lambda: self.labels(sessions), notags=True)
        return sessions[int(tag) - 1] if tag else None

    def run_claude(self, args: List[str], cwd: str) -> None:
        """Run claude in cwd as a child, so the menu comes back when it exits."""
        claude = shutil.which("claude")
        if not claude:
            self.ui.message("'claude' isn't on PATH.")
            return
        if self.claude_theme:
            args = [*args, "--settings", settings_arg(self.claude_theme)]
        if self.dry:
            self.ui.message(f"Dry run, would run in {short(cwd)}:\n"
                            + " ".join(["claude", *args]))
            return
        # Ctrl+C goes to the whole terminal process group: ignore it here while
        # claude runs, or claude's own Ctrl+C presses would kill the menu.
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        # On cm's screen, in claude's colors: the theme has no background, so
        # the terminal's is set while claude runs.
        colors = self.terminal_colors
        try:
            self.ui.run_program([claude, *args], cwd,
                                before=set_terminal_colors(*colors) if colors else "",
                                after=RESET_TERMINAL_COLORS if colors else "",
                                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
                                env=program_env(os.environ))
        finally:
            signal.signal(signal.SIGINT, old)

    # ---- actions -----------------------------------------------------
    def choose_dir(self, sessions: List[Session], title: str, text: str,
                   skip: Optional[str] = None) -> Optional[str]:
        """A directory: the current one, a known project directory, or typed in."""
        dirs = [self.start_dir]
        for s in sessions:   # newest first, so recently used projects come first
            if s.dir and s.dir not in dirs and os.path.isdir(s.dir):
                dirs.append(s.dir)
        dirs = [d for d in dirs if d != skip]
        items = [(str(i), short(d) + ("   (current directory)" if d == self.start_dir else ""))
                 for i, d in enumerate(dirs, 1)]
        items.append(("o", "Other directory..."))
        tag = self.ui.menu(title, text, items)
        if tag is None:
            return None
        if tag != "o":
            return dirs[int(tag) - 1]
        d = self.ui.input(title, "Directory:", short(self.start_dir))
        d = os.path.expanduser((d or "").strip())
        if not d:
            return None
        if not os.path.isdir(d):
            self.ui.message(f"No such directory:\n{d}")
            return None
        return os.path.abspath(d)

    def new(self, sessions: List[Session]) -> None:
        d = self.choose_dir(sessions, "New session", "Start Claude Code in which directory?")
        if d:
            self.run_claude([], d)

    @staticmethod
    def last(sessions: List[Session]) -> Optional[Session]:
        """The most recently used session that isn't open."""
        return next((s for s in sessions if not s.live), None)

    def continue_last(self, sessions: List[Session]) -> None:
        s = self.last(sessions)
        if s is None:
            self.ui.message("Every session is open right now.")
            return
        self.open(s)

    def resume(self, sessions: List[Session]) -> None:
        s = self.pick(sessions, "Resume a session", "resume")
        if s is not None:
            self.open(s)

    def open(self, s: Session) -> None:
        """Resume s here, closing it first where else it is open."""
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

    def move(self, sessions: List[Session]) -> None:
        s = self.pick(sessions, "Move a session", "move")
        if s is None:
            return
        if s.live:
            self.ui.message("This session is open right now.\nExit it first, then move it.")
            return
        d = self.choose_dir(sessions, "Move a session",
                            f"{s.title}\n\nis in {s.project}. Move it to which directory?",
                            skip=s.dir)
        if not d or d == s.dir:
            return
        if not self.ui.yesno("Confirm", f"Move\n{s.title}\n\nfrom {s.project}\nto   {short(d)}?\n\n"
                                        "It will resume from the new directory."):
            return
        if self.dry:
            self.ui.message(f"Dry run, would move to:\n{short(d)}")
            return
        try:
            self.home.move(s, d)
        except (OSError, ValueError) as e:
            self.ui.message(f"Couldn't move it:\n{e}")
            return
        self.ui.message(f"Moved to:\n{short(d)}")

    def delete(self, sessions: List[Session]) -> None:
        tags = self.ui.checklist(
            "Delete sessions",
            "SPACE = select, ENTER = delete selected, ESC = back.\n"
            "[RUN] = session is open right now (won't be deleted).",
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
