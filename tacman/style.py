"""Colors and the startup banner for the interactive menu.

Only the menu uses this. The JSON commands never print colors or a banner.

Colors are used only when output goes to a real terminal. They are switched off
by the NO_COLOR environment variable (https://no-color.org), by TERM=dumb, or by
`tacman menu --no-color`. The banner fades between three colors; pick them with
TACMAN_THEME=neon (default), matrix or sunset.
"""
from __future__ import annotations

import re
import sys
from typing import List, Mapping, Optional, Tuple

RGB = Tuple[int, int, int]
RESET = "\x1b[0m"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

# role -> (true color, bold?, plain 16-color code for old terminals)
ROLES = {
    "title":   ((0, 229, 255), True, "36"),     # cyan
    "heading": ((200, 120, 255), True, "35"),   # purple
    "number":  ((125, 133, 144), False, "90"),  # grey
    "dim":     ((125, 133, 144), False, "90"),
    "soft":    ((170, 178, 189), False, "37"),  # light grey
    "sudo":    ((255, 200, 60), False, "33"),   # yellow: needs your password
    "warn":    ((255, 200, 60), True, "33"),
    "risky":   ((255, 85, 85), True, "31"),     # red: dangerous
    "fail":    ((255, 85, 85), True, "31"),
    "ok":      ((80, 220, 120), True, "32"),    # green: worked
    "bold":    (None, True, ""),
}

THEMES = {
    "neon":   [(0, 229, 255), (64, 128, 255), (180, 80, 255)],
    "matrix": [(120, 255, 170), (0, 230, 118), (0, 160, 90)],
    "sunset": [(255, 214, 0), (255, 120, 0), (240, 50, 130)],
}
DEFAULT_THEME = "neon"

BANNER = [
    "████████╗ █████╗  ██████╗███╗   ███╗ █████╗ ███╗   ██╗",
    "╚══██╔══╝██╔══██╗██╔════╝████╗ ████║██╔══██╗████╗  ██║",
    "   ██║   ███████║██║     ██╔████╔██║███████║██╔██╗ ██║",
    "   ██║   ██╔══██║██║     ██║╚██╔╝██║██╔══██║██║╚██╗██║",
    "   ██║   ██║  ██║╚██████╗██║ ╚═╝ ██║██║  ██║██║ ╚████║",
    "   ╚═╝   ╚═╝  ╚═╝ ╚═════╝╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝",
]
SOLID = "█"


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def rgb_to_256(r: int, g: int, b: int) -> int:
    """Nearest color in the 256-color palette (for terminals without true color)."""
    if abs(r - g) < 10 and abs(g - b) < 10:  # a grey
        if r < 8:
            return 16
        if r > 248:
            return 231
        return 232 + round((r - 8) / 247 * 24)
    return 16 + 36 * round(r / 255 * 5) + 6 * round(g / 255 * 5) + round(b / 255 * 5)


class Style:
    """paint(text, role) wraps text in color codes, or returns it unchanged when
    colors are off, so the same code prints both the colored and the plain menu."""

    def __init__(self, enabled: bool = False, depth: int = 4):
        self.enabled = enabled
        self.depth = depth  # 24 = true color, 8 = 256 colors, 4 = basic 16 colors

    def _foreground(self, rgb: RGB, basic: str) -> str:
        if self.depth >= 24:
            return "38;2;%d;%d;%d" % rgb
        if self.depth >= 8:
            return "38;5;%d" % rgb_to_256(*rgb)
        return basic

    def _wrap(self, text: str, codes: List[str]) -> str:
        codes = [c for c in codes if c]
        return "\x1b[" + ";".join(codes) + "m" + text + RESET if codes else text

    def paint(self, text: str, role: str) -> str:
        if not self.enabled or not text:
            return text
        rgb, bold, basic = ROLES[role]
        codes = ["1"] if bold else []
        if rgb is not None:
            codes.append(self._foreground(rgb, basic))
        return self._wrap(text, codes)

    def paint_rgb(self, text: str, rgb: RGB, bold: bool = False, basic: str = "36") -> str:
        if not self.enabled or not text:
            return text
        return self._wrap(text, (["1"] if bold else []) + [self._foreground(rgb, basic)])


PLAIN = Style(False)


def color_enabled(stream, env: Mapping[str, str], no_color: bool = False) -> bool:
    if no_color or env.get("NO_COLOR") or env.get("TERM") == "dumb":
        return False
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


def color_depth(env: Mapping[str, str]) -> int:
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return 24
    if "256color" in env.get("TERM", ""):
        return 8
    return 4


def make_style(stream, env: Mapping[str, str], no_color: bool = False) -> Style:
    if not color_enabled(stream, env, no_color):
        return PLAIN
    return Style(True, color_depth(env))


def can_encode(stream, text: str) -> bool:
    """False when the terminal's text encoding can't show these characters."""
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def _blend(c1: RGB, c2: RGB, t: float) -> RGB:
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))  # type: ignore[return-value]


def _fade(stops: List[RGB], t: float) -> RGB:
    if t <= 0.5:
        return _blend(stops[0], stops[1], t * 2)
    return _blend(stops[1], stops[2], (t - 0.5) * 2)


def banner_lines(style: Style, stream=None, env: Optional[Mapping[str, str]] = None) -> List[str]:
    """The TACMAN banner: block letters with a darker shadow, color-faded left to
    right. Plain when colors are off; a simple word if the terminal can't show blocks."""
    stream = stream if stream is not None else sys.stdout
    if not can_encode(stream, "\n".join(BANNER)):
        return [style.paint("TACMAN", "title")]
    if not style.enabled:
        return list(BANNER)
    theme = ((env or {}).get("TACMAN_THEME") or DEFAULT_THEME).lower()
    stops = THEMES.get(theme, THEMES[DEFAULT_THEME])
    width = max(len(line) for line in BANNER)
    lines = []
    for line in BANNER:
        pieces = []
        for i, ch in enumerate(line):
            if ch == " ":
                pieces.append(ch)
                continue
            rgb = _fade(stops, i / (width - 1))
            if ch == SOLID:
                pieces.append(style.paint_rgb(ch, rgb, bold=True))
            else:  # the shadow strokes: same hue, darker, so the letters look raised
                pieces.append(style.paint_rgb(ch, tuple(int(v * 0.55) for v in rgb), basic="36"))  # type: ignore[arg-type]
        lines.append("".join(pieces))
    return lines
