# notes.md — qwen-templates-installer

Budget (TUI theme campaign, started 2026-12-08): max 2 rounds. Done = design
spec pushed to private repo (tui-design-specs) + theme system live in tui.py +
tui-themes skill created + evaluator green. Controller: Hermes cron session
(2026-12-08 23:49 EST). Prior campaign (rounds 001-002) archived in
notes-archive.md.

Leaderboard:

| Round | Job | Correctness | Robustness | Perf | UX | Verdict |
|-------|-----|------------|------------|------|----|---------|
| 001 | feature/content | 100 | 100 | - | 100 | KEEP (evaluator 8/8, ratio 1.499) |
| 002 | feature/content | 100 | 100 | - | 100 | KEEP (evaluator 10/10, ratio 1.412) |

## TUI theme campaign (2026-12-08)

### Kickoff (controller's calls, recorded)
- Research + design spec live in the PRIVATE repo H:\HermesWorkspace\tui-design-specs
  (docs/tui-research.md, docs/design-spec.md) — pushed as 0c3e08d and 66c336c.
- Code (themes.py, tui.py) stays in this public repo; skill via skill_manage.
- 7 themes: sakura (default), bubblegum, catppuccin, tokyo, omarchy, pika, gruvbox.
- Evaluator: python evaluate.py; TUI checks (list-themes, per-theme plain
  render, width <= 100) added in round 1.
- Hard rules: never run the real installer against LM Studio (dry-run only);
  never touch caplift_setup.py behavior; one child/round serial.
- Evaluator baseline before campaign: SCORE 100 (10/10).

## Round 003 — 2026-12-08 — feature/content (TUI theme engine)
### Changed
- NEW themes.py (528 lines, stdlib only): THEMES catalog of 7 themes per
  design-spec.md §10 (all 15 roles incl. gradient/gradient_axis/deco); color
  tier detection (truecolor/256/16/plain; NO_COLOR, non-TTY, --no-color;
  Windows VT processing via ctypes ENABLE_VIRTUAL_TERMINAL_PROCESSING=0x0004
  in try/except); Renderer with fg/bg/bold/role helpers + xterm-256 and
  16-color nearest mapping; ANSI-aware visible_width/clip/pad; linear RGB
  gradient interpolation; 5-row pixel font (A-Z, 0-9, space, . - ! ? : /);
  wordmark() gradient-filled per axis; panel() rounded box with embedded
  title; status_bar() accent-left/muted-right with ─ separators; render_list()
  reverse-video arrow mode + numbered accent mode.
- tui.py refactored onto themes.py: pixel wordmark 'PONZLES' header (41 cols)
  + muted subtitle, panels for every screen, status bar on every screen,
  WIDTH=100 cap with safe clipping. Kept: select()/options_screen() exact
  signatures, read_key() module-level (monkeypatchable), clear(), --no-arrows,
  3-step flow, msvcrt arrows, number fallback, q/Esc cancel, confirm prompt,
  run_install call. New flags: --theme NAME (default sakura), --list-themes
  (exit 0, names + vibe), --no-color; TUI_THEME env honored when --theme
  absent; unknown theme name falls back to sakura.
- evaluate.py: +3 checks (11 list-themes, 12 per-theme plain render <=100 cols
  no ANSI, 13 themes.py structure/roles/helpers). Existing 10 untouched.
- NEW preview.py: renders one list-screen frame per theme to previews/<theme>.txt
  (plain) and previews/<theme>.html (styled <pre>, inline rgb colors, theme bg,
  monospace). Run: wrote all 14 files.
### Verified
- python evaluate.py → SCORE: 100 (13/13 checks) [before campaign: 100 (10/10)]
- python tui.py --list-themes → exit 0, lists all 7 themes + default marker.
- python tui.py --no-arrows --theme <each of 7> with piped input
  (2 → 1 → 1 → c → n): all exit 0, reached "Proceed? [Y/n]" then cancelled;
  per-theme output files checked: max width 100, zero ANSI, 84 lines each.
- python preview.py → previews/{sakura,bubblegum,catppuccin,tokyo,omarchy,pika,gruvbox}.{txt,html}
  all exist (14 files); .txt files verified no-ANSI and <=100 cols; .html
  verified to contain styled <pre> with rgb() colors (opened sakura.html in a
  browser: gradient spans render, body bg rgb(22,13,26)).
- python tui.py --help shows --theme/--list-themes/--no-color.
- Tiers: truecolor/256/16/plain all render all 7 themes <=100 cols; plain
  emits no ANSI; NO_COLOR env forces plain in a real subprocess run.
- Gradient interpolation spot-checks: sakura v-axis row0=#ff9ec4 row4=#ffffff;
  pika h-axis row0 left=#f7d64e right=#e85a4f. Exact matches.
- Headless arrow-mode select/options_screen with monkeypatched read_key and
  fake caplift data (monkeypatched find_lms/ensure_caplift/caplift_json):
  navigation, toggle, confirm all correct; full run() end-to-end with fake
  data cancels at confirm, rc=0. Real installer never run against LM Studio.
### NOT verified
- Live arrow-key session driven by a human in a real Windows Terminal (msvcrt
  path + VT color output on screen); only headless/monkeypatched and piped
  number-mode runs were exercised.
- 256/16-color tiers were verified for correct SGR structure and width, not
  visually in a real 256-color terminal.
- previews/*.html were verified structurally + one opened in a browser; the
  other 6 were not visually inspected.
### Top-10 worst problems (still visible)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — long words (>19 chars) would exceed 100 cols; caller must fall back (not implemented for arbitrary strings).
3. Catppuccin deco uses nerd-font glyph \uf4a5 — renders as tofu on terminals without that font.
4. clear() still shells out to cls/clear per frame (flicker on some terminals); no alternate-screen buffer.
5. Panel titles are not bold (spec suggests bold+title color); only color applied.
6. Status bar right text clips silently when left text is very long.
7. No mascot/deco motif inside panels (spec round-2 item, deco only in status bar).
8. Theme choice is not persisted (no config file); must pass flag/env each run.
9. Number-mode 'invalid choice' prints below the frame without a redraw.
10. previews/ dir is untracked and not in .gitignore — parent must decide whether to commit or ignore it.
### Lessons
- Font rows are 5-char strings, not lists of ints — index per character, not per row; a wrong assumption here silently rendered blank wordmarks.
- Keep a module-level safe default renderer in tui.py so evaluator imports (which call select/options_screen directly without init_theme) never hit None.
- Status bar width math must account for the two spaces around the ─ run; off-by-2 caused clip() to append a stray reset in plain mode (caught by the no-ANSI check).
- clip() should only append a reset when the source actually contained ANSI, otherwise plain-mode output leaks \x1b[0m.
- 256-color mapping needs the palette INDEX, not the nearest RGB tuple.
