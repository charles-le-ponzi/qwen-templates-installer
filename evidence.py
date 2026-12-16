#!/usr/bin/env python3
"""Deterministic evidence PNGs: one themed frame per theme, via Pillow.

preview.render_frame(name, theme, 'truecolor') is the SINGLE source of
truth for frame content (wordmark, subtitle, mascot, deco divider, panel,
status bar). This module only parses its ANSI SGR spans — exactly like
preview.html_escape_line (38;2;r;g;b fg, 48;2;r;g;b bg, 1 bold, 0 reset) —
and paints them onto the theme bg with a fixed monospace cell grid.

Font: DejaVu Sans Mono (regular + bold faces). It is the only system
monospace TTF covering every glyph the themed frames use (box drawing,
block elements, geometric shapes, dingbats, snowflake, flower, lightning).
U+2316 (qwen4 deco) is missing from DejaVu Sans Mono; it falls back to
Segoe UI Symbol, drawn centered in its cell. Missing fonts raise loudly.

Determinism: fixed font size, fixed cell grid, fixed padding, no metadata
chunks in the PNG => identical bytes on every run on this machine.

Run:  python evidence.py   -> previews/evidence/<theme>.png for every theme
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import themes as T  # noqa: E402
import preview as P  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "previews", "evidence")

# --- fixed layout constants (determinism) ---------------------------------
FONT_SIZE = 16          # px
CELL_W = 10             # px per column (>= measured advance of DejaVu Mono)
LINE_H = 20             # px per row
PAD = 16                # px image padding on every side

FONT_PATH = "C:/Windows/Fonts/DejaVuSansMono.ttf"
BOLD_PATH = "C:/Windows/Fonts/DejaVuSansMono-Bold.ttf"
FALLBACK_PATH = "C:/Windows/Fonts/seguisym.ttf"  # only for U+2316

_SGR_RE = re.compile(r"\x1b\[([0-9;]*)m")
_hex2rgb = lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))


def _ensure_fonts():
    missing = [p for p in (FONT_PATH, BOLD_PATH, FALLBACK_PATH)
               if not os.path.exists(p)]
    if missing:
        raise RuntimeError("evidence.py needs these font files: "
                           + ", ".join(missing))
    if ImageFont.truetype(FONT_PATH, FONT_SIZE).getlength("M") > CELL_W:
        raise RuntimeError("CELL_W too small for the font advance")
    return (ImageFont.truetype(FONT_PATH, FONT_SIZE),
            ImageFont.truetype(BOLD_PATH, FONT_SIZE),
            ImageFont.truetype(FALLBACK_PATH, FONT_SIZE))


_REG, _BOLD, _FALLBACK = None, None, None
_font_cache = {}   # (ch, bold) -> font object


def _mask(im):
    """Pixel list of a 1-bit mask image (Pillow 13+ API, with fallback)."""
    getter = getattr(im, "get_flattened_data", None)
    return list(getter() if getter else im.getdata())


def _notdef(font):
    """Mask of the font's .notdef glyph, for coverage detection."""
    im = Image.new("1", (CELL_W + 8, LINE_H + 8), 0)
    ImageDraw.Draw(im).text((4, 4), "\uffff", font=font, fill=1)
    return _mask(im)


def _has_glyph(font, ch):
    im = Image.new("1", (CELL_W + 8, LINE_H + 8), 0)
    ImageDraw.Draw(im).text((4, 4), ch, font=font, fill=1)
    m = _mask(im)
    return any(m) and m != _notdef(font)


def pick_font(ch, bold):
    """Regular/bold DejaVu face; Segoe UI Symbol fallback for missing glyphs."""
    global _REG, _BOLD, _FALLBACK
    key = (ch, bold)
    if key in _font_cache:
        return _font_cache[key]
    if _REG is None:
        _REG, _BOLD, _FALLBACK = _ensure_fonts()
    for f in ((_BOLD if bold else _REG), _REG, _FALLBACK):
        if _has_glyph(f, ch):
            _font_cache[key] = f
            return f
    _font_cache[key] = _REG
    return _REG


def parse_spans(line):
    """Split an ANSI truecolor line into (text, fg, bg, bold) spans.

    Mirrors preview.html_escape_line's SGR handling: 38;2;r;g;b sets fg,
    48;2;r;g;b sets bg, 1 sets bold, 0 resets everything.
    """
    spans = []
    fg = bg = None
    bold = False
    pos = 0
    for m in _SGR_RE.finditer(line):
        if m.start() > pos:
            spans.append((line[pos:m.start()], fg, bg, bold))
        params = m.group(1).split(";")
        i = 0
        while i < len(params):
            c = params[i]
            if c == "38" and i + 4 <= len(params) and params[i + 1] == "2":
                fg = (int(params[i + 2]), int(params[i + 3]), int(params[i + 4]))
                i += 4
            elif c == "48" and i + 4 <= len(params) and params[i + 1] == "2":
                bg = (int(params[i + 2]), int(params[i + 3]), int(params[i + 4]))
                i += 4
            elif c == "1":
                bold = True
                i += 1
            elif c == "0":
                fg = bg = None
                bold = False
                i += 1
            else:
                i += 1
        pos = m.end()
    if pos < len(line):
        spans.append((line[pos:], fg, bg, bold))
    return spans


def render_png(name, theme):
    """Render the representative frame for one theme to PNG bytes."""
    lines = P.render_frame(name, theme, "truecolor")
    cols = max(T.visible_width(ln) for ln in lines)
    rows = len(lines)
    default_fg = _hex2rgb(theme["text"])
    img = Image.new("RGB", (PAD * 2 + cols * CELL_W, PAD * 2 + rows * LINE_H),
                    _hex2rgb(theme["bg"]))
    draw = ImageDraw.Draw(img)
    for y, ln in enumerate(lines):
        x = 0
        for text, fg, bg, bold in parse_spans(ln):
            for ch in text:
                cx = PAD + x * CELL_W
                cy = PAD + y * LINE_H
                if bg is not None:
                    draw.rectangle([cx, cy, cx + CELL_W - 1, cy + LINE_H - 1],
                                   fill=bg)
                if ch != " ":
                    f = pick_font(ch, bold)
                    fill = fg if fg is not None else default_fg
                    if f is _FALLBACK:
                        # proportional fallback: center the glyph in the cell
                        w = f.getlength(ch)
                        draw.text((cx + (CELL_W - w) / 2, cy), ch,
                                  font=f, fill=fill, anchor="la")
                    else:
                        draw.text((cx, cy), ch, font=f, fill=fill, anchor="la")
                x += 1
    buf = io.BytesIO()
    img.save(buf, "PNG")  # no metadata => deterministic bytes
    return buf.getvalue()


def verify(path):
    """Smoke-check a written evidence PNG: non-trivial, not blank."""
    with open(path, "rb") as fh:
        data = fh.read()
    assert len(data) > 5 * 1024, f"{path}: {len(data)} bytes (<= 5KB)"
    img = Image.open(io.BytesIO(data))
    colors = img.getcolors(maxcolors=1_000_000)
    assert colors and len(colors) > 50, f"{path}: only {len(colors or [])} colors"
    return len(data), len(colors)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, theme in T.THEMES.items():
        data = render_png(name, theme)
        path = os.path.join(OUT_DIR, f"{name}.png")
        with open(path, "wb") as fh:
            fh.write(data)
        n_bytes, n_colors = verify(path)
        print(f"{name:<12} {path}  ({n_bytes} bytes, {n_colors} colors)")
    print(f"\nWrote {len(T.THEMES)} evidence PNGs to {OUT_DIR}")


if __name__ == "__main__":
    main()