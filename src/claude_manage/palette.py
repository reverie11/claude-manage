"""Color palettes for whiptail, passed to it as NEWT_COLORS.

A palette is a file NAME.conf of `element = #foreground,#background` lines,
optionally on top of another palette, `base = NAME`. Palettes in the user's
directories win over the bundled ones of the same name. Colors are hex only,
and the bundled dark palette, which sets every element, is always underneath:
no element is left to the terminal's theme.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

from . import config

BUNDLED = Path(__file__).parent / "palettes"

# What newt lets you color.
ELEMENTS = (
    "root", "roottext", "helpline", "border", "window", "shadow", "title",
    "textbox", "acttextbox", "label", "button", "actbutton", "compactbutton",
    "listbox", "actlistbox", "sellistbox", "actsellistbox",
    "checkbox", "actcheckbox", "entry", "disentry", "emptyscale", "fullscale",
)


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


def load(name: str, dirs: Sequence[Path] = (), _seen: tuple = ()) -> Dict[str, str]:
    """The colors of palette `name`, element -> "#fg,#bg"."""
    name = name.strip().lower()
    if name in _seen:
        raise ValueError(f"palette {name!r}: base loops ({' -> '.join((*_seen, name))})")
    f = _find(name, dirs)
    if f is None:
        raise ValueError(f"unknown palette {name!r} "
                         f"(one of: {', '.join(available(dirs))})")
    return _read(f, dirs, (*_seen, name))


def _read(f: Path, dirs: Sequence[Path] = (), seen: tuple = ()) -> Dict[str, str]:
    settings = config.parse(f.read_text())
    base = settings.pop("base", None)
    colors = load(base, dirs, seen) if base else {}
    for element, value in settings.items():
        colors[element] = _color(str(f), element, value)
    return colors


def newt_colors(cfg: Mapping[str, str], dirs: Sequence[Path] = ()) -> Optional[str]:
    """NEWT_COLORS for the palette and color.* settings in cfg.

    None (no palette, no color.* lines) means whiptail's own colors.
    Raises ValueError on a bad setting.
    """
    lines = {k[len("color."):]: v for k, v in cfg.items() if k.startswith("color.")}
    name = cfg.get("palette", "").strip()
    if not name and not lines:
        return None
    colors = _read(ROOT)
    if name:
        colors.update(load(name, dirs))
    for element, value in lines.items():
        colors[element] = _color("config", element, value)
    return " ".join(f"{e}={c}" for e, c in colors.items())
