"""User settings: $XDG_CONFIG_HOME/claude-manage/config (default ~/.config)."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, Optional

DEFAULTS = {"font": "ANSI Shadow"}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "claude-manage"


def parse(text: str) -> Dict[str, str]:
    """`key = value` lines. A line starting with # is a comment, and so is
    ` # ...` after a value; `#ff8700` is a value, not a comment."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            continue
        line = re.split(r"\s#(?:\s|$)", line, 1)[0]
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip().lower()] = value.strip().strip("\"'")
    return out


def load(path: Optional[Path] = None) -> Dict[str, str]:
    """The settings file over the defaults. Missing file: defaults."""
    path = path or config_dir() / "config"
    try:
        text = path.read_text()
    except OSError:
        text = ""
    return {**DEFAULTS, **parse(text)}
