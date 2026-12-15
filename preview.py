#!/usr/bin/env python3
"""Render one representative themed frame per theme (plain + styled HTML).

Stdlib only. Writes previews/<theme>.txt (plain, no ANSI) and
previews/<theme>.html (styled <pre> with inline colors on a dark bg,
monospace) so a human or agent can screenshot them.

Run:  python preview.py
"""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import themes as T  # noqa: E402

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "previews")
WIDTH = 100

# Representative content for the preview frame (a list screen + status bar).
ITEMS = [
    "Qwen 3.5 / 3.8 family  (ponzles/qwen3.8-27b)",
    "Qwen 4 family  (ponzles/qwen4-35b-a3b)",
    "Qwen 4 30B-A3B  (unsloth)  (17.6B)",
]


def render_frame(name, theme, tier):
    """Build the list of frame lines for one theme at one color tier."""
    r = T.Renderer(theme, tier)
    lines = []
    wm = T.wordmark(T.WORDMARK, theme, r)
    lines.extend(T.center_lines(wm, WIDTH))
    sub = r.role("muted", "ponzles chat-template packs - CapLift installer")
    lines.append(T.center_lines([sub], WIDTH)[0])
    # Mascot motif centered below the subtitle.
    mascot = T.mascot_lines(theme, r)
    if mascot:
        lines.extend(T.center_lines(mascot, WIDTH))
    # Themed deco divider under the mascot (round 013), mirroring
    # tui.header_lines() so previews stay in sync with the real frames.
    lines.append(T.deco_divider(theme, r, WIDTH))
    lines.append("")
    lines.extend(T.panel("Step 1/3 - Which template family?",
                         T.render_list(ITEMS, 0, theme,
                                       lambda it, sel: it, True,
                                       WIDTH - 4, r),
                         theme, WIDTH, r))
    lines.append(T.status_bar("step 1/3 - family", "up/down move - Enter select - q cancel",
                              theme, WIDTH, r))
    return lines


def html_escape_line(line):
    """HTML-escape a line, keeping existing ANSI sequences as spans."""
    # Split on ANSI sequences, escape the text parts, re-wrap colors.
    import re
    parts = re.split(r"(\x1b\[[0-9;]*m)", line)
    out = []
    for p in parts:
        if p.startswith("\x1b["):
            params = p[2:-1].split(";")
            styles = []
            i = 0
            while i < len(params):
                c = params[i]
                if c == "38" and i + 1 < len(params) and params[i + 1] == "2":
                    styles.append(f"color:rgb({params[i+2]},{params[i+3]},{params[i+4]})")
                    i += 4
                elif c == "48" and i + 1 < len(params) and params[i + 1] == "2":
                    styles.append(f"background-color:rgb({params[i+2]},{params[i+3]},{params[i+4]})")
                    i += 4
                elif c == "1":
                    styles.append("font-weight:bold")
                    i += 1
                elif c == "0":
                    styles = []
                    i += 1
                else:
                    i += 1
            if styles:
                out.append(f'<span style="{";".join(styles)}">')
            else:
                out.append("</span>")
        else:
            out.append(html.escape(p))
    return "".join(out)


def write_html(name, theme, lines, path):
    bg = theme["bg"]
    text = theme["text"]
    body = "\n".join(html_escape_line(ln) for ln in lines)
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{name} - ponzles installer TUI preview</title>
<style>
  body {{ background: {bg}; margin: 0; padding: 24px; }}
  pre {{
    font-family: 'Cascadia Mono', 'Consolas', 'DejaVu Sans Mono', monospace;
    font-size: 14px;
    line-height: 1.25;
    color: {text};
    background: {bg};
    display: inline-block;
    white-space: pre;
  }}
</style>
</head>
<body>
<pre>{body}</pre>
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, theme in T.THEMES.items():
        # Plain frame (no ANSI) for the .txt
        plain = render_frame(name, theme, "plain")
        txt_path = os.path.join(OUT_DIR, f"{name}.txt")
        with open(txt_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(plain) + "\n")
        # Styled frame (truecolor) for the .html
        styled = render_frame(name, theme, "truecolor")
        html_path = os.path.join(OUT_DIR, f"{name}.html")
        write_html(name, theme, styled, html_path)
        maxw = max(T.visible_width(ln) for ln in plain)
        print(f"{name:<12} {txt_path}  {html_path}  (max width {maxw})")
    print(f"\nWrote {len(T.THEMES)} theme previews to {OUT_DIR}")


if __name__ == "__main__":
    main()