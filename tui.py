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

Run directly:  python tui.py [--no-arrows]
Or via the installer:  python caplift_setup.py --tui
"""
import argparse
import os
import sys

# Make sure we can import the installer regardless of cwd.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caplift_setup as cs  # noqa: E402

IS_WINDOWS = os.name == "nt"
NO_ARROWS = False  # set by run() from --no-arrows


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


def hr(width=64):
    return "-" * width


# --- generic list selector --------------------------------------------------

def select(title, items, render, arrows):
    """Single-select list. Returns the selected item, or None if cancelled.

    Arrow mode: up/down (or j/k) move, Enter/Space select, q/Esc cancel.
    Number mode: type the number, q cancels."""
    if not items:
        print(title)
        print("  (no items)")
        return None
    idx = 0
    while True:
        if arrows:
            clear()
            print(title)
            print(hr())
            for i, item in enumerate(items):
                print(f" {'>' if i == idx else ' '} {render(item, i == idx)}")
            print(hr())
            print(" [up/down] move  [Enter] select  [q] cancel")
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
            print(title)
            print(hr())
            for i, item in enumerate(items):
                print(f"  {i + 1}) {render(item, False)}")
            print(hr())
            try:
                choice = input("number to select, q to cancel: ").strip()
            except (EOFError, KeyboardInterrupt):
                return None
            if choice.lower() == "q" or choice == "":
                return None
            if choice.isdigit() and 1 <= int(choice) <= len(items):
                return items[int(choice) - 1]
            print("invalid choice")


# --- options screen ---------------------------------------------------------

def options_screen(opt_items, arrows):
    """Toggle options, then confirm. Returns {key: bool} or None if cancelled.

    Arrow mode: up/down move (incl. the CONFIRM row), Enter/Space toggles an
    option or activates CONFIRM, q/Esc cancels.
    Number mode: 'N' or 'tN' toggles option N, 'c' confirms, 'q' cancels."""
    confirm_label = ">> CONFIRM && RUN << "
    idx = 0  # index into opt_items; len(opt_items) == CONFIRM row
    while True:
        if arrows:
            clear()
            print("Step 3/3 - Options  (Space/Enter toggles, q cancels)")
            print(hr())
            for i, o in enumerate(opt_items):
                print(f" {'>' if i == idx else ' '} [{'x' if o['on'] else ' '}] {o['label']}")
            print(f" {'>' if idx == len(opt_items) else ' '} {confirm_label}")
            print(hr())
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
            print("Step 3/3 - Options")
            print(hr())
            for i, o in enumerate(opt_items):
                print(f"  {i + 1}) [{'x' if o['on'] else ' '}] {o['label']}")
            print(f"  c) {confirm_label}")
            print(hr())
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
                print("invalid choice")
                continue
            if 1 <= n <= len(opt_items):
                opt_items[n - 1]["on"] = not opt_items[n - 1]["on"]
            else:
                print("invalid choice")


# --- main -------------------------------------------------------------------

def run(arrows=None):
    global NO_ARROWS
    if arrows is not None:
        NO_ARROWS = not arrows
    if arrows is None:
        arrows = sys.stdin.isatty() and not NO_ARROWS

    clear()
    print("=" * 64)
    print(" ponzles chat-template packs - CapLift installer (TUI)")
    print("=" * 64)
    print()
    print("Wraps an LM Studio GGUF with a ponzles chat-template pack")
    print("(6-level Reasoning Effort selector) and attaches the Jinja template.")
    if not arrows:
        print("(number-input mode: --no-arrows or non-interactive stdin)")
    print()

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
    print(hr())
    print("About to run:")
    print(f"  family : {fam['label']}")
    print(f"  model  : {model_key}")
    print("  options: " + (", ".join(k for k, v in opts.items() if v) or "(none)"))
    print(hr())
    try:
        go = input("Proceed? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        go = "n"
    if go not in ("", "y", "yes"):
        print("cancelled.")
        return 0

    # Run
    print()
    print("=" * 64)
    rc = cs.run_install(
        family=fam_key, model_key=model_key,
        dry_run=opts["dry_run"], no_wrap=opts["no_wrap"],
        no_attach=opts["no_attach"], update_packs=opts["update_packs"],
        force_wrap=opts["force_wrap"], verbose=True)
    print("=" * 64)
    print(f"\nDone (exit code {rc}). Restart LM Studio and select the wrapper.")
    return rc


def main():
    ap = argparse.ArgumentParser(
        description="Interactive TUI for the ponzles CapLift chat-template installer")
    ap.add_argument("--no-arrows", action="store_true",
                    help="force number-input mode (no arrow keys / msvcrt)")
    args = ap.parse_args()
    return run(arrows=not args.no_arrows)


if __name__ == "__main__":
    raise SystemExit(main())
