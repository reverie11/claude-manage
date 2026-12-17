"""A Claude Code terminal theme made from cm's theme.

Claude Code reads custom themes from <claude dir>/themes/<slug>.json:
{"name": ..., "base": "dark" | "light" | ..., "overrides": {token: "#rrggbb"}},
and uses one when the `theme` setting is "custom:<slug>". cm passes that
setting with --settings to the sessions it starts, so the user's own theme
setting is left alone.

A theme has no screen background: Claude Code draws on the terminal's. So
while such a session runs, cm also sets the terminal's own default colors
(OSC 10/11) to the cm theme's window colors, and resets them after (OSC 110/111).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

# Claude token -> (cm theme element, 0 = foreground / 1 = background)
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
}


def _luminance(color: str) -> float:
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def build(colors: Mapping[str, str], claude: Mapping[str, str], label: str) -> Dict:
    """The Claude Code theme for resolved cm theme colors (element -> "#fg,#bg") and
    explicit claude.* colors (token -> "#color"), which win."""
    overrides = {token: colors[el].split(",")[side] for token, (el, side) in MAPPING.items()}
    overrides.update(claude)
    background = colors["root"].split(",")[1]
    return {"name": label,
            "base": "light" if _luminance(background) > 0.5 else "dark",
            "overrides": dict(sorted(overrides.items()))}


def write(themes_dir: Path, theme_name: str, theme: Mapping) -> str:
    """Save the theme as cm-<theme>.json; return its slug. The file is only
    rewritten when it changes: Claude Code watches the folder."""
    slug = "cm-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in theme_name.lower())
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


def terminal_colors(colors: Mapping[str, str]) -> Tuple[str, str]:
    """(foreground, background) for the terminal under Claude Code: the
    window's, the surface the theme's text color is chosen for."""
    fg, bg = colors["window"].split(",")
    return fg, bg


def set_terminal_colors(fg: str, bg: str) -> str:
    """Escape sequences that set the terminal's default fg and bg."""
    return f"\033]10;{fg}\033\\\033]11;{bg}\033\\"


RESET_TERMINAL_COLORS = "\033]110\033\\\033]111\033\\"


def program_env(environ: Mapping[str, str]) -> Optional[Dict[str, str]]:
    """The environment for claude, or None to inherit it unchanged.

    Inside tmux Claude Code rounds every color to the 256-color palette
    (#5e81ac turns into a cyan) unless CLAUDE_CODE_TMUX_TRUECOLOR is set.
    When the terminal says it takes 24-bit color (COLORTERM), as cm's own hex
    colors need anyway, it is set, unless the user already set it.
    """
    if (environ.get("TMUX") and "CLAUDE_CODE_TMUX_TRUECOLOR" not in environ
            and environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")):
        return {**environ, "CLAUDE_CODE_TMUX_TRUECOLOR": "1"}
    return None
