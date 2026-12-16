#!/usr/bin/env python3
"""Theme engine for the ponzles installer TUI (design-spec.md v1.0).

Stdlib only. Themed palettes (semantic roles), ANSI helpers with
truecolor / 256 / 16 / plain tiers, a 5-row pixel font for gradient wordmarks,
rounded panels with embedded titles, a full-width status bar, and themed
list rendering. Plain mode (NO_COLOR / non-TTY / --no-color) keeps layout,
box-drawing and glyphs; it only drops color.
"""
import os
import re
import sys

# --------------------------------------------------------------------------
# Theme catalog (design-spec.md section 10). Roles: bg, panel, border, title,
# accent, selected_bg, selected_fg, text, muted, success, error, warning,
# gradient (list of hex stops), gradient_axis ('v'|'h'), deco.
# --------------------------------------------------------------------------

THEMES = {
    "sakura": {
        "bg": "#160d1a", "panel": "#160d1a", "border": "#e0559a",
        "title": "#f7a8c9", "accent": "#ff9ec4",
        "selected_bg": "#e0559a", "selected_fg": "#160d1a",
        "text": "#f2e6ef", "muted": "#9a7f92",
        "success": "#a6e3a1", "error": "#f38ba8", "warning": "#f9e2af",
        "gradient": ["#ff9ec4", "#f7a8c9", "#ffd6e8", "#ffffff"],
        "gradient_axis": "v", "deco": "\u2740 \u2726",
        "mascot": [
            "     \u2584\u2584\u2584     ",
            "   \u2584\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2584 ",
            "  \u2584\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2584",
            "  \u2580\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2580",
            "   \u2580\u2580\u2588\u2588\u2588\u2588\u2588\u2580\u2580 ",
            "     \u2584\u2588\u2588\u2588\u2584   ",
            "     \u2580\u2588\u2588\u2588\u2580   ",
        ],
    },
    "bubblegum": {
        "bg": "#0d0d12", "panel": "#0d0d12", "border": "#4ee1e8",
        "title": "#e64ee1", "accent": "#4ee1e8",
        "selected_bg": "#e64ee1", "selected_fg": "#0d0d12",
        "text": "#e8e8f0", "muted": "#6a6a80",
        "success": "#7ee8a1", "error": "#f06e8e", "warning": "#e8d44e",
        "gradient": ["#4ee1e8", "#7ab8f0", "#e64ee1", "#e8d44e"],
        "gradient_axis": "h", "deco": "\u2726 \u26a1",
        "mascot": [
            "  \u250c\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2510",
            "  \u2502 \u25cb     \u25cb \u2502",
            "  \u2502 \u2584\u2584\u2584\u2584\u2584\u2584\u2584\u2584\u2584 \u2502",
            "  \u2502         \u2502",
            "  \u2514\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2518",
        ],
    },
    "catppuccin": {
        "bg": "#1e1e2e", "panel": "#181825", "border": "#6c7086",
        "title": "#cba6f7", "accent": "#89b4fa",
        "selected_bg": "#cba6f7", "selected_fg": "#1e1e2e",
        "text": "#cdd6f4", "muted": "#a6adc8",
        "success": "#a6e3a1", "error": "#f38ba8", "warning": "#f9e2af",
        "gradient": ["#cba6f7", "#fab387", "#a6e3a1", "#89b4fa"],
        "gradient_axis": "h", "deco": "\u2726 \u2727",
        "mascot": [
            "   /\\_/\\  ",
            "  ( o.o ) ",
            "   > ^ <  ",
        ],
    },
    "tokyo": {
        "bg": "#1a1b26", "panel": "#16161e", "border": "#5f6993",
        "title": "#bb9af7", "accent": "#7aa2f7",
        "selected_bg": "#7aa2f7", "selected_fg": "#1a1b26",
        "text": "#c0caf5", "muted": "#a9b1d6",
        "success": "#9ece6a", "error": "#f7768e", "warning": "#e0af68",
        "gradient": ["#7aa2f7", "#bb9af7", "#73daca"],
        "gradient_axis": "v", "deco": "\u2726 \u2727",
        "mascot": [
            " \u2554\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2557 ",
            " \u2551       \u2551 ",
            " \u2560\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2563 ",
            " \u2551       \u2551 ",
            " \u2551       \u2551 ",
            " \u2551       \u2551 ",
        ],
    },
    "omarchy": {
        "bg": "#111318", "panel": "#111318", "border": "#626b80",
        "title": "#b7a5f7", "accent": "#b9f27c",
        "selected_bg": "#b9f27c", "selected_fg": "#111318",
        "text": "#c8ccd8", "muted": "#6b7280",
        "success": "#b9f27c", "error": "#f06e8e", "warning": "#e0af68",
        "gradient": ["#d7ccff", "#9ecbff", "#7db4f7", "#b7a5f7"],
        "gradient_axis": "v", "deco": "\u2726",
        "mascot": [
            "   \u2584\u2584\u2584\u2584\u2584   ",
            " \u2584\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2584 ",
            " \u2580\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2580 ",
            "   \u2580\u2580\u2580\u2580\u2580   ",
        ],
    },
    "pika": {
        "bg": "#17120a", "panel": "#17120a", "border": "#f7d64e",
        "title": "#f79b4e", "accent": "#f7d64e",
        "selected_bg": "#f79b4e", "selected_fg": "#17120a",
        "text": "#f5ead8", "muted": "#9a8a6a",
        "success": "#a6e3a1", "error": "#e85a4f", "warning": "#f7d64e",
        "gradient": ["#f7d64e", "#f79b4e", "#e85a4f"],
        "gradient_axis": "h", "deco": "\u26a1 \u2726",
        "mascot": [
            "   \u2584\u2588\u2588\u2588   ",
            "  \u2584\u2588\u2588\u2588    ",
            " \u2584\u2588\u2588\u2588\u2588\u2588\u2588\u2588 ",
            "   \u2584\u2588\u2588\u2588   ",
            "  \u2584\u2588\u2588\u2588    ",
            " \u2584\u2588\u2588\u2588     ",
        ],
    },
    "gruvbox": {
        "bg": "#282828", "panel": "#1d2021", "border": "#7c6f64",
        "title": "#fabd2f", "accent": "#fe8019",
        "selected_bg": "#fabd2f", "selected_fg": "#282828",
        "text": "#ebdbb2", "muted": "#928374",
        "success": "#b8bb26", "error": "#fb4934", "warning": "#fabd2f",
        "gradient": ["#fabd2f", "#fe8019", "#b8bb26"],
        "gradient_axis": "v", "deco": "\u2726 \u2727",
        "mascot": [
            "  \u2584\u2584\u2584\u2584\u2584\u2584\u2584  ",
            "  \u2588\u2580\u2580\u2580\u2580\u2580\u2580\u2588  ",
            "  \u2588      \u2588 ",
            "  \u2580\u2580\u2580\u2580\u2580\u2580\u2580\u2580  ",
        ],
    },
    "qwen4": {
        "bg": "#0a0814", "panel": "#0a0814", "border": "#615ced",
        "title": "#a4a2f4", "accent": "#7571f2",
        "selected_bg": "#615ced", "selected_fg": "#0a0814",
        "text": "#e7e5f4", "muted": "#7d78a3",
        "success": "#34d399", "error": "#fb7185", "warning": "#fbbf24",
        "gradient": ["#615ced", "#8884f1", "#a4a2f4", "#d2d0f9"],
        "gradient_axis": "h", "deco": "\u2726 \u2316",
        "mascot": [
            "     \u2597\u259f\u2588\u2599\u2596     ",
            "   \u2597\u259f\u2588\u2588\u2588\u2588\u2588\u2599\u2596   ",
            "  \u2597\u2588\u2588\u2588\u2588\u2588\u2580\u2580\u259f\u2588\u2599  ",
            "  \u259d\u2588\u2588\u2588\u2588\u2588\u258c\u2597\u2588\u2588\u2598  ",
            "   \u259d\u2580\u2588\u2588\u2588\u2588\u258c\u2588\u2588   ",
            "    \u2597\u259f\u2588\u2588\u2588\u2588\u2598    ",
            "     \u259d\u2580\u2580\u2580      ",
        ],
    },
    "nord": {
        "bg": "#2e3440", "panel": "#272c36", "border": "#7583a2",
        "title": "#88c0d0", "accent": "#88c0d0",
        "selected_bg": "#88c0d0", "selected_fg": "#2e3440",
        "text": "#eceff4", "muted": "#7b88a1",
        "success": "#a3be8c", "error": "#bf616a", "warning": "#ebcb8b",
        "gradient": ["#88c0d0", "#81a1c1", "#5e81ac"],
        "gradient_axis": "v", "deco": "\u2744 \u2726",
        "mascot": [
            "   \u2572 \u2502 \u2571   ",
            "    \u2572\u2502\u2571    ",
            "\u2500\u2500\u2500\u2500\u2500\u2588\u2500\u2500\u2500\u2500\u2500",
            "    \u2571\u2502\u2572    ",
            "   \u2571 \u2502 \u2572   ",
        ],
    },
    "dracula": {
        "bg": "#282a36", "panel": "#21222c", "border": "#6d7cb5",
        "title": "#bd93f9", "accent": "#ff79c6",
        "selected_bg": "#ff79c6", "selected_fg": "#282a36",
        "text": "#f8f8f2", "muted": "#7985b3",
        "success": "#50fa7b", "error": "#ff5555", "warning": "#f1fa8c",
        "gradient": ["#bd93f9", "#ff79c6", "#8be9fd"],
        "gradient_axis": "v", "deco": "\u2726 \u26a1",
        "mascot": [
            "   \u2584\u2584   \u2584\u2584   ",
            "  \u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588  ",
            "  \u2588\u2580\u2580\u2580\u2580\u2580\u2580\u2580\u2588  ",
            "  \u2588\u2580\u2580\u2580\u2580\u2580\u2580\u2580\u2588  ",
            "   \u2588\u2580\u2580\u2580\u2580\u2580\u2588   ",
            "    \u2580\u2580\u2580\u2580\u2580    ",
        ],
    },
    "monokai": {
        "bg": "#272822", "panel": "#1e1f1a", "border": "#75715e",
        "title": "#e6db74", "accent": "#a6e22e",
        "selected_bg": "#f92672", "selected_fg": "#272822",
        "text": "#f8f8f2", "muted": "#75715e",
        "success": "#a6e22e", "error": "#f92672", "warning": "#fd971f",
        "gradient": ["#66d9ef", "#a6e22e", "#e6db74", "#f92672"],
        "gradient_axis": "h", "deco": "\u25c6 \u25c7",
        "mascot": [
            "      (  )   (  ",
            "       ( )   ( )",
            "      ( )   ( ) ",
            "    \u250c\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2510",
            "    \u2502 \u2588\u2588\u2588\u2588\u2588\u2588\u2588 \u2502\u2510",
            "    \u2502 \u2588\u2588\u2588\u2588\u2588\u2588\u2588 \u2502\u2518",
            "    \u2514\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2518",
        ],
    },
    "rose-pine": {
        "bg": "#191724", "panel": "#1f1d2e", "border": "#6e6a86",
        "title": "#9ccfd8", "accent": "#c4a7e7",
        "selected_bg": "#c4a7e7", "selected_fg": "#191724",
        "text": "#e0def4", "muted": "#908caa",
        "success": "#9ccfd8", "error": "#eb6f92", "warning": "#f6c177",
        "gradient": ["#c4a7e7", "#ebbcba", "#9ccfd8"],
        "gradient_axis": "h", "deco": "\u273f \u2740",
        "mascot": [
            "    \\ | /    ",
            "   --(*)--   ",
            "    / | \\    ",
            "      |      ",
            "      |      ",
            "     \\|/     ",
        ],
    },
}

VIBES = {
    "sakura": "pink pixel bloom on deep plum-black; cute, high-contrast",
    "bubblegum": "cyan/magenta/yellow neon on near-black; electric and playful",
    "catppuccin": "mocha pastel; warm, soothing, polished dev-tool",
    "tokyo": "Tokyo Night blue/purple; calm, precise, professional",
    "omarchy": "lime on black with sky-blue wordmark; minimal, one loud accent",
    "pika": "yellow/orange/red electric; loud, fun, maximum energy",
    "gruvbox": "retro amber on warm dark brown; earthy",
    "qwen4": "Qwen violet on deep indigo-black; brand-true electric ramp, pinwheel mascot",
    "nord": "arctic frost on polar-night blue; calm, clean, Scandinavian",
    "dracula": "classic vampire purple/pink/cyan on night purple; iconic, gothic-cool",
    "monokai": "iconic editor palette: neon green/pink/yellow on warm charcoal; code-native",
    "rose-pine": "muted iris/rose/foam on deep plum; calm, warm, quiet-luxury",
}

REQUIRED_ROLES = (
    "bg", "panel", "border", "title", "accent", "selected_bg", "selected_fg",
    "text", "muted", "success", "error", "warning", "gradient",
    "gradient_axis", "deco", "mascot",
)

DEFAULT_THEME = "sakura"
MAX_WIDTH = 100

# xterm-256 palette (indices 0..255) for the 256-color tier.
_ANSI256 = []
for _r in range(6):
    for _g in range(6):
        for _b in range(6):
            _ANSI256.append((55 + 40 * _r, 55 + 40 * _g, 55 + 40 * _b))
for _i in range(24):
    _v = _i * 10
    _ANSI256.append((_v, _v, _v))
# 16 basic ANSI colors (for the 16-color tier), in xterm order.
_BASIC16 = [
    "#000000", "#800000", "#008000", "#808000",
    "#000080", "#800080", "#008080", "#c0c0c0",
    "#808080", "#ff0000", "#00ff00", "#ffff00",
    "#0000ff", "#ff00ff", "#00ffff", "#ffffff",
]
# 16-color tier: map every role hex to the nearest basic color.
_NEAREST16 = {}


def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def _nearest(rgb, palette):
    best, best_d = None, None
    for cand in palette:
        d = sum((a - b) ** 2 for a, b in zip(rgb, cand))
        if best_d is None or d < best_d:
            best, best_d = cand, d
    return best


def _nearest_idx(rgb, palette):
    best_i, best_d = 0, None
    for i, cand in enumerate(palette):
        d = sum((a - b) ** 2 for a, b in zip(rgb, cand))
        if best_d is None or d < best_d:
            best_i, best_d = i, d
    return best_i


# --------------------------------------------------------------------------
# Color tier detection
# --------------------------------------------------------------------------

def _enable_vt():
    """Enable VT escape processing on the Windows console. True if ok."""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if not kernel32.SetConsoleMode(handle, mode.value | 0x0004):
            return False
        return True
    except Exception:
        return False


def detect_tier(force_plain=False, stream=None):
    """Return 'truecolor' | '256' | '16' | 'plain'."""
    if force_plain:
        return "plain"
    if os.environ.get("NO_COLOR"):
        return "plain"
    stream = stream if stream is not None else sys.stdout
    try:
        if not stream.isatty():
            return "plain"
    except Exception:
        return "plain"
    if os.environ.get("WT_SESSION"):
        return "truecolor"  # Windows Terminal supports 24-bit
    if os.name == "nt":
        return "truecolor" if _enable_vt() else "16"
    term = (os.environ.get("TERM") or "").lower()
    if term in ("", "dumb"):
        return "16"
    if "256color" in term or "truecolor" in term or "24bit" in term:
        return "truecolor"
    return "16"


# --------------------------------------------------------------------------
# ANSI helpers
# --------------------------------------------------------------------------

class Renderer:
    """Resolves semantic roles to ANSI sequences for one color tier."""

    def __init__(self, theme, tier):
        self.theme = theme
        self.tier = tier
        self._cache = {}
        self._basic = [_hex_to_rgb(h) for h in _BASIC16]

    # -- color encoding ----------------------------------------------------
    def _fg_code(self, hexv):
        if hexv in self._cache:
            return self._cache[hexv]
        if self.tier == "truecolor":
            code = "38;2;%d;%d;%d" % _hex_to_rgb(hexv)
        elif self.tier == "256":
            code = "38;5;%d" % _nearest_idx(_hex_to_rgb(hexv), _ANSI256)
        else:
            i = _nearest_idx(_hex_to_rgb(hexv), self._basic)
            code = str(30 + i) if i < 8 else str(90 + i - 8)
        self._cache[hexv] = code
        return code

    def _bg_code(self, hexv):
        if hexv in self._cache:
            return self._cache[hexv]
        if self.tier == "truecolor":
            code = "48;2;%d;%d;%d" % _hex_to_rgb(hexv)
        elif self.tier == "256":
            code = "48;5;%d" % _nearest_idx(_hex_to_rgb(hexv), _ANSI256)
        else:
            i = _nearest_idx(_hex_to_rgb(hexv), self._basic)
            code = str(40 + i) if i < 8 else str(100 + i - 8)
        self._cache[hexv] = code
        return code

    # -- public helpers ----------------------------------------------------
    def fg(self, hexv, text):
        if self.tier == "plain" or not hexv:
            return text
        return "\x1b[%sm%s\x1b[0m" % (self._fg_code(hexv), text)

    def bg(self, hexv, text):
        if self.tier == "plain" or not hexv:
            return text
        return "\x1b[%sm%s\x1b[0m" % (self._bg_code(hexv), text)

    def bold(self, text):
        if self.tier == "plain":
            return text
        return "\x1b[1m%s\x1b[0m" % text

    def reset(self):
        return "" if self.tier == "plain" else "\x1b[0m"

    def role(self, name, text):
        """Render text in a semantic role color."""
        hexv = self.theme.get(name)
        if not isinstance(hexv, str):
            return text
        return self.fg(hexv, text)


# --------------------------------------------------------------------------
# Width helpers (ANSI-aware)
# --------------------------------------------------------------------------

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(s):
    return _ANSI_RE.sub("", s)


def visible_width(s):
    """Character count of visible text: ANSI stripped, every char width 1."""
    return len(strip_ansi(s))


def clip(s, width):
    """Clip visible text to width columns, keeping ANSI sequences."""
    out, count, i, n = [], 0, 0, len(s)
    while i < n and count < width:
        if s[i] == "\x1b":
            m = _ANSI_RE.match(s, i)
            if m:
                out.append(m.group(0))
                i = m.end()
                continue
        out.append(s[i])
        count += 1
        i += 1
    if i < n and "\x1b" in s:
        out.append("\x1b[0m")
    return "".join(out)


def pad(s, width):
    """Pad visible text with spaces to exactly width columns."""
    gap = width - visible_width(s)
    return s + " " * gap if gap > 0 else clip(s, width)


# --------------------------------------------------------------------------
# Gradient interpolation
# --------------------------------------------------------------------------

def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def gradient_color(stops, t):
    """Interpolate a list of hex stops at position t in [0, 1]."""
    rgb = [_hex_to_rgb(h) for h in stops]
    if len(rgb) == 1:
        return rgb[0]
    t = max(0.0, min(1.0, t))
    seg = t * (len(rgb) - 1)
    i = min(int(seg), len(rgb) - 2)
    return _lerp(rgb[i], rgb[i + 1], seg - i)


# --------------------------------------------------------------------------
# Pixel font (5 rows) + wordmark
# --------------------------------------------------------------------------

_FONT = {
    "A": ["01110", "10001", "11111", "10001", "10001"],
    "B": ["11110", "10001", "11110", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "11110", "10000", "11111"],
    "F": ["11111", "10000", "11110", "10000", "10000"],
    "G": ["01111", "10000", "10011", "10001", "01111"],
    "H": ["10001", "10001", "11111", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "11111"],
    "J": ["11111", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "11100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001"],
    "O": ["01110", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "11110", "10000", "10000"],
    "Q": ["01110", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "11110", "10010", "10001"],
    "S": ["01111", "10000", "01110", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10101", "11011", "10001"],
    "X": ["10001", "01010", "00100", "01010", "10001"],
    "Y": ["10001", "01010", "00100", "00100", "00100"],
    "Z": ["11111", "00010", "00100", "01000", "11111"],
    "0": ["01110", "10011", "10101", "11001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "01110"],
    "2": ["11110", "00001", "01110", "10000", "11111"],
    "3": ["11110", "00001", "01110", "00001", "11110"],
    "4": ["10010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "11110"],
    "6": ["01110", "10000", "11110", "10001", "01110"],
    "7": ["11111", "00010", "00100", "01000", "01000"],
    "8": ["01110", "10001", "01110", "10001", "01110"],
    "9": ["01110", "10001", "01111", "00001", "01110"],
    " ": ["00000", "00000", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00100"],
    "-": ["00000", "00000", "11111", "00000", "00000"],
    "!": ["00100", "00100", "00100", "00000", "00100"],
    "?": ["01110", "10001", "00110", "00000", "00100"],
    ":": ["00000", "00100", "00000", "00100", "00000"],
    "/": ["00001", "00010", "00100", "01000", "10000"],
}

WORDMARK = "PONZLES"


def wordmark(text, theme, renderer=None):
    """Render text as a 5-row pixel wordmark (list of 5 strings).

    Each glyph is a 5x5 block from _FONT (rows of 5 chars). Lit cells render
    as filled blocks colored by the theme gradient: per row when axis is 'v',
    per column when 'h'. Letters are separated by 1 blank column. In plain
    mode the glyphs are returned without ANSI. The caller centers the result.

    Width safety: the pixel font needs wordmark_width(text) = n*6-1 columns
    (n glyphs of 5 columns + 1 separator column between them). When that
    exceeds MAX_WIDTH (100) the pixel font is NOT rendered — instead a
    graceful fallback is returned: the text as a single line, colored via
    the theme title role (or plain text without a renderer), clipped to
    <= MAX_WIDTH columns. The fallback list has 1 row; callers already
    handle variable-length results (center_lines/extend).
    """
    text = text.upper()
    text = "".join(c if c in _FONT else "?" for c in text)
    glyphs = [_FONT[c] for c in text]
    # Build a column-major grid: each glyph is 5 columns wide; 1 blank column
    # between glyphs. cell[x][y] holds the gradient t or None.
    n = len(glyphs)
    total_cols = n * 5 + max(0, n - 1)
    if wordmark_width(text) > MAX_WIDTH:
        # Graceful fallback: single themed line, clipped to the cap. The
        # caller centers/clips as usual; plain tier emits no ANSI.
        if renderer is not None:
            return [clip(renderer.role("title", text), MAX_WIDTH)]
        return [clip(text, MAX_WIDTH)]
    # gradient position per absolute column x (for axis 'h')
    stops = theme.get("gradient") or ["#ffffff"]
    axis = theme.get("gradient_axis", "v")
    r = renderer or Renderer(theme, detect_tier())
    rows = []
    for y in range(5):
        parts = []
        x = 0
        for gi, glyph in enumerate(glyphs):
            rowstr = glyph[y]  # 5 chars
            for cx in range(5):
                if rowstr[cx] == "1":
                    t = (y / 4.0) if axis == "v" else (x / max(1, total_cols - 1))
                    hexv = _rgb_to_hex(gradient_color(stops, t))
                    parts.append(r.fg(hexv, "\u2588"))
                else:
                    parts.append(" ")
                x += 1
            if gi < n - 1:
                parts.append(" ")  # 1-column separator
                x += 1
        rows.append("".join(parts))
    return rows


def wordmark_width(text):
    """Visible width of the pixel wordmark for text.

    Every character maps to a glyph (chars outside the font render as '?'),
    each 5 columns wide, with 1 separator column between glyphs: n*6-1 for
    n >= 1 glyphs, 0 for empty text. Same formula wordmark() renders with.
    """
    n = len(text.upper())
    return n * 5 + max(0, n - 1)


def center_lines(lines, width):
    """Center each line within width columns (plain or ANSI-aware)."""
    out = []
    for ln in lines:
        gap = width - visible_width(ln)
        left = max(0, gap // 2)
        out.append(" " * left + ln)
    return out


def mascot_lines(theme, renderer=None, color_role="accent"):
    """Render the theme mascot as a list of colored lines.

    Each mascot row is colored with the theme's accent role (or the given
    role). Plain mode returns the rows unchanged. The caller positions them.
    Returns [] if the theme has no mascot.
    """
    mascot = theme.get("mascot")
    if not mascot:
        return []
    r = renderer or Renderer(theme, detect_tier())
    if r.tier == "plain":
        return list(mascot)
    hexv = theme.get(color_role) or theme.get("accent")
    return [r.fg(hexv, ln) for ln in mascot]


def deco_divider(theme, renderer=None, width=MAX_WIDTH):
    """Themed deco divider line for the header (round 013).

    A box-drawing fill line with the theme's deco glyphs centered in it,
    e.g. '\u2500\u2500\u2500 \u2740 \u2726 \u2500\u2500\u2500'. Appended under the
    mascot on every screen (tui.header_lines ends with it). Plain mode
    keeps the glyphs and layout, drops color (no ANSI). Always returns
    exactly one line whose visible width is <= width. Missing/empty deco
    falls back to a plain fill line.
    """
    r = renderer or Renderer(theme, detect_tier())
    glyphs = " ".join((theme.get("deco") or "").split())
    mid = (" " + glyphs + " ") if glyphs else ""
    fill = max(0, width - visible_width(mid))
    left = fill // 2
    right = fill - left
    if r.tier == "plain":
        return clip("\u2500" * left + mid + "\u2500" * right, width)
    body = (r.fg(theme.get("muted") or theme["border"], "\u2500" * left)
            + r.fg(theme["title"], mid)
            + r.fg(theme.get("muted") or theme["border"], "\u2500" * right))
    return clip(body, width)


# --------------------------------------------------------------------------
# Panel (rounded box, embedded title)
# --------------------------------------------------------------------------

def panel(title, lines, theme, width, renderer=None):
    """Rounded panel: exactly `width` columns, title embedded in top border.

    Plain mode keeps the box-drawing glyphs and layout, drops color.
    """
    r = renderer or Renderer(theme, detect_tier())
    inner = max(0, width - 2)
    title = title if title else ""
    if len(title) > inner - 4:
        title = clip(title, max(0, inner - 4))
    border = theme["border"]
    tcol = theme["title"]
    # top border: ╭─ Title ───╮  (one space each side of the title, bold)
    fill = max(0, inner - len(title) - 3)
    title_str = r.bold(r.fg(tcol, title)) if r.tier != "plain" else title
    top = (r.fg(border, "\u256d\u2500") + " "
           + title_str + " "
           + r.fg(border, "\u2500" * fill + "\u256e"))
    body = theme.get("panel") or theme["bg"]
    out = [top]
    for ln in lines:
        content = pad(clip(ln, inner - 2), inner - 2)
        if r.tier != "plain":
            content = r.bg(body, " " + content + " ")
        else:
            content = " " + content + " "
        out.append(r.fg(border, "\u2502") + content + r.fg(border, "\u2502"))
    out.append(r.fg(border, "\u2570" + "\u2500" * inner + "\u256f"))
    return out


# --------------------------------------------------------------------------
# Status bar
# --------------------------------------------------------------------------

def status_bar(left, right, theme, width, renderer=None):
    """Full-width status line: accent left, muted right, joined with '─'."""
    r = renderer or Renderer(theme, detect_tier())
    deco = (theme.get("deco") or "").split()
    lcap = deco[0] + " " if deco else ""
    rcap = " " + deco[-1] if len(deco) > 1 else ""
    ltxt = lcap + left
    rtxt = right + rcap
    max_right = max(0, width - visible_width(ltxt) - 5)
    rtxt = clip(rtxt, max_right)
    gap = width - visible_width(ltxt) - visible_width(rtxt) - 2
    if gap < 1:
        line = clip(ltxt + " " + rtxt, width)
        return r.fg(theme["accent"], line) if r.tier != "plain" else line
    line = ltxt + " " + "\u2500" * gap + " " + rtxt
    if r.tier == "plain":
        return clip(line, width)
    return (r.fg(theme["accent"], ltxt)
            + r.fg(theme["muted"], " " + "\u2500" * gap + " ")
            + r.fg(theme["muted"], rtxt))


# --------------------------------------------------------------------------
# List rendering
# --------------------------------------------------------------------------

def render_list(items, idx, theme, render_fn, arrows, width=MAX_WIDTH,
                renderer=None):
    """Render a selectable list.

    Arrow mode: the selected row gets a '▸' cursor and bold accent text;
    unselected rows are rendered in the theme text color. No full-width
    reverse-video bar (that read as a rendering glitch). Number mode: rows
    numbered '1) 2) ...' in the accent color, no cursor.
    """
    r = renderer or Renderer(theme, detect_tier())
    out = []
    for i, item in enumerate(items):
        text = render_fn(item, i == idx)
        if arrows:
            if i == idx:
                cursor = r.fg(theme["accent"], "▸")
                row = cursor + " " + r.bold(r.fg(theme["accent"], text))
            else:
                row = "  " + r.fg(theme["text"], text)
            out.append(pad(row, width))
        else:
            num = r.fg(theme["accent"], "%d)" % (i + 1))
            out.append(num + " " + r.fg(theme["text"], text))
    return out


def get_theme(name=None):
    """Resolve a theme by name (case-insensitive), falling back to default."""
    if name:
        key = str(name).strip().lower()
        if key in THEMES:
            return key, THEMES[key]
    return DEFAULT_THEME, THEMES[DEFAULT_THEME]