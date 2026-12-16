"""Color palettes for whiptail, passed to it as NEWT_COLORS.

A palette is a file NAME.conf of `element = #foreground,#background` lines,
optionally on top of another palette, `base = NAME`, and optionally
`claude.TOKEN = #color` lines for Claude Code's theme (see claude_theme). Palettes in the user's
directories win over the bundled ones of the same name. Colors are hex only,
and the bundled dark palette, which sets every element, is always underneath:
no element is left to the terminal's theme.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import config

BUNDLED = Path(__file__).parent / "palettes"

# What newt lets you color.
ELEMENTS = (
    "root", "roottext", "helpline", "border", "window", "shadow", "title",
    "textbox", "acttextbox", "label", "button", "actbutton", "compactbutton",
    "listbox", "actlistbox", "sellistbox", "actsellistbox",
    "checkbox", "actcheckbox", "entry", "disentry", "emptyscale", "fullscale",
)


# Claude Code theme tokens a `claude.TOKEN` line may set (code.claude.com/docs,
# terminal-config, "Create a custom theme").
CLAUDE_TOKENS = frozenset((
    "claude", "text", "inverseText", "inactive", "subtle", "suggestion",
    "permission", "remember", "success", "error", "warning", "merged",
    "promptBorder", "planMode", "autoAccept", "bashBorder", "ide", "fastMode",
    "effortUltra", "diffAdded", "diffRemoved", "diffAddedDimmed",
    "diffRemovedDimmed", "diffAddedWord", "diffRemovedWord",
    "userMessageBackground", "userMessageBackgroundHover",
    "bashMessageBackgroundColor", "memoryBackgroundColor", "selectionBg",
    "briefLabelYou", "briefLabelClaude",
))
_TOKENS = {t.lower(): t for t in CLAUDE_TOKENS}   # config keys are lowercased

Colors = Dict[str, str]

ROOT = BUNDLED / "dark.conf"   # sets every element; under every palette
_HEX = re.compile(r"#(?:[0-9a-f]{3}){1,2}")


def available(dirs: Iterable[Path] = ()) -> List[str]:
    names = set()
    for d in (*dirs, BUNDLED):
        names.update(f.stem for f in Path(d).glob("*.conf"))
    return sorted(names)


def _find(name: str, dirs: Sequence[Path]) -> Optional[Path]:
    for d in (*dirs, BUNDLED):
        f = Path(d) / f"{name}.conf"
        if f.is_file():
            return f
    return None


def _hex(value: str) -> Optional[str]:
    """#rrggbb for #rrggbb or #rgb, else None."""
    value = value.strip().lower()
    if not _HEX.fullmatch(value):
        return None
    if len(value) == 4:
        value = "#" + "".join(c * 2 for c in value[1:])
    return value


def _color(where: str, element: str, value: str) -> str:
    if element not in ELEMENTS:
        raise ValueError(f"{where}: unknown color element {element!r} "
                         f"(one of: {', '.join(ELEMENTS)})")
    parts = value.split(",")
    colors = [_hex(p) for p in parts]
    if len(parts) != 2 or None in colors:
        raise ValueError(f"{where}: {element} = {value!r}: expected "
                         f"#foreground,#background in hex, e.g. #d0d0d0,#1e1e1e")
    return ",".join(colors)


def _claude_color(where: str, key: str, value: str) -> Tuple[str, str]:
    """(token, #rrggbb) for a `claude.TOKEN = #color` line."""
    token = _TOKENS.get(key[len("claude."):].lower())
    if token is None:
        raise ValueError(f"{where}: unknown Claude Code color {key!r} "
                         f"(one of: {', '.join(sorted(CLAUDE_TOKENS))})")
    color = _hex(value)
    if color is None:
        raise ValueError(f"{where}: {key} = {value!r}: expected one hex color, e.g. #88c0d0")
    return token, color


def load(name: str, dirs: Sequence[Path] = ()) -> Colors:
    """The colors of palette `name`, element -> "#fg,#bg"."""
    return load_both(name, dirs)[0]


def load_both(name: str, dirs: Sequence[Path] = (), _seen: tuple = ()) -> Tuple[Colors, Colors]:
    """(element -> "#fg,#bg", Claude token -> "#color") of palette `name`."""
    name = name.strip().lower()
    if name in _seen:
        raise ValueError(f"palette {name!r}: base loops ({' -> '.join((*_seen, name))})")
    f = _find(name, dirs)
    if f is None:
        raise ValueError(f"unknown palette {name!r} "
                         f"(one of: {', '.join(available(dirs))})")
    return _read(f, dirs, (*_seen, name))


def _read(f: Path, dirs: Sequence[Path] = (), seen: tuple = ()) -> Tuple[Colors, Colors]:
    settings = config.parse(f.read_text())
    base = settings.pop("base", None)
    colors, claude = load_both(base, dirs, seen) if base else ({}, {})
    for key, value in settings.items():
        if key.startswith("claude."):
            token, color = _claude_color(str(f), key, value)
            claude[token] = color
        else:
            colors[key] = _color(str(f), key, value)
    return colors, claude


def resolve(cfg: Mapping[str, str], dirs: Sequence[Path] = ()) -> Optional[Tuple[Colors, Colors]]:
    """(every element's "#fg,#bg", Claude token overrides) for the palette and
    the color.* and claude.* settings in cfg; None when none of them is set.

    Raises ValueError on a bad setting.
    """
    lines = {k[len("color."):]: v for k, v in cfg.items() if k.startswith("color.")}
    extra = {k: v for k, v in cfg.items() if k.startswith("claude.")}
    name = cfg.get("palette", "").strip()
    if not name and not lines and not extra:
        return None
    colors, claude = _read(ROOT)
    if name:
        more, mine = load_both(name, dirs)
        colors.update(more)
        claude.update(mine)
    for element, value in lines.items():
        colors[element] = _color("config", element, value)
    for key, value in extra.items():
        token, color = _claude_color("config", key, value)
        claude[token] = color
    return colors, claude


def newt_colors(cfg: Mapping[str, str], dirs: Sequence[Path] = ()) -> Optional[str]:
    """NEWT_COLORS for the palette and color.* settings in cfg.

    None (no palette, no color.* lines) means whiptail's own colors.
    Raises ValueError on a bad setting.
    """
    if not cfg.get("palette", "").strip() and not any(k.startswith("color.") for k in cfg):
        return None
    colors, _ = resolve(cfg, dirs)
    return to_newt(colors)


def to_newt(colors: Mapping[str, str]) -> str:
    return " ".join(f"{e}={c}" for e, c in colors.items())
