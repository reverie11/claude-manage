"""Reading, renaming and deleting sessions in the Claude Code data directory."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .procs import Proc, running

TITLE_RE = re.compile(r'"type"\s*:\s*"(custom-title|ai-title)"')
# a "cwd" field with its JSON string value, escapes included
CWD_RE = re.compile(r'"cwd"\s*:\s*"((?:[^"\\]|\\.)*)"')
USER_RE = re.compile(r'"type"\s*:\s*"user"')


@dataclass
class Session:
    file: Path                       # <claude>/projects/<folder>/<id>.jsonl
    title: str
    mtime: float
    size: int
    dir: Optional[str] = None        # project directory (where `claude --resume` must run)
    procs: List[Proc] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.file.stem

    @property
    def folder(self) -> str:
        return self.file.parent.name

    @property
    def live(self) -> bool:
        return bool(self.procs)

    @property
    def project(self) -> str:
        """Project directory for display."""
        return short(self.dir) if self.dir else project_name(self.folder)

    @property
    def date(self) -> str:
        return datetime.fromtimestamp(self.mtime).strftime("%Y-%m-%d %H:%M")


class ClaudeHome:
    """The Claude Code data directory, ~/.claude by default."""

    def __init__(self, root: Optional[Path] = None):
        self.root = Path(root) if root else Path.home() / ".claude"

    # ---- reading -----------------------------------------------------
    def sessions(self) -> List[Session]:
        """All sessions of all projects, newest first."""
        files = sorted((self.root / "projects").glob("*/*.jsonl"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        live = running(self.root / "sessions")
        out: List[Session] = []
        known: Dict[str, str] = {}   # project folder -> real cwd, from its other sessions
        for f in files:
            st = f.stat()
            title, cwd = read_session(f)
            if cwd:
                known[f.parent.name] = cwd
            out.append(Session(file=f, title=title, mtime=st.st_mtime,
                               size=st.st_size, dir=cwd, procs=live.get(f.stem, [])))
        for s in out:
            s.dir = s.dir or known.get(s.folder)
        return out

    def paths(self, s: Session) -> List[Path]:
        """Every file and directory that belongs to the session."""
        candidates = (s.file, s.file.with_suffix(""),
                      self.root / "file-history" / s.id,
                      self.root / "session-env" / s.id,
                      self.root / "tasks" / s.id)
        return [p for p in candidates if p.exists()]

    # ---- changing ----------------------------------------------------
    def delete(self, s: Session) -> List[Path]:
        """Remove the session's files. Refuses a session that is open."""
        if s.live:
            raise RuntimeError(f"session {s.id} is open")
        removed = self.paths(s)
        for p in removed:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()
        return removed

    @staticmethod
    def rename(s: Session, title: str) -> None:
        """Append the same custom-title record /rename writes; the last one wins."""
        if s.live:
            raise RuntimeError(f"session {s.id} is open")
        rec = json.dumps({"type": "custom-title", "customTitle": title,
                          "sessionId": s.id}, ensure_ascii=False)
        with open(s.file, "rb+") as fh:
            fh.seek(0, os.SEEK_END)
            needs_nl = False
            if fh.tell():
                fh.seek(-1, os.SEEK_END)
                needs_nl = fh.read(1) != b"\n"
            fh.write((("\n" if needs_nl else "") + rec + "\n").encode())
        s.title = title


# ---- parsing helpers ---------------------------------------------------
def _prompt_text(message: dict) -> str:
    c = message.get("content")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return c if isinstance(c, str) else ""


def _json_str(body: str) -> Optional[str]:
    """The value of a JSON string literal's inside, None if it's malformed."""
    try:
        return json.loads(f'"{body}"')
    except ValueError:
        return None


def folder_for(path: str) -> str:
    """Claude Code's project folder name for a directory: non-alphanumerics -> '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def read_session(jsonl: Path) -> Tuple[str, Optional[str]]:
    """(title, project dir) of a session file.

    Title: last /rename title, else last auto title, else first prompt.
    Project dir: the recorded cwd that matches the project folder name
    (a session moved from another machine also carries stale cwds).
    """
    sid = jsonl.stem
    custom = ai = first = None
    cwds: List[str] = []
    with open(jsonl, errors="replace") as fh:
        for line in fh:
            m = CWD_RE.search(line)
            cwd = _json_str(m.group(1)) if m else None
            if cwd and (not cwds or cwds[-1] != cwd):
                cwds.append(cwd)
            # cheap prefilter: the files can be tens of MB
            if ('-title"' in line) and TITLE_RE.search(line):
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("sessionId") not in (None, sid):
                    continue
                if d.get("type") == "custom-title":
                    custom = d.get("customTitle") or custom
                elif d.get("type") == "ai-title":
                    ai = d.get("aiTitle") or ai
            elif first is None and USER_RE.search(line):
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                t = _prompt_text(d.get("message", {})).strip()
                if t and not t.startswith("<"):
                    first = t
    title = " ".join((custom or ai or first or "(no title)").split())
    match = [c for c in cwds if folder_for(c) == jsonl.parent.name]
    return title, (match[-1] if match else None)


def short(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def project_name(folder: str) -> str:
    """Best-effort directory from a folder name ('-' may have been '/', '.', ...)."""
    home = folder_for(str(Path.home()))
    if folder.startswith(home):
        return "~" + folder[len(home):].replace("-", "/")
    return folder.replace("-", "/")


def human(n: float) -> str:
    for unit in ("B", "K", "M", "G"):
        if n < 1024:
            return f"{n:.0f}{unit}"
        n /= 1024
    return f"{n:.0f}T"
