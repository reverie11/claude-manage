"""Command line entry point: cm."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__, banner, claude_theme, config, palette
from .app import App
from .store import ClaudeHome
from .ui import Whiptail


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="cm",
        description="Menu to start, resume, rename and delete Claude Code sessions "
                    "of all projects. Open sessions are marked RUN: they are never "
                    "renamed or deleted, and resuming one closes it where it runs "
                    "(after asking).")
    ap.add_argument("-n", "--dry-run", action="store_true",
                    help="show what would happen, change nothing")
    ap.add_argument("--claude-dir", type=Path, metavar="DIR",
                    help="Claude Code data directory (default: ~/.claude)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args(argv)

    cfg = config.load()
    home = ClaudeHome(args.claude_dir)
    colors, theme, term_colors, screen_colors = None, None, None, None
    try:
        resolved = palette.resolve(cfg, [config.config_dir() / "palettes"])
    except ValueError as e:
        print(f"cm: {e}", file=sys.stderr)
        return 1
    if resolved:
        newt, claude = resolved
        if cfg.get("palette", "").strip() or any(k.startswith("color.") for k in cfg):
            colors = palette.to_newt(newt)
            fg, bg = newt["root"].split(",")
            screen_colors = (fg, bg)
        if cfg.get("claude_theme", "yes").lower() not in ("no", "false", "off", "0"):
            name = cfg.get("palette", "").strip().lower() or "custom"
            try:
                theme = claude_theme.write(home.root / "themes", name,
                                           claude_theme.build(newt, claude, f"cm: {name}"))
                term_colors = claude_theme.terminal_colors(newt)
            except OSError as e:
                print(f"cm: can't write the Claude Code theme: {e}", file=sys.stderr)
    try:
        ui = Whiptail(colors=colors, screen_colors=screen_colors)
    except RuntimeError as e:
        print(f"cm: {e}", file=sys.stderr)
        return 1
    font = banner.resolve_font(cfg["font"], [config.config_dir() / "fonts", config.config_dir()])
    art = banner.render("Claude\nManage", font)
    try:
        App(home, ui, dry_run=args.dry_run, banner=art, claude_theme=theme,
            terminal_colors=term_colors).run()
    except KeyboardInterrupt:
        return 130
    finally:
        ui.close()
    return 0
