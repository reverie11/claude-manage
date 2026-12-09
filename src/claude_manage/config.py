"""User settings: $XDG_CONFIG_HOME/claude-manage/config (default ~/.config)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

DEFAULTS = {"font": "ANSI Shadow"}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "claude-manage"


def load(path: Optional[Path] = None) -> Dict[str, str]:
    """Read `key = value` lines; `#` starts a comment. Missing file: defaults."""
    path = path or config_dir() / "config"
    cfg = dict(DEFAULTS)
    try:
        text = path.read_text()
    except OSError:
        return cfg
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            key, value = line.split("=", 1)
            cfg[key.strip().lower()] = value.strip().strip("\"'")
    return cfg
