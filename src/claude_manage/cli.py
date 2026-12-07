"""Command line entry point: cc-sessions."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .app import App
from .store import ClaudeHome
from .ui import Whiptail


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="cc-sessions",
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

    try:
        ui = Whiptail()
    except RuntimeError as e:
        print(f"cc-sessions: {e}", file=sys.stderr)
        return 1
    try:
        App(ClaudeHome(args.claude_dir), ui, dry_run=args.dry_run).run()
    except KeyboardInterrupt:
        return 130
    return 0
