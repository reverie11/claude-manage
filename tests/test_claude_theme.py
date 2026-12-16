import json
import os

import pytest

from claude_manage import claude_theme
from claude_manage.palette import load, resolve


def test_built_from_the_palette_with_claude_lines_winning(tmp_path):
    (tmp_path / "mine.conf").write_text(
        "base = claude\nactlistbox = #000000,#88c0d0\nclaude.success = #a3be8c\n")
    newt, claude = resolve({"palette": "mine", "claude.Error": "#f00"}, [tmp_path])
    t = claude_theme.build(newt, claude, "cm: mine")
    o = t["overrides"]
    assert t["name"] == "cm: mine" and t["base"] == "dark"
    assert o["claude"] == "#d97757"            # claude.claude from the base palette wins
    assert o["permission"] == "#88c0d0" and o["inverseText"] == "#000000"
    assert o["success"] == "#a3be8c" and o["error"] == "#ff0000"
    assert o["text"] == load("dark")["window"].split(",")[0]


def test_light_palette_gets_light_base(tmp_path):
    (tmp_path / "paper.conf").write_text("root = #000000,#f4ecdc\n")
    newt, claude = resolve({"palette": "paper"}, [tmp_path])
    assert claude_theme.build(newt, claude, "x")["base"] == "light"


@pytest.mark.parametrize("line, msg", [
    ("claude.nope = #fff", "unknown Claude Code color"),
    ("claude.success = green", "expected one hex color"),
])
def test_bad_claude_lines(tmp_path, line, msg):
    (tmp_path / "bad.conf").write_text(line + "\n")
    with pytest.raises(ValueError, match=msg):
        resolve({"palette": "bad"}, [tmp_path])


def test_write_only_when_changed(tmp_path):
    theme = {"name": "cm: Nord 2", "base": "dark", "overrides": {"claude": "#88c0d0"}}
    slug = claude_theme.write(tmp_path, "Nord 2", theme)
    f = tmp_path / "cm-nord-2.json"
    assert slug == "cm-nord-2" and json.loads(f.read_text()) == theme
    os.utime(f, ns=(1, 1))
    claude_theme.write(tmp_path, "Nord 2", theme)
    assert f.stat().st_mtime_ns == 1                       # untouched
    claude_theme.write(tmp_path, "Nord 2", {**theme, "base": "light"})
    assert json.loads(f.read_text())["base"] == "light"
    assert claude_theme.settings_arg(slug) == '{"theme": "custom:cm-nord-2"}'


def test_selection_has_its_own_setting(tmp_path):
    for name in ("dark", "claude"):
        newt, claude = resolve({"palette": name}, [])
        o = claude_theme.build(newt, claude, name)["overrides"]
        assert o["selectionBg"] != o["userMessageBackground"]
    (tmp_path / "plain.conf").write_text("actlistbox = #000000,#88c0d0\n")   # no base
    newt, claude = resolve({"palette": "plain"}, [tmp_path])
    assert claude["selectionBg"] == "#5d5d5d"                              # from the root
    newt, claude = resolve({"palette": "claude", "claude.selectionBg": "#123456"}, [])
    assert claude_theme.build(newt, claude, "x")["overrides"]["selectionBg"] == "#123456"


def test_truecolor_inside_tmux():
    tmux = {"TMUX": "/tmp/tmux-1000/default,1,0", "COLORTERM": "truecolor"}
    assert claude_theme.program_env(tmux)["CLAUDE_CODE_TMUX_TRUECOLOR"] == "1"
    assert claude_theme.program_env({**tmux, "CLAUDE_CODE_TMUX_TRUECOLOR": "0"}) is None
    assert claude_theme.program_env({"COLORTERM": "truecolor"}) is None   # no tmux
    assert claude_theme.program_env({"TMUX": "x"}) is None                # 256 colors only
