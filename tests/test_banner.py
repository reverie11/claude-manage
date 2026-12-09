import os
import stat

from claude_manage import banner, config
from claude_manage.app import App
from conftest import FakeUI


def test_config_defaults_and_overrides(tmp_path):
    assert config.load(tmp_path / "missing") == {"font": "ANSI Shadow"}
    f = tmp_path / "config"
    f.write_text("# my settings\nfont = \"Big Money\"  # comment\n\njunk line\n")
    assert config.load(f)["font"] == "Big Money"


def test_config_dir_follows_xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config.config_dir() == tmp_path / "claude-manage"


def test_resolve_font(tmp_path):
    assert banner.resolve_font("ANSI Shadow") == str(banner.BUNDLED / "ANSI Shadow.flf")
    mine = tmp_path / "ANSI Shadow.flf"
    mine.write_text("")
    assert banner.resolve_font("ANSI Shadow", [tmp_path]) == str(mine)   # user dir wins
    assert banner.resolve_font(str(mine)) == str(mine)
    assert banner.resolve_font("standard", [tmp_path]) == "standard"     # figlet's own


def test_render_without_figlet(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert banner.render("x", "standard") is None


def test_render_trims_blank_lines(monkeypatch, tmp_path):
    exe = tmp_path / "figlet"
    exe.write_text("#!/bin/sh\nprintf '\\n  AB  \\n  CD\\n\\n'\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    assert banner.render("x", "f") == "  AB\n  CD"


def test_banner_only_when_it_fits(fake, tmp_path):
    a = App(fake.home, FakeUI(), start_dir=str(tmp_path), banner="ABCDEFGH\nCD")
    assert a.with_banner("Pick", 5) == "ABCDEFGH\nCD\n\n  Pick"   # centered under it
    a.ui.size = lambda: (15, 120)
    assert a.with_banner("Pick", 5) == "Pick"
    a.ui.size = lambda: (40, 9)
    assert a.with_banner("Pick", 5) == "Pick"
