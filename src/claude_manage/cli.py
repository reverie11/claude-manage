"""Command line entry point: cm."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__, banner, config, palette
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
    try:
        colors = palette.newt_colors(cfg, [config.config_dir() / "palettes"])
    except ValueError as e:
        print(f"cm: {e}", file=sys.stderr)
        return 1
    try:
        ui = Whiptail(colors=colors)
    except RuntimeError as e:
        print(f"cm: {e}", file=sys.stderr)
        return 1
    font = banner.resolve_font(cfg["font"], [config.config_dir() / "fonts", config.config_dir()])
    art = banner.render("Claude\nManage", font)
    try:
        App(ClaudeHome(args.claude_dir), ui, dry_run=args.dry_run, banner=art).run()
    except KeyboardInterrupt:
        return 130
    return 0
