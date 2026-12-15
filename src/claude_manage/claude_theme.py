"""A Claude Code terminal theme made from cm's palette.

Claude Code reads custom themes from <claude dir>/themes/<slug>.json:
{"name": ..., "base": "dark" | "light" | ..., "overrides": {token: "#rrggbb"}},
and uses one when the `theme` setting is "custom:<slug>". cm passes that
setting with --settings to the sessions it starts, so the user's own theme
setting is left alone.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Mapping

# Claude token -> (palette element, 0 = foreground / 1 = background)
MAPPING = {
    "claude": ("actlistbox", 1),
    "permission": ("actlistbox", 1),
    "suggestion": ("actlistbox", 1),
    "inverseText": ("actlistbox", 0),
    "promptBorder": ("border", 0),
    "bashBorder": ("border", 0),
    "text": ("window", 0),
    "inactive": ("disentry", 0),
    "subtle": ("disentry", 0),
    "userMessageBackground": ("entry", 1),
    "selectionBg": ("entry", 1),
}


def _luminance(color: str) -> float:
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def build(colors: Mapping[str, str], claude: Mapping[str, str], label: str) -> Dict:
    """The theme for resolved palette colors (element -> "#fg,#bg") and
    explicit claude.* colors (token -> "#color"), which win."""
    overrides = {token: colors[el].split(",")[side] for token, (el, side) in MAPPING.items()}
    overrides.update(claude)
    background = colors["root"].split(",")[1]
    return {"name": label,
            "base": "light" if _luminance(background) > 0.5 else "dark",
            "overrides": dict(sorted(overrides.items()))}


def write(themes_dir: Path, palette_name: str, theme: Mapping) -> str:
    """Save the theme as cm-<palette>.json; return its slug. The file is only
    rewritten when it changes: Claude Code watches the folder."""
    slug = "cm-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in palette_name.lower())
    f = Path(themes_dir) / f"{slug}.json"
    text = json.dumps(theme, indent=2) + "\n"
    try:
        if f.read_text() == text:
            return slug
    except OSError:
        pass
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(f)
    return slug


def settings_arg(slug: str) -> str:
    """The value for claude --settings that selects the theme."""
    return json.dumps({"theme": f"custom:{slug}"})
