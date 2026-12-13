#!/usr/bin/env python3
"""Interactive TUI for the ponzles CapLift chat-template installer.

Stdlib only (no pip installs). Arrow-key navigation on Windows via msvcrt;
number-input fallback everywhere else (and with --no-arrows).

Flow:
  1. Pick a template family (Qwen 3.5/3.8 or Qwen 4).
  2. Pick a model from the live caplift list for that family
     (unwrapped models + already-wrapped ones, marked).
  3. Toggle options (dry-run / no-wrap / no-attach / force-wrap / update-packs).
  4. Confirm, then run the install (caplift_setup.run_install) and show output.

Run directly:  python tui.py [--no-arrows] [--theme NAME] [--no-color]
Or via the installer:  python caplift_setup.py --tui

Themed rendering (themes.py): pixel wordmark header, rounded panels with
embedded titles, '▸' cursor + bold accent selection or numbered lists, status
bar. Invalid number-mode input sets LAST_ERROR, rendered as a themed inline
error line inside the panel on the next redraw (cleared by valid input).
Themes: sakura (default), bubblegum, catppuccin, tokyo, omarchy, pika,
gruvbox, qwen4.  --theme NAME / TUI_THEME env / --list-themes / --no-color.
Theme choice persists: last successful --theme is saved to
%LOCALAPPDATA%/qwen-templates-installer/theme.txt (or ~/.config/...) and
restored on the next run unless --theme/TUI_THEME overrides it.
"""
import argparse
import os
import sys

# Make sure we can import the installer regardless of cwd.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caplift_setup as cs  # noqa: E402
import themes as T  # noqa: E402

IS_WINDOWS = os.name == "nt"
NO_ARROWS = False  # set by run() from --no-arrows
NO_COLOR = False   # set by main() from --no-color
WIDTH = 100        # every rendered frame stays <= 100 columns

# --- theme state -----------------------------------------------------------

THEME_NAME = T.DEFAULT_THEME
THEME = T.THEMES[T.DEFAULT_THEME]
RENDERER = T.Renderer(THEME, "plain")  # safe default; init_theme() rebuilds
LAST_ERROR = None  # invalid-input text; rendered inline in-frame on next redraw


def init_theme(name=None, no_color=False):
    """Resolve the active theme + renderer. Never raises."""
    global THEME_NAME, THEME, RENDERER, NO_COLOR
    NO_COLOR = no_color
    if not name:
        name = os.environ.get("TUI_THEME") or load_saved_theme() or T.DEFAULT_THEME
    THEME_NAME, THEME = T.get_theme(name)
    tier = T.detect_tier(force_plain=no_color)
    RENDERER = T.Renderer(THEME, tier)
    return THEME_NAME


def _config_path():
    """Where the persisted theme name lives. Never raises."""
    try:
        if os.name == "nt":
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
            return os.path.join(base, "qwen-templates-installer", "theme.txt")
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        return os.path.join(base, "qwen-templates-installer", "theme.txt")
    except Exception:
        return None


def load_saved_theme():
    """Return the persisted theme name, or None. Never raises."""
    path = _config_path()
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            name = fh.read().strip().lower()
        return name if name in T.THEMES else None
    except Exception:
        return None


def save_theme(name):
    """Persist a valid theme name. Returns True on success. Never raises."""
    if name not in T.THEMES:
        return False
    path = _config_path()
    if not path:
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(name + "\n")
        return True
    except Exception:
        return False


def list_themes():
    """Print theme names + one-line vibe. Exit 0."""
    for name in T.THEMES:
        vibe = T.VIBES.get(name, "")
        marker = "*" if name == T.DEFAULT_THEME else " "
        print(f"{marker} {name:<12} {vibe}")
    print("\n(* = default; set with --theme NAME or TUI_THEME env var)")


# --- terminal helpers -------------------------------------------------------

def read_key():
    """Return a normalized key: 'up','down','enter','esc','space', or a char.
    Blocks until a key is pressed. msvcrt on Windows (arrow mode only),
    line-based input otherwise."""
    if IS_WINDOWS and not NO_ARROWS:
        try:
            import msvcrt
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):  # arrow / function key prefix
                ch2 = msvcrt.getwch()
                return {"H": "up", "P": "down"}.get(ch2, "other")
            if ch == "\r":
                return "enter"
            if ch == "\x1b":
                return "esc"
            if ch == " ":
                return "space"
            return ch
        except ImportError:
            pass
    try:
        line = sys.stdin.readline()
    except (EOFError, KeyboardInterrupt):
        return "esc"
    if not line:
        return "esc"
    line = line.strip()
    return "enter" if line == "" else line


def clear():
    if IS_WINDOWS:
        os.system("cls")
    else:
        os.system("clear")


def out(line=""):
    """Print one line, clipped to the width cap."""
    print(T.clip(line, WIDTH))


def header_lines():
    """Pixel wordmark + muted subtitle + mascot, centered. Plain-safe."""
    wm = T.wordmark(T.WORDMARK, THEME, RENDERER)
    lines = T.center_lines(wm, WIDTH)
    sub = RENDERER.role("muted", "ponzles chat-template packs - CapLift installer")
    lines.append(T.center_lines([sub], WIDTH)[0])
    # Mascot motif centered below the subtitle (<=12 rows, <=40 cols).
    mascot = T.mascot_lines(THEME, RENDERER)
    if mascot:
        lines.extend(T.center_lines(mascot, WIDTH))
    return lines


def status(left, right):
    return T.status_bar(left, right, THEME, WIDTH, RENDERER)


def error_lines():
    """Themed inline error line(s) for LAST_ERROR, or []. Plain-safe."""
    if not LAST_ERROR:
        return []
    msg = RENDERER.role("error", "! " + str(LAST_ERROR))
    return [T.clip(msg, WIDTH)]


# --- generic list selector --------------------------------------------------

def select(title, items, render, arrows):
    """Single-select list. Returns the selected item, or None if cancelled.

    Arrow mode: up/down (or j/k) move, Enter/Space select, q/Esc cancel.
    Number mode: type the number, q cancels. Invalid input sets LAST_ERROR,
    which is rendered as an inline error line inside the panel on the next
    redraw (never printed below the frame)."""
    global LAST_ERROR
    LAST_ERROR = None
    if not items:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        for ln in T.panel(title, ["  (no items)"], THEME, WIDTH, RENDERER):
            out(ln)
        out(status("no items", "q to cancel"))
        return None
    idx = 0
    while True:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        body = T.render_list(items, idx, THEME, render,
                             arrows, WIDTH - 4, RENDERER)
        body = body + error_lines()
        for ln in T.panel(title, body, THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            out(status("up/down move", "Enter select - q cancel"))
            key = read_key()
            if key == "up" or key == "k":
                idx = (idx - 1) % len(items)
            elif key == "down" or key == "j":
                idx = (idx + 1) % len(items)
            elif key in ("enter", "space"):
                return items[idx]
            elif key in ("q", "esc"):
                return None
        else:
            out(status("number mode", "type a number - q cancel"))
            try:
                choice = input("number to select, q to cancel: ").strip()
            except (EOFError, KeyboardInterrupt):
                return None
            if choice.lower() == "q" or choice == "":
                return None
            if choice.isdigit() and 1 <= int(choice) <= len(items):
                LAST_ERROR = None
                return items[int(choice) - 1]
            LAST_ERROR = f"invalid choice: {choice!r} - type 1-{len(items)}, or q to cancel"


# --- options screen ---------------------------------------------------------

def options_screen(opt_items, arrows):
    """Toggle options, then confirm. Returns {key: bool} or None if cancelled.

    Arrow mode: up/down move (incl. the CONFIRM row), Enter/Space toggles an
    option or activates CONFIRM, q/Esc cancels.
    Number mode: 'N' or 'tN' toggles option N, 'c' confirms, 'q' cancels.
    Invalid input sets LAST_ERROR, rendered inline inside the panel on the
    next redraw (never printed below the frame)."""
    global LAST_ERROR
    LAST_ERROR = None
    confirm_label = ">> CONFIRM && RUN << "
    idx = 0  # index into opt_items; len(opt_items) == CONFIRM row
    while True:
        rows = [f"[{'x' if o['on'] else ' '}] {o['label']}" for o in opt_items]
        rows.append(confirm_label)
        clear()
        for ln in header_lines():
            out(ln)
        out()
        body = T.render_list(rows, idx, THEME,
                             lambda r, sel: r, arrows,
                             WIDTH - 4, RENDERER)
        body = body + error_lines()
        for ln in T.panel("Step 3/3 - Options", body, THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            out(status("Space/Enter toggles", "q cancels"))
            key = read_key()
            if key == "up" or key == "k":
                idx = (idx - 1) % (len(opt_items) + 1)
            elif key == "down" or key == "j":
                idx = (idx + 1) % (len(opt_items) + 1)
            elif key in ("enter", "space"):
                if idx == len(opt_items):
                    return {o["key"]: o["on"] for o in opt_items}
                opt_items[idx]["on"] = not opt_items[idx]["on"]
            elif key in ("q", "esc"):
                return None
        else:
            out(status("number mode", "N/tN toggle - c confirm - q cancel"))
            try:
                choice = input("number/tN to toggle, c to confirm, q to cancel: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return None
            if choice == "q" or choice == "":
                return None
            if choice == "c":
                return {o["key"]: o["on"] for o in opt_items}
            toggle = False
            if choice.startswith("t") and choice[1:].isdigit():
                n = int(choice[1:])
                toggle = True
            elif choice.isdigit():
                n = int(choice)
            else:
                LAST_ERROR = f"invalid choice: {choice!r} - use N/tN, c, or q"
                continue
            if 1 <= n <= len(opt_items):
                opt_items[n - 1]["on"] = not opt_items[n - 1]["on"]
                LAST_ERROR = None
            else:
                LAST_ERROR = f"invalid choice: {choice!r} - option 1-{len(opt_items)}"


# --- main -------------------------------------------------------------------

def run(arrows=None):
    global NO_ARROWS
    if arrows is not None:
        NO_ARROWS = not arrows
    if arrows is None:
        arrows = sys.stdin.isatty() and not NO_ARROWS

    clear()
    for ln in header_lines():
        out(ln)
    out()
    intro = RENDERER.role("text",
                          "Wraps an LM Studio GGUF with a ponzles chat-template pack "
                          "(6-level Reasoning Effort selector) and attaches the Jinja template.")
    out(T.clip(intro, WIDTH))
    if not arrows:
        out(RENDERER.role("muted", "(number-input mode: --no-arrows or non-interactive stdin)"))
    out()

    # Step 1: family
    fam_items = [dict(cs.FAMILIES[k], _key=k) for k in cs.FAMILIES]
    fam = select("Step 1/3 - Which template family?",
                 fam_items,
                 lambda f, sel: f"{f['label']}  ({f['hub']})",
                 arrows)
    if fam is None:
        print("cancelled.")
        return 0
    fam_key = fam["_key"]
    print(f"\n[selected] {fam['label']}")

    # Step 2: model (live list from caplift)
    if not cs.LMS_DIR.exists():
        print(f"ERROR: LM Studio directory not found: {cs.LMS_DIR}")
        return 1
    lms = cs.find_lms()
    if not lms:
        print("ERROR: lms.exe not found (LM Studio CLI). Install LM Studio first.")
        return 1
    try:
        caplift = cs.ensure_caplift()
        models = cs.caplift_json(caplift, lms, "--available").get("availableModels", [])
        tracked = cs.caplift_json(caplift, lms).get("wrappedModels", [])
    except SystemExit as e:
        print(f"ERROR: {e}")
        return 1

    cands = cs.family_candidates(models, fam)
    items = []
    for m in cands:
        items.append({"kind": "new", "model": m,
                      "label": f"{m.get('displayName')} - {m.get('publisher')} "
                               f"({m.get('paramsString')})"})
    wrapped_fam = [w for w in tracked
                   if cs.matches_family({"displayName": w.get("wrapperModelId", ""),
                                         "path": w.get("targetDir", ""),
                                         "publisher": w.get("baseModelId", "")}, fam)]
    for w in wrapped_fam:
        items.append({"kind": "wrapped", "model": w,
                      "label": f"{w.get('wrapperModelId')} "
                               f"(already wrapped - {w.get('modelKey')})"})

    if not items:
        print(f"\nNo {fam['label']} models found. Download a compatible GGUF in "
              "LM Studio first, then re-run.")
        return 1

    chosen = select(f"Step 2/3 - Which model? ({len(items)} found)",
                    items,
                    lambda it, sel: it["label"] + ("" if it["kind"] == "new" else "  [wrapped]"),
                    arrows)
    if chosen is None:
        print("cancelled.")
        return 0

    model_key = chosen["model"].get("modelKey", "")
    is_rewrap = chosen["kind"] == "wrapped"
    print(f"\n[selected] {model_key}"
          + ("  (already wrapped - will re-attach template)" if is_rewrap else ""))

    # Step 3: options
    opt_items = [
        {"key": "dry_run", "label": "Dry run (preview only, no writes)", "on": False},
        {"key": "no_wrap", "label": "No wrap (packs + jinja only)", "on": False},
        {"key": "no_attach", "label": "No attach (skip template attach)", "on": False},
        {"key": "force_wrap", "label": "Force wrap (rebuild existing wrapper)", "on": False},
        {"key": "update_packs", "label": "Update packs (replace hub pack files)", "on": False},
    ]
    opts = options_screen(opt_items, arrows)
    if opts is None:
        print("cancelled.")
        return 0

    # Confirm
    print()
    print("-" * WIDTH)
    print("About to run:")
    print(f"  family : {fam['label']}")
    print(f"  model  : {model_key}")
    print("  options: " + (", ".join(k for k, v in opts.items() if v) or "(none)"))
    print("-" * WIDTH)
    try:
        go = input("Proceed? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        go = "n"
    if go not in ("", "y", "yes"):
        print("cancelled.")
        return 0

    # Run
    print()
    print("=" * WIDTH)
    rc = cs.run_install(
        family=fam_key, model_key=model_key,
        dry_run=opts["dry_run"], no_wrap=opts["no_wrap"],
        no_attach=opts["no_attach"], update_packs=opts["update_packs"],
        force_wrap=opts["force_wrap"], verbose=True)
    print("=" * WIDTH)
    print(f"\nDone (exit code {rc}). Restart LM Studio and select the wrapper.")
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Interactive TUI for the ponzles CapLift chat-template installer")
    ap.add_argument("--no-arrows", action="store_true",
                    help="force number-input mode (no arrow keys / msvcrt)")
    ap.add_argument("--theme", metavar="NAME", default=None,
                    help="theme name (default: sakura; see --list-themes). "
                         "TUI_THEME env var is used when --theme is not given")
    ap.add_argument("--list-themes", action="store_true",
                    help="list available themes with a one-line vibe and exit")
    ap.add_argument("--no-color", action="store_true",
                    help="force plain mode: no ANSI colors (layout kept)")
    args = ap.parse_args(argv)
    if args.list_themes:
        list_themes()
        return 0
    init_theme(args.theme, no_color=args.no_color)
    if args.theme:
        save_theme(args.theme)  # persist explicit choice for next run
    return run(arrows=not args.no_arrows)


if __name__ == "__main__":
    raise SystemExit(main())
