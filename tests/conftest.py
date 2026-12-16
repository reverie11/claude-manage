import subprocess
import json
from pathlib import Path

import pytest

from claude_manage.store import ClaudeHome, folder_for


class FakeHome:
    """Builds a throwaway Claude Code data directory."""

    def __init__(self, root: Path):
        self.root = root
        (root / "projects").mkdir(parents=True)
        (root / "sessions").mkdir()

    def session(self, sid, cwd, lines=(), extra_dirs=True):
        folder = self.root / "projects" / folder_for(str(cwd))
        folder.mkdir(exist_ok=True)
        f = folder / f"{sid}.jsonl"
        recs = [{"type": "user", "cwd": str(cwd), "sessionId": sid,
                 "message": {"content": "first prompt"}}, *lines]
        f.write_text("".join(json.dumps(r) + "\n" for r in recs))
        if extra_dirs:
            (folder / sid / "tool-results").mkdir(parents=True)
            for sub in ("file-history", "session-env", "tasks"):
                (self.root / sub / sid).mkdir(parents=True)
        return f

    def register(self, sid, pid, start, kind="interactive", tmux=None):
        n = len(list((self.root / "sessions").iterdir()))
        (self.root / "sessions" / f"{pid}-{n}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": sid, "procStart": start, "kind": kind, "tmux": tmux}))

    @property
    def home(self):
        return ClaudeHome(self.root)


class FakeUI:
    """Replays scripted answers; records every dialog shown."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.shown = []
        self.messages = []

    @staticmethod
    def size():
        return 40, 120

    def _next(self, kind, title, default=None):
        self.shown.append((kind, title))
        return self.answers.pop(0) if self.answers else default

    def menu(self, title, text, items, compact=False, notags=False):
        self.last_text = text() if callable(text) else text
        self.last_items = items() if callable(items) else items
        return self._next("menu", title)

    def checklist(self, title, text, items):
        self.last_items = items() if callable(items) else items
        return self._next("checklist", title)

    def yesno(self, title, text):
        return self._next("yesno", title, default=False)

    def input(self, title, text, default=""):
        return self._next("input", title)

    def run_program(self, args, cwd, before="", after="", preexec_fn=None, env=None):
        self.shown.append(("run", before, after))
        return subprocess.run(args, cwd=cwd, env=env).returncode

    def message(self, text):
        self.shown.append(("message", text))
        self.messages.append(text)


@pytest.fixture
def fake(tmp_path):
    return FakeHome(tmp_path / "claude")
