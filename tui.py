#!/usr/bin/env python3
"""Interactive TUI for the ponzles CapLift chat-template installer.

Stdlib only (no pip installs). Arrow-key navigation on Windows via msvcrt;
number-input fallback everywhere else (and with --no-arrows).

Flow:
  0. Pick an action: install, verify wrappers (read-only), or verify +
     repair (round 025 -- the CLI's --verify / --verify --fix passes as
     menu actions; results render in-frame).
  1. Pick a template family (Qwen 3.5/3.8 or Qwen 4).
  2. Pick a model from the live caplift list for that family
     (unwrapped models + already-wrapped ones, marked).
  3. Toggle options (dry-run / no-wrap / no-attach / force-wrap / update-packs).
  4. Confirm, then run the install (caplift_setup.run_install) behind an
     in-frame progress board: pack download / wrap / attach / verify, each
     step showing running/ok/failed (round 034). Raw caplift output is
     captured, never streamed mid-frame; the final result summary renders
     in-frame.

Run directly:  python tui.py [--no-arrows] [--theme NAME] [--no-color]
Or via the installer:  python caplift_setup.py --tui

Themed rendering (themes.py): pixel wordmark header, rounded panels with
embedded titles, '▸' cursor + bold accent selection or numbered lists, status
bar. '?' (or 'h' in arrow mode) toggles a keybindings help overlay panel
drawn in place of the list body (in number mode '?'/'h' are intercepted as
input text, never an invalid-choice error). Invalid number-mode input sets
LAST_ERROR, rendered as a themed inline error line inside the panel on the
next redraw (cleared by valid input). The panel body always reserves one
error slot (blank when clean), so the frame height is constant and nothing
below the panel ever shifts.
Themes: the full catalog lives in themes.py (see --list-themes for names
and one-line vibes); the default theme is themes.DEFAULT_THEME.
--theme NAME / TUI_THEME env / --list-themes / --no-color.
Theme choice persists: last successful --theme is saved to
%LOCALAPPDATA%/qwen-templates-installer/theme.txt (or ~/.config/...) and
restored on the next run unless --theme/TUI_THEME overrides it.
In-TUI theme picker (round 020): press 't' on any select() screen to open
a themed live-preview browser for the whole catalog -- arrow keys apply
each theme as you move, Enter confirms (saved via save_theme(), same
semantics as --theme), q/Esc reverts. Number mode: type 't' to open the
picker, then a theme number to apply.
Inline list filter (round 021): on select() lists with >= 12 items, '/'
(arrow mode) starts an inline filter -- every key types into the filter,
the 10-row viewport live-narrows to matching entries, Esc clears the
filter, Enter selects the highlighted match. Number mode is unaffected.

Full-screen TUI pattern: on start the alternate screen buffer is entered
(ESC[?1049h + cursor hide) and frames repaint with ANSI clear+home
(ESC[2J ESC[H) instead of shelling out to cls/clear; on every exit path
(normal, SystemExit, exception, Ctrl-C -> exit 130, atexit) the cursor and
main buffer are restored (ESC[?25h + ESC[?1049l). The sequences are never
emitted when stdout is not a TTY or the tier is plain (--no-color /
NO_COLOR), so piped/headless output stays byte-clean. Post-TUI messages
('cancelled.', 'Done (exit code N)') print after the screen is left, on the
main buffer.
"""
import argparse
import atexit
import json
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
HELP_OPEN = False  # True while the keybindings help overlay is shown
# Scrolling-viewport cap (round 015): the maximum number of list rows select()
# shows at once. Lists longer than this render as a window of MAX_LIST_ROWS
# rows around the cursor plus two indicator lines ('N above' / 'M below'), so
# the panel body height stays CONSTANT for a given list size while scrolling.
# 10 keeps the tallest panel (cap + 2 indicators + error slot = 13 body rows)
# comfortably below the header+panel+status frame budget; a model list of 30
# shows 10 rows per frame.
MAX_LIST_ROWS = 10
# Inline list filter (round 021): lists of at least this many items accept
# '/' in arrow mode as a filter toggle -- every following key types into the
# filter buffer, the viewport live-narrows to the matching entries, Esc
# clears the filter, Enter selects the highlighted match. Shorter lists keep
# the exact legacy behavior ('/' is never intercepted on them).
FILTER_MIN_ITEMS = 12


def init_theme(name=None, no_color=False):
    """Resolve the active theme + renderer. Never raises."""
    global THEME_NAME, THEME, RENDERER, NO_COLOR, HELP_OPEN
    NO_COLOR = no_color
    HELP_OPEN = False  # never carry an open overlay across a theme re-init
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


# --- alternate-screen buffer (full-screen TUI pattern) ----------------------
# On start: ESC[?1049h (switch to the alternate screen buffer, so the main
# buffer's scrollback survives) + ESC[?25l (hide cursor). Frames are repainted
# with clear()'s ANSI clear+home instead of shelling out to cls/clear. On EVERY
# exit path (normal return, SystemExit, exception, Ctrl-C, atexit): ESC[?25h +
# ESC[?1049l (show cursor + restore the main buffer). Never emitted when stdout
# is not a TTY, when the active tier is plain (--no-color / NO_COLOR), or when
# stdout cannot write the sequences: piped/headless output stays byte-clean.

_SCREEN_MODE = False   # True only while the alternate screen is active
_SCREEN_ACTIVE = False  # True from enter_screen() until leave_screen()


def _screen_allowed():
    """True when the alternate screen may be used: real TTY stdout, active
    tier not plain, and NO_COLOR not set."""
    if os.environ.get("NO_COLOR"):
        return False
    if RENDERER.tier == "plain":
        return False
    try:
        return bool(sys.stdout.isatty())
    except Exception:
        return False


def enter_screen():
    """Enter the alternate screen buffer (idempotent) when allowed. Registers
    leave_screen() with atexit as a safety net; run()'s try/finally is the
    primary cleanup path. No-op when the screen is off, so output stays clean."""
    global _SCREEN_MODE, _SCREEN_ACTIVE
    if _SCREEN_ACTIVE:
        return
    _SCREEN_MODE = _screen_allowed()
    if not _SCREEN_MODE:
        return
    try:
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()
    except Exception:
        _SCREEN_MODE = False  # cannot write the sequences; stay byte-clean
        return
    _SCREEN_ACTIVE = True
    atexit.register(leave_screen)


def leave_screen():
    """Leave the alternate screen buffer (idempotent: emits the restore pair
    at most once per enter_screen()). run()'s finally block calls this before
    post-TUI output so 'Done'/'cancelled.' lines land on the main buffer;
    atexit covers the paths that skip the finally (e.g. os._exit)."""
    global _SCREEN_MODE, _SCREEN_ACTIVE
    if not _SCREEN_ACTIVE:
        return
    _SCREEN_ACTIVE = False
    try:
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
    except Exception:
        pass


def clear():
    """Repaint: clear the screen and home the cursor (one ANSI write), but
    ONLY while the alternate screen is active. In plain/piped/headless mode
    (_SCREEN_ACTIVE False) this is a no-op so output stays byte-clean."""
    if not _SCREEN_ACTIVE:
        return
    try:
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()
    except Exception:
        pass  # stdout unusable (closed pipe); nothing to wipe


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
    # Themed deco divider under the mascot (round 013): every screen calls
    # header_lines(), so the divider renders on every frame.
    lines.append(T.deco_divider(THEME, RENDERER, WIDTH))
    return lines


def status(left, right):
    return T.status_bar(left, right, THEME, WIDTH, RENDERER)


def error_lines():
    """Exactly one inline error-slot line. Plain-safe, <= WIDTH cols.

    LAST_ERROR set -> themed error text; otherwise a blank spacer line.
    The slot is ALWAYS reserved in the panel body (select/options_screen),
    so the panel height is constant between the error and clean states and
    the frame geometry never shifts when an error appears or clears."""
    if not LAST_ERROR:
        return [""]
    msg = RENDERER.role("error", "! " + str(LAST_ERROR))
    return [T.clip(msg, WIDTH)]


# --- keybindings help overlay (round 012) -----------------------------------
# Classic TUI help: '?' (or 'h' in arrow mode) toggles a themed keybindings
# panel drawn in place of the list body, same full-frame clear()+out()
# redraw architecture. Only keys the code actually supports are listed.

HELP_LINES = {
    "select_arrow": [
        "up/down or j/k - move",
        "Enter or Space - select",
        "q or Esc - cancel",
        "t - theme picker",
        "/ - filter (lists of 12+)",
        "? or h - toggle this help",
    ],
    "select_number": [
        "type a number, then Enter - select",
        "q or empty line - cancel",
        "t - theme picker",
        "? or h - toggle this help",
        "Enter - close this help",
    ],
    "theme_arrow": [
        "up/down or j/k - move (live preview)",
        "Enter or Space - apply + save",
        "q or Esc - cancel (revert)",
        "? or h - toggle this help",
    ],
    "theme_number": [
        "type a number, then Enter - apply + save",
        "q or empty line - cancel (revert)",
        "? or h - toggle this help",
        "Enter - close this help",
    ],
    "options_arrow": [
        "up/down or j/k - move",
        "Space or Enter - toggle / confirm",
        "q or Esc - cancel",
        "? or h - toggle this help",
    ],
    "options_number": [
        "N or tN - toggle option N",
        "c - confirm",
        "q or empty line - cancel",
        "? or h - toggle this help",
        "Enter - close this help",
    ],
}


def help_body(mode):
    """Help-overlay panel body lines for the given mode (plain-safe,
    rendered through T.panel so borders/roles match every other panel)."""
    lines = [RENDERER.role("title", "Keybindings")]
    lines += [RENDERER.role("text", "  " + ln) for ln in HELP_LINES[mode]]
    lines.append(RENDERER.role("muted",
                               "  press ? or h to close" if mode.endswith("arrow")
                               else "  press ? or h (or Enter) to close"))
    return lines


# --- generic list selector --------------------------------------------------

def select(title, items, render, arrows):
    """Single-select list. Returns the selected item, or None if cancelled.

    Arrow mode: up/down (or j/k) move, Enter/Space select, q/Esc cancel.
    Number mode: type the number, q cancels. Invalid input sets LAST_ERROR,
    which is rendered as an inline error line inside the panel on the next
    redraw (never printed below the frame). The panel body always reserves
    one error slot (blank when clean), so the frame height is constant.
    '?' (or 'h' in arrow mode) toggles a themed keybindings help panel drawn
    in place of the list body; in number mode '?'/'h' are intercepted as
    input text before digit validation.

    Scrolling viewport (round 015): lists of at most MAX_LIST_ROWS items
    render exactly as before (full list, no indicators). Longer lists render
    as a window of MAX_LIST_ROWS rows around the cursor (window clamps at the
    list edges, cursor always inside) plus BOTH indicator lines -- '▲ N above'
    / '▼ M below' (muted role, counts may be 0 at the edges) -- so the body
    height stays constant for a given list size while scrolling. Numbering
    stays ABSOLUTE (1..len(items)): typed numbers remain valid regardless of
    the visible window, and selecting an out-of-window item works in both
    modes (arrow mode wraps as before; the window simply follows the cursor).
    't' (arrow mode key / number-mode input text) opens the in-TUI theme
    picker (round 020): live-apply + save_theme() a new theme, then the list
    repaints in it; q/Esc inside the picker reverts to the pre-picker theme.
    In number mode 't' is intercepted before digit validation (never an
    invalid-choice error).

    Inline filter (round 021, arrow mode only): lists of at least
    FILTER_MIN_ITEMS (12) items accept '/' as a filter toggle. While
    filtering, every key types into the filter buffer (fzf model), the
    viewport live-narrows to the matching entries, Esc clears the filter,
    Enter selects the highlighted match, up/down move within the matches.
    Number mode is unaffected (absolute numbering already gives direct
    access); short lists never intercept '/'."""
    global LAST_ERROR, HELP_OPEN
    LAST_ERROR = None
    HELP_OPEN = False
    if not items:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        for ln in T.panel(title, ["  (no items)"], THEME, WIDTH, RENDERER):
            out(ln)
        out(status("no items", "q to cancel"))
        return None
    help_mode = "select_arrow" if arrows else "select_number"
    idx = 0
    # Inline filter state (round 021, arrow mode only, lists >= FILTER_MIN_ITEMS):
    # '/' toggles filter mode; every following key types into filter_text; the
    # viewport live-narrows to the matching entries; Esc clears the filter;
    # Enter selects the highlighted match. filter_active False => view is
    # items and every frame is byte-identical to the pre-filter behavior.
    filter_active = False
    filter_text = ""
    while True:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        if HELP_OPEN:
            body = help_body(help_mode)
        else:
            # The list the viewport renders over: full items, or the filtered
            # subset while a filter is active.
            if filter_active:
                ft = filter_text.lower()
                view = [it for it in items if ft in render(it, False).lower()]
            else:
                view = items
            if len(view) <= MAX_LIST_ROWS:
                # Short list: render EXACTLY as before -- full list, no
                # viewport indicators (byte-identical legacy path). A
                # filtered view <= MAX_LIST_ROWS renders the same way (no
                # indicators) -- the filter is the only difference.
                body = T.render_list(view, idx, THEME, render,
                                     arrows, WIDTH - 4, RENDERER)
                if filter_active and not view:
                    body = [RENDERER.role("muted",
                                          "  no matches for %r" % filter_text)]
            else:
                # Scrolling viewport: a window of MAX_LIST_ROWS rows around
                # the cursor, clamped at the list edges (cursor always inside).
                start = min(max(0, idx - MAX_LIST_ROWS // 2),
                            len(view) - MAX_LIST_ROWS)
                window = view[start:start + MAX_LIST_ROWS]
                if arrows:
                    # Arrow mode: reuse T.render_list on the slice with a
                    # cursor position relative to the window -- identical
                    # styling to the legacy path, just fewer rows.
                    rows = T.render_list(window, idx - start, THEME, render,
                                         True, WIDTH - 4, RENDERER)
                else:
                    # Number mode: ABSOLUTE numbering (1..len(items)), so
                    # typed numbers stay valid whatever the window shows.
                    # role()/fg() match T.render_list's exact styling.
                    rows = []
                    for j, item in enumerate(window):
                        num = RENDERER.role("accent", "%d)" % (start + j + 1))
                        rows.append(num + " "
                                    + RENDERER.role("text", render(item, False)))
                above = RENDERER.role("muted", "  \u25b2 %d above" % start)
                below = RENDERER.role(
                    "muted", "  \u25bc %d below"
                    % (len(view) - start - MAX_LIST_ROWS))
                # Both indicator lines are ALWAYS rendered while the list
                # overflows (counts may be 0 at the edges), so the body
                # height is constant for a given list size at every scroll
                # position -- the panel geometry never shifts while scrolling.
                body = [above] + rows + [below]
            if filter_active:
                # Filter prompt line inside the panel (accent role), above
                # the narrowed viewport.
                body = [RENDERER.role("accent", "  / " + filter_text)] + body
            body = body + error_lines()
        for ln in T.panel(title, body, THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            if filter_active:
                out(status("filtering", "Esc clear - Enter select - type to narrow"))
            else:
                out(status("up/down move", "Enter select - t theme - q cancel - ? help"))
            key = read_key()
            if HELP_OPEN:
                # While the overlay is up: ?/h/Esc/Enter close it; every
                # other key (incl. q) keeps its normal meaning.
                if key in ("?", "h", "esc", "enter"):
                    HELP_OPEN = False
                continue
            if filter_active:
                # Filter mode: Esc clears the filter (a second Esc cancels
                # via the normal path below); Enter selects the highlighted
                # match; up/down move within the matches; EVERY other key
                # types into the filter buffer (fzf model -- q/t/?/h lose
                # their normal meanings while filtering). Backspace (\x08
                # from msvcrt) deletes the last character.
                if key == "esc":
                    filter_active = False
                    filter_text = ""
                    idx = 0
                elif key == "up" or key == "k":
                    if view:
                        idx = (idx - 1) % len(view)
                elif key == "down" or key == "j":
                    if view:
                        idx = (idx + 1) % len(view)
                elif key in ("enter", "space"):
                    if view:
                        return view[idx]
                elif key != "other":
                    if key == "\x08":
                        filter_text = filter_text[:-1]
                    else:
                        filter_text += key
                    idx = 0
                continue
            if key == "/" and len(items) >= FILTER_MIN_ITEMS:
                # Start an inline filter on this long list (round 021).
                filter_active = True
                filter_text = ""
                idx = 0
            elif key == "up" or key == "k":
                idx = (idx - 1) % len(items)
            elif key == "down" or key == "j":
                idx = (idx + 1) % len(items)
            elif key in ("enter", "space"):
                return items[idx]
            elif key in ("q", "esc"):
                return None
            elif key == "t":
                # In-TUI theme picker (round 020): live-apply + persist a
                # new theme, then fall through to the next redraw so the
                # list frame repaints in the new theme.
                theme_picker(arrows)
            elif key in ("?", "h"):
                HELP_OPEN = True
        else:
            out(status("number mode", "type a number - t theme - q cancel - ? help"))
            try:
                choice = input("number to select, q to cancel: ").strip()
            except (EOFError, KeyboardInterrupt):
                return None
            low = choice.lower()
            if HELP_OPEN and (low in ("?", "h") or choice == ""):
                # Overlay up: ?/h or an empty line (Enter) closes it.
                HELP_OPEN = False
                continue
            if low == "t":
                # In-TUI theme picker (round 020), number mode; intercepted
                # as input text before digit validation (never LAST_ERROR).
                theme_picker(arrows)
                continue
            if low in ("?", "h"):
                # Toggle help; never an invalid-choice error.
                HELP_OPEN = True
                continue
            if low == "q" or choice == "":
                return None
            if choice.isdigit() and 1 <= int(choice) <= len(items):
                LAST_ERROR = None
                return items[int(choice) - 1]
            LAST_ERROR = f"invalid choice: {choice!r} - type 1-{len(items)}, or q to cancel"


# --- in-TUI theme picker (round 020) ----------------------------------------
# Browse the whole theme catalog from inside the TUI (no restart needed):
# arrow mode live-applies each theme as the cursor moves (init_theme rebuilds
# RENDERER/THEME; the next redraw shows it), Enter/Space confirms with
# save_theme() (same persistence semantics as --theme), q/Esc reverts to the
# theme that was active when the picker opened. Number mode applies on Enter.
# Rendered with the SAME machinery as select(): header + T.panel + help
# overlay + inline error slot + status bar, so every contract (constant body
# height, ?-help toggle, <=100 cols) carries over. The catalog is fixed-size
# (12 themes), so all rows render without the scrolling viewport.

def theme_picker(arrows):
    """Live theme browser. Returns the applied theme name, or None if
    cancelled (the pre-picker theme is restored either way on cancel)."""
    global LAST_ERROR, HELP_OPEN
    LAST_ERROR = None
    HELP_OPEN = False
    start = THEME_NAME
    names = list(T.THEMES)
    help_mode = "theme_arrow" if arrows else "theme_number"
    idx = names.index(start) if start in names else 0

    def row(n, _sel=False):
        label = f"{n:<12} {T.VIBES.get(n, '')}".rstrip()
        if n == THEME_NAME:
            label += "  (current)"
        return label

    while True:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        if HELP_OPEN:
            body = help_body(help_mode)
        else:
            body = T.render_list(names, idx, THEME, row, arrows,
                                 WIDTH - 4, RENDERER)
            body = body + error_lines()
        for ln in T.panel("Theme picker - live preview", body,
                          THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            out(status("up/down live-preview",
                       "Enter apply+save - q revert - ? help"))
            key = read_key()
            if HELP_OPEN:
                if key in ("?", "h", "esc", "enter"):
                    HELP_OPEN = False
                continue
            if key == "up" or key == "k":
                idx = (idx - 1) % len(names)
                init_theme(names[idx], no_color=NO_COLOR)
            elif key == "down" or key == "j":
                idx = (idx + 1) % len(names)
                init_theme(names[idx], no_color=NO_COLOR)
            elif key in ("enter", "space"):
                save_theme(names[idx])  # persist like --theme
                return names[idx]
            elif key in ("q", "esc"):
                init_theme(start, no_color=NO_COLOR)  # revert
                return None
            elif key in ("?", "h"):
                HELP_OPEN = True
        else:
            out(status("number mode",
                       "type a number - q revert - ? help"))
            try:
                choice = input("theme number, q to cancel: ").strip()
            except (EOFError, KeyboardInterrupt):
                init_theme(start, no_color=NO_COLOR)
                return None
            low = choice.lower()
            if HELP_OPEN and (low in ("?", "h") or choice == ""):
                HELP_OPEN = False
                continue
            if low in ("?", "h"):
                HELP_OPEN = True
                continue
            if low == "q" or choice == "":
                init_theme(start, no_color=NO_COLOR)  # revert
                return None
            if choice.isdigit() and 1 <= int(choice) <= len(names):
                save_theme(names[int(choice) - 1])  # persist like --theme
                init_theme(names[int(choice) - 1], no_color=NO_COLOR)
                return names[int(choice) - 1]
            LAST_ERROR = (f"invalid choice: {choice!r} - "
                          f"type 1-{len(names)}, or q to cancel")


# --- install progress indicator (round 034) ---------------------------------
# The install path used to stream raw caplift output mid-frame (print("=")
# banners + every [pack]/[wrap]/[attach]/[verify] line). Round 034 replaces
# that with an in-frame step-by-step progress board: pack download -> wrap ->
# attach -> verify, each row showing running/ok/failed/skipped. The install
# itself still runs through caplift_setup.run_install() UNCHANGED; a line tee
# (contextlib.redirect_stdout) captures its output, feeds each line to
# InstallProgress (a pure state machine), and repaints the board whenever a
# status changes. Raw lines never reach the screen mid-run; the captured text
# backs the in-frame final summary. A failing step is always visible, and a
# SystemExit from run_install (e.g. a pack download error) becomes a failed
# step + summary line instead of a crash.

INSTALL_STEPS = [
    ("packs", "pack download"),
    ("wrap", "wrap"),
    ("attach", "attach"),
    ("verify", "verify"),
]

# Output-line prefix -> step key (first match wins).
_STEP_MARKERS = [
    ("[pack]", "packs"),
    ("[jinja]", "packs"),
    ("[caplift]", "packs"),
    ("[wrap]", "wrap"),
    ("[attach]", "attach"),
    ("[verify]", "verify"),
]

# status -> (glyph, theme role)
_STEP_MARKS = {
    "pending": ("[--]", "muted"),
    "running": ("[>>]", "accent"),
    "ok": ("[ok]", "success"),
    "failed": ("[xx]", "error"),
    "skipped": ("[skip]", "muted"),
}


class InstallProgress:
    """Pure-logic install step tracker (round 034). No I/O, never raises.

    Feed it the output lines of caplift_setup.run_install() with observe();
    it keeps one status per step -- pending / running / ok / failed /
    skipped -- and returns True whenever the board changed, so the caller
    can repaint. finish(rc) applies the exit code: rc 0 closes running
    steps as ok and pending steps as skipped; a non-zero rc fails the
    running step(s)."""

    def __init__(self):
        self.status = {key: "pending" for key, _ in INSTALL_STEPS}
        self.lines = 0  # complete lines fed so far (redraw throttle)

    def observe(self, line):
        """Feed one output line. Returns True if a status changed."""
        changed = False
        # The --no-wrap option is an explicit decision, not a run.
        if "[no-wrap]" in line and self.status["wrap"] == "pending":
            self.status["wrap"] = "skipped"
            changed = True
        step = None
        for prefix, key in _STEP_MARKERS:
            if line.startswith(prefix):
                step = key
                break
        if step is None:
            return changed
        if self.status[step] == "pending":
            self.status[step] = "running"
            changed = True
            # A later step starting closes earlier running steps. (The
            # display order is fixed; the real run order may differ --
            # verify_wrapper() runs before attach -- so each row keeps
            # its own status and the board never lies about a step.)
            order = [k for k, _ in INSTALL_STEPS]
            for j, key in enumerate(order):
                if j < order.index(step) and self.status[key] == "running":
                    self.status[key] = "ok"
                    changed = True
        # Explicit results carried inside the line.
        if "[attach] OK:" in line and self.status["attach"] != "ok":
            self.status["attach"] = "ok"
            changed = True
        elif "[attach] WARNING" in line and self.status["attach"] != "failed":
            self.status["attach"] = "failed"
            changed = True
        elif "[attach] skipped" in line and self.status["attach"] != "skipped":
            self.status["attach"] = "skipped"
            changed = True
        if "[verify] OK" in line and self.status["verify"] != "ok":
            self.status["verify"] = "ok"
            changed = True
        elif "[verify] WARNING" in line and self.status["verify"] != "failed":
            self.status["verify"] = "failed"
            changed = True
        elif "skipping" in line and self.status["verify"] == "running":
            self.status["verify"] = "skipped"
            changed = True
        if "ERROR" in line and self.status[step] == "running":
            self.status[step] = "failed"
            changed = True
        return changed

    def finish(self, rc):
        """Apply the exit code to the board. Returns True if changed."""
        changed = False
        for key, _ in INSTALL_STEPS:
            if rc == 0:
                if self.status[key] == "running":
                    self.status[key] = "ok"
                    changed = True
                elif self.status[key] == "pending":
                    self.status[key] = "skipped"
                    changed = True
            elif self.status[key] == "running":
                self.status[key] = "failed"
                changed = True
        return changed


def progress_body(prog):
    """The progress panel body: one status row per step. Pure rendering
    (uses the module RENDERER), never raises. Exactly len(INSTALL_STEPS)
    lines, so the frame height never shifts while the install runs. Raw
    caplift output is never drawn here -- the board shows statuses only;
    failure details live in the final summary (install_summary_lines)."""
    body = []
    for i, (key, label) in enumerate(INSTALL_STEPS, 1):
        glyph, role = _STEP_MARKS[prog.status[key]]
        body.append(RENDERER.role(role, "  %s %d. %s" % (glyph, i, label)))
    return body


def install_summary_lines(prog, rc, out_lines, error=None):
    """Plain-text lines for the in-frame final summary. Pure logic,
    never raises. First line: the verdict. Then up to 3 captured
    ERROR/WARNING lines (or the SystemExit/exception text), each clipped."""
    lines = []
    if rc == 0:
        lines.append("Install done - exit code 0.")
    else:
        lines.append("Install failed - exit code %s." % rc)
    notes = []
    if error:
        notes.append(str(error))
    for ln in out_lines:
        if "ERROR" in ln or "WARNING" in ln:
            notes.append(ln.strip())
        if len(notes) >= 3:
            break
    for n in notes[:3]:
        lines.append(T.clip(n, WIDTH - 6))
    return lines


class _ProgressTee:
    """Line tee for contextlib.redirect_stdout (round 034).

    Every complete line is fed to the progress tracker and kept in the
    sink list; nothing is written through -- the board replaces the raw
    stream. EXCEPTION: while the repaint callback runs, writes are passed
    through to the real stream, so the frame drawn by on_change() reaches
    the screen instead of being swallowed by its own tee (single-threaded
    TUI; the flag is scoped to the callback). flush()/isatty() delegate to
    the real stream so run_install's guards stay happy. A repaint that
    raises is swallowed: a broken redraw must never kill the install."""

    def __init__(self, prog, sink, on_change, real=None):
        self.prog = prog
        self.sink = sink
        self.on_change = on_change
        self._real = real
        self._buf = ""
        self._passthrough = False

    def write(self, s):
        if self._passthrough:
            # Frame output during the repaint callback: straight to the
            # real stream, never parsed or swallowed.
            if self._real is not None:
                try:
                    self._real.write(s)
                    return len(s)
                except Exception:
                    return 0
            return 0
        if not isinstance(s, str):
            return 0
        parts = (self._buf + s).split("\n")
        self._buf = parts.pop()
        for part in parts:
            self.sink.append(part)
            self.prog.lines += 1
            if self.prog.observe(part):
                self._passthrough = True
                try:
                    self.on_change()
                except Exception:
                    pass
                finally:
                    self._passthrough = False
        return len(s)

    def flush(self):
        if self._real is not None:
            try:
                self._real.flush()
            except Exception:
                pass

    def isatty(self):
        try:
            return bool(self._real is not None and self._real.isatty())
        except Exception:
            return False


def run_install_tracked(**kwargs):
    """Run caplift_setup.run_install() with the progress board (round 034).

    Returns (rc, prog, out_lines, error). The install's stdout is captured
    line by line: every line updates InstallProgress and the board repaints
    on each status change; raw lines never reach the screen. SystemExit
    (e.g. a pack download error) and unexpected exceptions become error
    text + a failed step, never a crash. The final frame is drawn by the
    caller (install_progress_screen)."""
    import contextlib
    prog = InstallProgress()
    out_lines = []
    error = None
    # Same stdout encoding guard run_install() applies to its own stream:
    # non-ASCII model paths must never crash the frame output.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    def repaint():
        clear()
        for ln in header_lines():
            out(ln)
        out()
        body = progress_body(prog)
        for ln in T.panel("Install progress", body, THEME, WIDTH, RENDERER):
            out(ln)
        out(status("install running", "pack download - wrap - attach - verify"))

    tee = _ProgressTee(prog, out_lines, repaint, real=sys.stdout)
    # run_install() may offer an interactive retry on a failed wrap
    # (input("retry with --force? ...")). The tee swallows sys.stdout, so
    # the prompt would be invisible while input() blocks. Shim: draw the
    # prompt on the real stream first, then read the answer without one.
    import builtins
    real_input = builtins.input

    def input_shim(prompt="", *a, **kw):
        if prompt:
            try:
                real = sys.__stdout__
                if real is not None:
                    real.write(prompt)
                    real.flush()
            except Exception:
                pass
            return real_input(*a, **kw)
        return real_input(*a, **kw)

    builtins.input = input_shim
    try:
        try:
            with contextlib.redirect_stdout(tee):
                rc = cs.run_install(**kwargs)
        except SystemExit as e:
            if e.code is None:
                rc, error = 1, "install stopped"
            elif isinstance(e.code, int):
                rc = e.code
                error = None if rc == 0 else "install exited with code %d" % rc
            else:
                rc, error = 1, str(e.code)
        except Exception as e:  # noqa: BLE001 - a broken install must not crash the TUI
            rc = 1
            error = "%s: %s" % (type(e).__name__, e)
    finally:
        builtins.input = real_input  # never leak the shim past the install
    prog.finish(rc)
    repaint()  # final live board (finish() may have changed statuses)
    return rc, prog, out_lines, error


def install_progress_screen(prog, rc, out_lines, error=None, arrows=True):
    """Final in-frame install summary: the step board with final statuses
    plus the summary lines, one keypress to close. Arrow mode: q/Esc/Enter/
    space closes. Number mode: Enter/n/empty or q closes; anything else
    sets LAST_ERROR, rendered in the always-reserved error slot (same
    constant-height contract as select()). Never raises."""
    global LAST_ERROR
    LAST_ERROR = None
    while True:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        body = progress_body(prog)
        summary = install_summary_lines(prog, rc, out_lines, error)
        body.append("")
        for ln in summary:
            body.append(RENDERER.role("text", "  " + ln))
        body = body + error_lines()
        for ln in T.panel("Install progress - done", body, THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            out(status("install finished", "q / Esc / Enter to close"))
            key = read_key()
            if key in ("q", "esc", "enter", "space"):
                return
        else:
            out(status("number mode", "Enter or q to close"))
            try:
                choice = input("press Enter or q to close: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return
            if choice in ("", "n", "q"):
                return
            LAST_ERROR = f"invalid choice: {choice!r} - press Enter or q to close"


# --- verify / repair entry point (round 025) --------------------------------
# The TUI front door (install-caplift.bat launches tui.py directly) exposes
# the CLI --verify / --verify --fix passes as menu actions. The pass runs
# in-process with stdout captured (contextlib.redirect_stdout), then the
# captured lines are shown in-frame by results_screen() -- the fixed/
# still-broken summary lands inside the panel, never below the frame.

def results_screen(title, lines, arrows):
    """Read-only scroll viewer for captured verify output (round 025).

    Same viewport contract as select(): a window of MAX_LIST_ROWS lines plus
    '▲ N above' / '▼ M below' indicators while the block overflows, one
    error slot so the body height stays constant. Arrow mode: up/down scroll
    one line, Enter/Space page down, q/Esc close. Number mode: Enter/n next
    page, p previous page, q/empty close. Never raises."""
    global LAST_ERROR
    LAST_ERROR = None
    cap = MAX_LIST_ROWS
    if not lines:
        lines = ["(no output)"]
    idx = 0
    max_idx = max(0, len(lines) - cap)
    while True:
        clear()
        for ln in header_lines():
            out(ln)
        out()
        window = lines[idx:idx + cap]
        body = [T.clip(RENDERER.role("text", "  " + ln), WIDTH - 4)
                for ln in window]
        body += [""] * (cap - len(body))
        if len(lines) > cap:
            body = ([RENDERER.role("muted", "  \u25b2 %d above" % idx)]
                    + body
                    + [RENDERER.role("muted", "  \u25bc %d below"
                                     % (len(lines) - idx - cap))])
        body = body + error_lines()
        for ln in T.panel(title, body, THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            out(status("up/down scroll", "Enter page - q close"))
            key = read_key()
            if key in ("up", "k"):
                idx = max(0, idx - 1)
            elif key in ("down", "j"):
                idx = min(max_idx, idx + 1)
            elif key in ("enter", "space"):
                idx = min(max_idx, idx + cap)
            elif key in ("q", "esc"):
                return
        else:
            out(status("number mode", "Enter/n next - p prev - q close"))
            try:
                choice = input("Enter/n page, p prev, q close: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return
            if choice in ("", "n", "enter"):
                idx = min(max_idx, idx + cap)
            elif choice == "p":
                idx = max(0, idx - cap)
            elif choice == "q":
                return
            else:
                LAST_ERROR = (f"invalid choice: {choice!r} - "
                              f"Enter/n page, p prev, q close")


def verify_action(arrows, fix):
    """Run the verify pass and show its output in-frame. Returns the rc.

    fix=False -> read-only verify pass; fix=True -> repair pass (re-attach
    failed wrappers). The pass's stdout is captured into the frame viewer;
    nothing streams to the main buffer."""
    import contextlib
    import io as _io
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cs.run_verify(fix=fix)
    lines = buf.getvalue().splitlines()
    results_screen("Verify results" + (" + repair" if fix else ""),
                   lines, arrows)
    return rc


def tracked_count():
    """Number of wrappers tracked in the caplift registry (round 026).

    Reads the registry at <LMS_DIR>/hub/models/.lmstudio-caplift.json
    (cs.CAPLIFT_REGISTRY) and returns len(wrappedModels). Returns None when
    the registry is missing/unreadable/malformed -- the action menu then
    renders the verify/repair entries WITHOUT a count suffix (graceful
    degrade: the TUI never crashes or hangs on a missing registry).
    A registry that parses but tracks nothing returns 0 (the menu shows
    'no wrappers tracked'). Never raises."""
    try:
        data = json.loads(cs.CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
    except Exception:
        return None
    try:
        entries = data.get("wrappedModels")
    except AttributeError:
        return None
    if not isinstance(entries, list):
        return None
    return len(entries)


def _count_suffix(n):
    """Label suffix for the tracked-wrapper count. n None -> '' (registry
    missing/unreadable), 0 -> ' - no wrappers tracked', else ' - N tracked'."""
    if n is None:
        return ""
    if n == 0:
        return " - no wrappers tracked"
    return " - %d tracked" % n


def action_menu(arrows):
    """Top-level TUI menu (round 025). Returns 'install' | 'verify' | 'fix',
    or None if cancelled.

    Round 026: the verify/repair entries carry the tracked-wrapper count
    read from the caplift registry at menu build (e.g. 'Verify wrappers
    (read-only) - 62 tracked'), so the user sees at a glance whether
    verify/repair is worth running. Registry missing/unreadable -> no
    suffix (labels render exactly as before); registry empty ->
    ' - no wrappers tracked'."""
    n = tracked_count()
    sfx = _count_suffix(n)
    items = [{"key": "install", "label": "Install template (wrap GGUF + attach)"},
             {"key": "verify", "label": "Verify wrappers (read-only)" + sfx},
             {"key": "fix", "label": "Verify + repair wrappers (re-attach failed)" + sfx}]
    pick = select("What now?", items, lambda a, sel: a["label"], arrows)
    return pick["key"] if pick else None


# --- options screen ---------------------------------------------------------

def options_screen(opt_items, arrows):
    """Toggle options, then confirm. Returns {key: bool} or None if cancelled.

    Arrow mode: up/down move (incl. the CONFIRM row), Enter/Space toggles an
    option or activates CONFIRM, q/Esc cancels.
    Number mode: 'N' or 'tN' toggles option N, 'c' confirms, 'q' cancels.
    Invalid input sets LAST_ERROR, rendered inline inside the panel on the
    next redraw (never printed below the frame). The panel body always
    reserves one error slot (blank when clean), so the frame height is
    constant. '?' (or 'h' in arrow mode) toggles a themed keybindings help
    panel drawn in place of the option list; in number mode '?'/'h' are
    intercepted as input text before validation."""
    global LAST_ERROR, HELP_OPEN
    LAST_ERROR = None
    HELP_OPEN = False
    confirm_label = ">> CONFIRM && RUN << "
    help_mode = "options_arrow" if arrows else "options_number"
    idx = 0  # index into opt_items; len(opt_items) == CONFIRM row
    while True:
        rows = [f"[{'x' if o['on'] else ' '}] {o['label']}" for o in opt_items]
        rows.append(confirm_label)
        clear()
        for ln in header_lines():
            out(ln)
        out()
        if HELP_OPEN:
            body = help_body(help_mode)
        else:
            body = T.render_list(rows, idx, THEME,
                                 lambda r, sel: r, arrows,
                                 WIDTH - 4, RENDERER)
            body = body + error_lines()
        for ln in T.panel("Step 3/3 - Options", body, THEME, WIDTH, RENDERER):
            out(ln)
        if arrows:
            out(status("Space/Enter toggles", "q cancels - ? help"))
            key = read_key()
            if HELP_OPEN:
                # While the overlay is up: ?/h/Esc/Enter close it; every
                # other key (incl. q) keeps its normal meaning.
                if key in ("?", "h", "esc", "enter"):
                    HELP_OPEN = False
                continue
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
            elif key in ("?", "h"):
                HELP_OPEN = True
        else:
            out(status("number mode", "N/tN toggle - c confirm - q cancel - ? help"))
            try:
                choice = input("number/tN to toggle, c to confirm, q to cancel: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return None
            if HELP_OPEN and (choice in ("?", "h") or choice == ""):
                # Overlay up: ?/h or an empty line (Enter) closes it.
                HELP_OPEN = False
                continue
            if choice in ("?", "h"):
                # Toggle help; never an invalid-choice error.
                HELP_OPEN = True
                continue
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

    enter_screen()  # alternate screen; no-op when off (plain/non-tty/NO_COLOR)
    try:
        return _run(arrows)
    except KeyboardInterrupt:
        # Ctrl-C: leave_screen() runs in the finally below (and via atexit);
        # exit 130 = the conventional SIGINT status. Documented contract.
        return 130
    finally:
        leave_screen()  # idempotent; runs before post-TUI prints in main()


def _run(arrows):
    """The TUI body. All output happens inside; post-TUI messages
    ('cancelled.', 'Done (exit code N)', errors) are returned, not printed,
    so main() can print them AFTER leave_screen() has restored the main
    buffer. Behavior is otherwise identical to the old monolithic run()."""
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

    # Step 0 (round 025): install vs verify vs repair -- the CLI's
    # --verify / --verify --fix passes as TUI menu actions.
    action = action_menu(arrows)
    if action is None:
        return 0, ["cancelled."]
    if action in ("verify", "fix"):
        rc = verify_action(arrows, fix=(action == "fix"))
        return rc, [f"Done (exit code {rc})."]

    # Step 1: family
    fam_items = [dict(cs.FAMILIES[k], _key=k) for k in cs.FAMILIES]
    fam = select("Step 1/3 - Which template family?",
                 fam_items,
                 lambda f, sel: f"{f['label']}  ({f['hub']})",
                 arrows)
    if fam is None:
        return 0, ["cancelled."]
    fam_key = fam["_key"]
    post = [f"\n[selected] {fam['label']}"]

    # Step 2: model (live list from caplift)
    if not cs.LMS_DIR.exists():
        return 1, [f"ERROR: LM Studio directory not found: {cs.LMS_DIR}"]
    lms = cs.find_lms()
    if not lms:
        return 1, ["ERROR: lms.exe not found (LM Studio CLI). Install LM Studio first."]
    try:
        caplift = cs.ensure_caplift()
        models = cs.caplift_json(caplift, lms, "--available").get("availableModels", [])
        tracked = cs.caplift_json(caplift, lms).get("wrappedModels", [])
    except SystemExit as e:
        return 1, [f"ERROR: {e}"]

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
        return 1, [f"\nNo {fam['label']} models found. Download a compatible GGUF in "
                   "LM Studio first, then re-run."]

    chosen = select(f"Step 2/3 - Which model? ({len(items)} found)",
                    items,
                    lambda it, sel: it["label"] + ("" if it["kind"] == "new" else "  [wrapped]"),
                    arrows)
    if chosen is None:
        return 0, ["cancelled."]

    model_key = chosen["model"].get("modelKey", "")
    is_rewrap = chosen["kind"] == "wrapped"
    post.append(f"\n[selected] {model_key}"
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
        return 0, ["cancelled."]

    # Confirm
    post.append("")
    post.append("-" * WIDTH)
    post.append("About to run:")
    post.append(f"  family : {fam['label']}")
    post.append(f"  model  : {model_key}")
    post.append("  options: " + (", ".join(k for k, v in opts.items() if v) or "(none)"))
    post.append("-" * WIDTH)
    try:
        go = input("Proceed? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        go = "n"
    if go not in ("", "y", "yes"):
        return 0, ["cancelled."]

    # Run (round 034): caplift_setup.run_install() runs behind the
    # in-frame progress board -- pack download / wrap / attach / verify,
    # each row showing running/ok/failed. Raw caplift output is captured,
    # never streamed mid-frame; the final result summary renders in-frame
    # (install_progress_screen), and the Done line is deferred to post-TUI
    # output after leave_screen().
    rc, prog, out_lines, error = run_install_tracked(
        family=fam_key, model_key=model_key,
        dry_run=opts["dry_run"], no_wrap=opts["no_wrap"],
        no_attach=opts["no_attach"], update_packs=opts["update_packs"],
        force_wrap=opts["force_wrap"], verbose=True)
    install_progress_screen(prog, rc, out_lines, error, arrows=arrows)
    post.append(f"\nDone (exit code {rc}). Restart LM Studio and select the wrapper.")
    return rc, post


def main(argv=None):
    # Theme list derived dynamically from themes.THEMES (round 011) so help
    # text can never go stale when the catalog grows; the default comes from
    # themes.DEFAULT_THEME, never hardcoded.
    theme_list = ", ".join(
        f"{name} (default)" if name == T.DEFAULT_THEME else name
        for name in T.THEMES)
    ap = argparse.ArgumentParser(
        description="Interactive TUI for the ponzles CapLift chat-template installer",
        epilog=f"Themes: {theme_list}.\n"
               "Set with --theme NAME or the TUI_THEME env var; "
               "--list-themes shows one-line vibes.")
    ap.add_argument("--no-arrows", action="store_true",
                    help="force number-input mode (no arrow keys / msvcrt)")
    ap.add_argument("--theme", metavar="NAME", default=None,
                    help=f"theme name (default: {T.DEFAULT_THEME}; "
                         "see --list-themes). "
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
    rc, post = run(arrows=not args.no_arrows)
    for line in post:  # after run()'s finally -> on the main buffer
        print(line)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
