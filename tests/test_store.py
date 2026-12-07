import os
from pathlib import Path

import pytest

from claude_manage.procs import proc_start
from claude_manage.store import human, project_name, read_session, short


def test_title_priority(fake, tmp_path):
    f = fake.session("s1", tmp_path)
    assert read_session(f)[0] == "first prompt"

    f = fake.session("s2", tmp_path, [{"type": "ai-title", "aiTitle": "auto", "sessionId": "s2"}])
    assert read_session(f)[0] == "auto"

    f = fake.session("s3", tmp_path, [
        {"type": "ai-title", "aiTitle": "auto", "sessionId": "s3"},
        {"type": "custom-title", "customTitle": "old", "sessionId": "s3"},
        {"type": "custom-title", "customTitle": "mine", "sessionId": "s3"},
    ])
    assert read_session(f)[0] == "mine"


def test_title_ignores_other_sessions_and_markup(fake, tmp_path):
    f = fake.session("s1", tmp_path, [
        {"type": "custom-title", "customTitle": "not mine", "sessionId": "other"}])
    assert read_session(f)[0] == "first prompt"

    f = fake.session("s2", tmp_path)
    f.write_text('{"type":"user","cwd":"%s","message":{"content":"<command-name>x"}}\n'
                 '{"type":"user","message":{"content":[{"type":"text","text":"real\\n  one"}]}}\n'
                 % tmp_path)
    assert read_session(f)[0] == "real one"


def test_dir_matches_project_folder(fake, tmp_path):
    proj = tmp_path / "my.project"
    f = fake.session("s1", proj, [{"type": "user", "cwd": "/elsewhere/old"}])
    assert read_session(f)[1] == str(proj)


def test_dir_learnt_from_sibling_session(fake, tmp_path):
    proj = tmp_path / "proj"
    fake.session("good", proj)
    bad = fake.session("bad", proj)
    bad.write_text('{"type":"user","cwd":"/somewhere/else","message":{"content":"hi"}}\n')
    by_id = {s.id: s for s in fake.home.sessions()}
    assert by_id["bad"].dir == str(proj)


def test_sessions_sorted_and_live(fake, tmp_path):
    a = fake.session("a", tmp_path)
    b = fake.session("b", tmp_path)
    os.utime(a, (1, 1))
    fake.register("a", os.getpid(), proc_start(os.getpid()))
    fake.register("b", os.getpid(), "1")          # stale start time: pid reused
    s = fake.home.sessions()
    assert [x.id for x in s] == ["b", "a"]
    assert s[1].live and not s[0].live


def test_rename_appends_record(fake, tmp_path):
    f = fake.session("s1", tmp_path)
    f.write_bytes(f.read_bytes().rstrip(b"\n"))   # no trailing newline
    s = fake.home.sessions()[0]
    fake.home.rename(s, "new name")
    assert s.title == "new name"
    assert read_session(f)[0] == "new name"
    assert f.read_text().endswith('"sessionId": "s1"}\n')
    assert all(line for line in f.read_text().split("\n")[:-1])


def test_delete_removes_everything(fake, tmp_path):
    f = fake.session("s1", tmp_path)
    keep = fake.session("s2", tmp_path)
    s = next(x for x in fake.home.sessions() if x.id == "s1")
    assert len(fake.home.paths(s)) == 5
    fake.home.delete(s)
    assert not f.exists() and not f.with_suffix("").exists()
    assert not any((fake.root / d / "s1").exists() for d in ("file-history", "session-env", "tasks"))
    assert keep.exists() and (fake.root / "tasks" / "s2").exists()


def test_live_session_is_protected(fake, tmp_path):
    fake.session("s1", tmp_path)
    fake.register("s1", os.getpid(), proc_start(os.getpid()))
    s = fake.home.sessions()[0]
    with pytest.raises(RuntimeError):
        fake.home.delete(s)
    with pytest.raises(RuntimeError):
        fake.home.rename(s, "x")


def test_helpers():
    home = str(Path.home())
    assert short(home + "/x") == "~/x"
    assert short(home + "x/y") == home + "x/y"
    assert project_name(home.replace("/", "-") + "-projects-foo") == "~/projects/foo"
    assert human(500) == "500B" and human(15 * 1024 ** 2) == "15M"
