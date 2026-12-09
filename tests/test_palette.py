import os
import stat

import pytest

from claude_manage import config
from claude_manage.palette import ELEMENTS, available, load, newt_colors
from claude_manage.ui import Whiptail


def colors(out):
    return dict(pair.split("=") for pair in out.split())


def test_no_palette_keeps_whiptail_colors():
    assert newt_colors({}) is None


def test_bundled_palettes_are_complete_and_hex():
    assert available() == ["claude", "dark"]
    dark, claude = load("dark"), load("Claude")
    assert set(dark) == set(ELEMENTS) and set(claude) == set(ELEMENTS)
    assert claude["title"] == "#d97757,#1e1e1e" and claude["window"] == dark["window"]


def test_every_element_is_set_whatever_the_palette(tmp_path):
    (tmp_path / "tiny.conf").write_text("title = #f00,#000\n")
    (tmp_path / "dark.conf").write_text("window = #111111,#222222\n")   # partial dark
    for cfg in ({"palette": "tiny"}, {"palette": "dark"}, {"color.title": "#fff,#000"}):
        out = colors(newt_colors(cfg, [tmp_path]))
        assert set(out) == set(ELEMENTS)
        assert all(c.startswith("#") for pair in out.values() for c in pair.split(","))
    assert colors(newt_colors({"palette": "tiny"}, [tmp_path]))["title"] == "#ff0000,#000000"


def test_user_palette_with_base_and_overrides(tmp_path):
    (tmp_path / "mine.conf").write_text(
        "# my palette\nbase = claude\ntitle = #FF0000,#1e1e1e  # red\n")
    (tmp_path / "dark.conf").write_text("window = #111111,#222222\n")   # replaces bundled
    dirs = [tmp_path]
    assert available(dirs) == ["claude", "dark", "mine"]
    mine = load("mine", dirs)
    assert mine["title"] == "#ff0000,#1e1e1e"        # own line, lowercased
    assert mine["border"] == "#d97757,#1e1e1e"       # from claude
    assert mine["window"] == "#111111,#222222"       # from the user's dark under claude
    out = colors(newt_colors({"palette": "mine", "color.title": " #abc , #def "}, dirs))
    assert out["title"] == "#aabbcc,#ddeeff"


def test_hex_colors_are_not_comments():
    assert config.parse("# c\ntitle = #ff8700,#000000 # note\nx = a#b\n") == {
        "title": "#ff8700,#000000", "x": "a#b"}


@pytest.mark.parametrize("files, cfg, msg", [
    ({}, {"palette": "neon"}, "unknown palette 'neon' .one of: claude, dark"),
    ({}, {"color.windw": "#fff,#000"}, "unknown color element 'windw'"),
    ({}, {"color.window": "#ffffff"}, "expected #foreground,#background in hex"),
    ({}, {"color.window": "white,black"}, "expected #foreground,#background in hex"),
    ({}, {"color.window": "#fff,default"}, "expected #foreground,#background in hex"),
    ({}, {"color.window": "#fff,#000,#111"}, "expected #foreground,#background in hex"),
    ({}, {"color.window": "#ffff,#000"}, "expected #foreground,#background in hex"),
    ({"p.conf": "titel = #fff,#000\n"}, {"palette": "p"}, r"p\.conf: unknown color element 'titel'"),
    ({"p.conf": "title = red,blue\n"}, {"palette": "p"}, r"p\.conf: title = 'red,blue'"),
    ({"p.conf": "base = nope\n"}, {"palette": "p"}, "unknown palette 'nope'"),
    ({"a.conf": "base = b\n", "b.conf": "base = a\n"}, {"palette": "a"}, "base loops .a -> b -> a"),
])
def test_bad_settings(tmp_path, files, cfg, msg):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    with pytest.raises(ValueError, match=msg):
        newt_colors(cfg, [tmp_path])


def test_whiptail_gets_the_colors(tmp_path, monkeypatch):
    exe = tmp_path / "whiptail"
    exe.write_text('#!/bin/sh\nprintf "%s %s" "$NEWT_COLORS" "$COLORTERM" >&2\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("NEWT_COLORS", "from-env")
    monkeypatch.delenv("COLORTERM", raising=False)
    assert Whiptail(colors="window=#ff0000,#0000ff")._run() == (0, "window=#ff0000,#0000ff truecolor")
    assert Whiptail()._run() == (0, "from-env ")
