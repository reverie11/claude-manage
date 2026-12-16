import os
import stat
import subprocess
import sys

import pytest

from claude_manage.app import App
from claude_manage.procs import proc_start
from conftest import FakeUI


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    """A `claude` on PATH that logs its cwd and arguments."""
    bindir, log = tmp_path / "bin", tmp_path / "claude.log"
    bindir.mkdir()
    exe = bindir / "claude"
    exe.write_text(f'#!/bin/sh\necho "$(pwd) $*" >> {log}\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    return log


def app(fake, ui, tmp_path, **kw):
    return App(fake.home, ui, start_dir=str(tmp_path), **kw)


def test_resume_runs_in_project_dir(fake, tmp_path, fake_claude):
    proj = tmp_path / "proj"
    proj.mkdir()
    fake.session("s1", proj)
    ui = FakeUI("1")
    app(fake, ui, tmp_path).resume(fake.home.sessions())
    assert fake_claude.read_text() == f"{proj} --resume s1\n"


def test_resume_takes_over_open_session(fake, tmp_path, fake_claude):
    proj = tmp_path / "proj"
    proj.mkdir()
    fake.session("s1", proj)
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        fake.register("s1", other.pid, proc_start(other.pid))
        ui = FakeUI("1", True)                       # pick, yes close it
        app(fake, ui, tmp_path, term_timeout=5).resume(fake.home.sessions())
        assert other.wait(timeout=5) is not None
        assert fake_claude.read_text() == f"{proj} --resume s1\n"
    finally:
        other.kill()
        other.wait()


def test_resume_refuses_own_session(fake, tmp_path, fake_claude):
    fake.session("s1", tmp_path)
    fake.register("s1", os.getpid(), proc_start(os.getpid()))
    ui = FakeUI("1")
    app(fake, ui, tmp_path).resume(fake.home.sessions())
    assert "started from" in ui.messages[0]
    assert not fake_claude.exists()


def test_new_offers_known_dirs_and_validates_other(fake, tmp_path, fake_claude):
    proj = tmp_path / "proj"
    proj.mkdir()
    fake.session("s1", proj)
    sessions = fake.home.sessions()

    ui = FakeUI("2")
    app(fake, ui, tmp_path).new(sessions)
    assert [label for _, label in ui.last_items][:2] == [f"{tmp_path}   (current directory)", str(proj)]
    assert fake_claude.read_text() == f"{proj} \n"

    ui = FakeUI("o", "/does/not/exist")
    app(fake, ui, tmp_path).new(sessions)
    assert ui.messages == ["No such directory:\n/does/not/exist"]


def test_rename_and_delete(fake, tmp_path):
    fake.session("s1", tmp_path)
    fake.session("s2", tmp_path)
    a = app(fake, FakeUI("2", "  renamed   one "), tmp_path)
    a.rename(fake.home.sessions())
    assert {s.title for s in fake.home.sessions()} == {"first prompt", "renamed one"}

    a.ui = FakeUI(["1", "2"], True)
    a.delete(fake.home.sessions())
    assert fake.home.sessions() == []


def test_delete_skips_open_sessions(fake, tmp_path):
    fake.session("s1", tmp_path)
    fake.register("s1", os.getpid(), proc_start(os.getpid()))
    ui = FakeUI(["1"])
    app(fake, ui, tmp_path).delete(fake.home.sessions())
    assert "Skipped" in ui.messages[0]
    assert len(fake.home.sessions()) == 1


def test_dry_run_changes_nothing(fake, tmp_path, fake_claude):
    f = fake.session("s1", tmp_path)
    before = f.read_bytes()
    a = app(fake, FakeUI("1", "x", ["1"], True, "1"), tmp_path, dry_run=True)
    sessions = fake.home.sessions()
    a.rename(sessions)
    a.delete(sessions)
    a.resume(sessions)
    assert f.read_bytes() == before and not fake_claude.exists()
    assert [m.split("\n")[0] for m in a.ui.messages] == [
        "Dry run, would rename to:", "Dry run, would delete:", f"Dry run, would run in {tmp_path}:"]


def test_move_to_other_directory(fake, tmp_path, fake_claude):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    fake.session("s1", a)
    ui = FakeUI("1", "o", str(b), True)          # pick, other dir, type it, confirm
    app(fake, ui, tmp_path).move(fake.home.sessions())
    assert ui.messages == [f"Moved to:\n{b}"]
    s = fake.home.sessions()[0]
    assert s.dir == str(b)

    ui = FakeUI("1")
    app(fake, ui, tmp_path).resume(fake.home.sessions())
    assert fake_claude.read_text() == f"{b} --resume s1\n"


def test_move_offers_known_dirs_but_not_its_own(fake, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    fake.session("s1", a)
    fake.session("s2", b)
    ui = FakeUI("2", None)                       # pick s1 (older), then back out
    app(fake, ui, tmp_path).move(fake.home.sessions())
    dirs = [label for _, label in ui.last_items]
    assert str(a) not in " ".join(dirs) and any(str(b) in d for d in dirs)
    assert fake.home.sessions()[1].dir == str(a)


def test_claude_gets_the_theme(fake, tmp_path, fake_claude):
    fake.session("s1", tmp_path)
    app(fake, FakeUI("1"), tmp_path, claude_theme="cm-nord").resume(fake.home.sessions())
    assert fake_claude.read_text() == \
        f'{tmp_path} --resume s1 --settings {{"theme": "custom:cm-nord"}}\n'


def test_continue_resumes_the_newest_closed_session(fake, tmp_path, fake_claude):
    old, new, busy = (tmp_path / d for d in ("old", "new", "busy"))
    for i, d in enumerate((old, new, busy)):
        d.mkdir()
        os.utime(fake.session(d.name, d), (1, 1000 + i))
    fake.register("busy", os.getpid(), proc_start(os.getpid()))   # newest, but open
    a = app(fake, FakeUI("continue"), tmp_path)
    a.run()
    assert fake_claude.read_text() == f"{new} --resume new\n"
    assert ("continue", "Continue: first prompt") in a.ui.last_items


def test_continue_with_every_session_open(fake, tmp_path, fake_claude):
    fake.session("s1", tmp_path)
    fake.register("s1", os.getpid(), proc_start(os.getpid()))
    ui = FakeUI()
    app(fake, ui, tmp_path).continue_last(fake.home.sessions())
    assert ui.messages == ["Every session is open right now."] and not fake_claude.exists()


def test_session_columns_line_up(fake, tmp_path):
    fake.session("s1", tmp_path / "p", [{"type": "custom-title", "customTitle": "short", "sessionId": "s1"}])
    fake.session("s2", tmp_path / "project-with-a-long-name", [
        {"type": "custom-title", "customTitle": "a much longer session name", "sessionId": "s2"}])
    fake.register("s2", os.getpid(), proc_start(os.getpid()))
    rows = [label for _, label in app(fake, FakeUI(), tmp_path).labels(fake.home.sessions())]
    assert len({r.index("|") for r in rows}) == 1                  # names padded to one width
    assert len({r.index(":") for r in rows}) == 1                  # dates line up (HH:MM)
    assert {r[:6] for r in rows} == {"[RUN] ", "      "}
    assert all(len(r) <= 120 - 12 for r in rows)


def test_long_names_and_projects_are_cut_to_fit(fake, tmp_path):
    fake.session("s1", tmp_path / ("p" * 80), [
        {"type": "custom-title", "customTitle": "n" * 200, "sessionId": "s1"}])
    a = app(fake, FakeUI(), tmp_path)
    (_, row), = a.labels(fake.home.sessions())
    assert len(row) <= 120 - 12 and "…" in row.split("|")[0] and row.endswith("p" * 10)


def test_claude_runs_on_the_palette_background(fake, tmp_path, fake_claude, monkeypatch):
    """The theme has no background: the terminal's is set around claude, then reset."""
    import io
    import claude_manage.app as app_mod

    class Tty(io.StringIO):
        def isatty(self):
            return True

    out = Tty()
    monkeypatch.setattr(app_mod.sys, "stdout", out)
    a = App(fake.home, FakeUI(), start_dir=str(tmp_path),
            terminal_colors=("#d0d0d0", "#1e1e1e"))

    def run(*args, **kw):   # what the terminal had been told when claude started
        assert out.getvalue() == "\x1b]10;#d0d0d0\x1b\\\x1b]11;#1e1e1e\x1b\\"
    monkeypatch.setattr(app_mod.subprocess, "run", run)
    a.run_claude([], str(tmp_path))
    assert out.getvalue().endswith("\x1b]110\x1b\\\x1b]111\x1b\\")

    out.seek(0), out.truncate()
    monkeypatch.setattr(app_mod.subprocess, "run", lambda *a, **kw: None)
    App(fake.home, FakeUI(), start_dir=str(tmp_path)).run_claude([], str(tmp_path))
    assert out.getvalue() == ""                       # no palette: terminal untouched
