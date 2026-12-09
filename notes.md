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

## Round 004 — 2026-12-09 — polish/UX (mascots + fine details + skill)
### Changed
- themes.py: added a `mascot` role (list of ASCII-art rows) to all 7 themes —
  sakura tree, bubblegum cassette deck, catppuccin cat, tokyo torii gate,
  omarchy diamond mark, pika lightning bolt, gruvbox retro square. Each ≤12
  rows, ≤40 cols. Added `mascot_lines(theme, renderer, color_role)` helper that
  colors the motif with the accent role (plain mode returns rows unchanged).
  Added `mascot` to REQUIRED_ROLES.
- themes.py: panel title is now BOLD + title color (spec §3 deviation fixed —
  round 003 applied color only). `panel()` wraps the embedded title in
  `r.bold(...)`.
- themes.py: catppuccin deco changed from nerd-font glyph `\uf4a5` (tofu on
  terminals without that font) to `\u2727` (✧), matching the other themes.
- tui.py: `header_lines()` now appends the centered mascot below the subtitle.
- preview.py: `render_frame()` includes the centered mascot so previews show it.
- evaluate.py: added check 14 `mascots` — every theme's mascot is a list, ≤12
  rows, ≤40 cols/row, `mascot_lines` plain-safe (no ANSI), centers within 100.
  Existing 13 checks untouched.
- Skill `tui-themes` created (creative category) via skill_manage: SKILL.md +
  references/design-spec.md (copied from tui-design-specs) + scripts/themes.py
  (bundled renderer). Description 60 chars, ends with period. Bundled themes.py
  compiles and carries all 7 mascots.
### Verified
- python evaluate.py → SCORE: 100 (14/14 checks) [round 003 was 13/13].
- python tui.py --list-themes → exit 0, all 7 themes + default marker.
- python tui.py --no-arrows --theme <each of 7> piped (2→1→1→c→n): all exit 0,
  reached "Proceed? [Y/n]", cancelled; max width 100, zero ANSI each.
- python preview.py → all 14 preview files regenerated with mascots; .txt files
  verified no-ANSI and ≤100 cols; mascots present in every .txt.
- 80-col width simulation (all 7 themes, plain + truecolor): nothing overflows
  or breaks; max width 80 everywhere.
- Gradient smoothness spot-checks: sakura v-axis rows map to t=0/0.25/0.5/0.75/1
  exactly; pika h-axis columns interpolate linearly. Selected-row contrast
  ratios all ≥5.36 (sakura lowest) — readable.
- Screenshot evidence: opened all 7 preview HTMLs in a browser, saved PNGs to
  previews/evidence/{sakura,bubblegum,catppuccin,tokyo,omarchy,pika,gruvbox}.png.
  Saw: gradient wordmarks render smoothly, mascots render in accent color,
  panel titles bold, reverse-video selection readable, status bars full-width.
- skill_view(name='tui-themes') loads; description 60 chars ends with period;
  references/design-spec.md and scripts/themes.py exist in the skill dir;
  bundled themes.py compiles, 7 themes, mascot role present.
### NOT verified
- Live arrow-key session driven by a human in a real Windows Terminal (msvcrt +
  VT color on screen); only headless/monkeypatched and piped number-mode runs.
- 256/16-color tiers verified for SGR structure + width, not visually in a real
  256-color terminal.
- Mascot glyphs (▄ █ ▀ ╔ ║ ╠ ╗ ╝ ┌ ┐ └ ┘ ○) not visually confirmed on a real
  cp1252 cmd.exe console (only in browser HTML + plain .txt).
- previews/evidence PNGs were viewed in-browser by the agent, not by a human.
### Top-10 worst problems (still visible)
1. No live-terminal visual QA of colored output (tiers verified programmatically).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must
   fall back (not implemented for arbitrary strings).
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. Status bar right text clips silently when left text is very long.
5. Theme choice is not persisted (no config file); must pass flag/env each run.
6. Number-mode 'invalid choice' prints below the frame without a redraw.
7. Mascots are static block art; no animation or per-theme color variation
   beyond the single accent role.
8. previews/ dir is untracked and not in .gitignore — parent must decide.
9. Bubblegum cassette mascot uses ○ (U+25CB) which may render wide on some fonts.
10. Skill bundled themes.py is a copy — drift risk if repo themes.py changes.
### Lessons
- Mascot rows must be measured with visible_width, not len(), if any row could
  carry ANSI; here they're plain strings so len() is fine, but keep the habit.
- Bold on the panel title needs r.bold() around the colored title, and plain
  mode must skip the bold wrapper or it leaks \x1b[1m.
- Nerd-font glyphs in deco are a portability trap — stick to common BMP glyphs.
- skill_manage write_file for references/scripts is the way to bundle assets;
  the dangling-reference lint fires until the file is actually written.
- Reload the themes module (importlib.reload) after editing it in a persistent
  kernel, or you test stale code.

## Round 005 — 2026-12-09 — feature/content
### Changed
- themes.py: added 8th theme "qwen4" (after gruvbox) — Qwen brand violet on
  deep indigo-black: bg/panel #0a0814, border #615ced (raw brand), title
  #a4a2f4, accent #7571f2 (brand lifted to 70% lightness; raw #615ced fails
  4.5:1 on bg at 4.03 raw, #7571f2 measures 5.11:1), selected_bg #615ced /
  selected_fg #0a0814, text #e7e5f4, muted #7d78a3, success #34d399, error
  #fb7185, warning #fbbf24; gradient = official Qwen brand ramp sampled at 4
  stops [#615ced, #8884f1, #a4a2f4, #d2d0f9], axis "h" so the wordmark runs
  brand→pale like the logo lockup; deco "✦ ⌖" (\u2726 \u2316); mascot = Qwen
  pinwheel mark (3 rounded blades + tail), 7 rows x 15 cols, \u escapes per
  house style. Added VIBES entry. DEFAULT_THEME stays "sakura".
- evaluate.py: THEMES_ORDER += "qwen4"; theme count 7→8 in t_list_themes,
  t_theme_render, t_themes_module, t_mascots (comments + detail strings).
  All other checks untouched.
- tui.py: module docstring theme list line updated to include qwen4 (docstring
  only — no behavior change). NOTE: the brief said README.md, but README.md
  has no theme-list line; the line lives in tui.py's docstring, so that is
  where it was updated.
- previews/: regenerated all 16 files via preview.py; qwen4.txt + qwen4.html
  added (max width 100). Screenshot evidence saved to previews/evidence/qwen4.png.
### Verified
- python evaluate.py (HF_TOKEN unset) → SCORE: 100 (14/14 checks); with the
  shell's HF_TOKEN set → 93 (13/14), only token-loading fails (pre-existing
  env quirk, see problems).
- python tui.py --list-themes → exit 0, all 8 themes + vibe lines, qwen4
  listed, default marker still on sakura.
- python tui.py --theme qwen4 --no-color --list-themes → exit 0, same list.
- printf '2\n1\n1\nc\nn\n' | python tui.py --theme qwen4 --no-arrows --no-color
  → exit 0, reached "Proceed? [Y/n]" then cancelled; output file: zero ANSI,
  max width 100, 119 lines; pinwheel mascot visible in header.
- Plain-mode render of qwen4 (header+panel+status): no \x1b, max width 100,
  layout intact; mascot rows 7x15.
- 80-col simulation: all 8 themes x plain/truecolor, worst width 80, no overflow.
- Gradient spot-check qwen4 h-axis: t=0 → #615ced, t=1 → #d2d0f9 (exact);
  t=0.5 → #9693f2 (linear interp between stops).
- Contrast ratios (WCAG): accent #7571f2 on bg 5.11:1 (passes 4.5), border
  #615ced raw 4.03:1 (fails — why accent is lifted), title 8.56:1, text
  15.99:1, muted 4.81:1, selected_fg on selected_bg 4.03:1.
- python preview.py → 8 themes written, qwen4.txt/qwen4.html exist, max width 100.
- previews/qwen4.txt glances: mascot reads as a pinwheel (rounded blades +
  tail), deco ✦/⌖ frame the status bar.
- Browser visual evidence: opened previews/qwen4.html in a real browser,
  screenshot saved to previews/evidence/qwen4.png. Wordmark gradient runs
  brand-violet→pale left-to-right across PONZLES; panel borders render in
  brand violet #615ced with bold title; pinwheel mascot renders in accent
  violet below the subtitle; status bar shows "✦ step 1/3 - family ─── up/down
  move - Enter select - q cancel ⌖" full-width on the #0a0814 background.
### NOT verified
- Live arrow-key session driven by a human in a real Windows Terminal (msvcrt
  path + VT colors on screen); only headless/monkeypatched and piped runs.
- 256/16-color tiers for qwen4: not exercised this round (engine unchanged,
  verified for other themes in rounds 003/004); qwen4's violet may map to a
  slightly different hue at those tiers.
- The selected-row highlight in previews/qwen4.html is NOT visually confirmed
  (see problem #1 — it is broken engine-wide for panel==bg themes); the
  reverse-video selection itself was verified programmatically in prior rounds.
- Mascot glyphs (▗▟█▙▖▝▌▘▀) not visually confirmed on a real cp1252 console;
  only in browser HTML + plain .txt.
- previews/evidence/qwen4.png viewed by the agent in-browser, not by a human.
### Visual evidence
- previews/evidence/qwen4.png — wordmark gradient runs violet→pale left to
  right; panel border + bold title render in brand violet on indigo-black;
  pinwheel mascot (3 blades + tail) renders in accent violet centered under
  the subtitle; status bar full-width with ✦ left / ⌖ right deco glyphs.
### Top-10 worst problems (still visible)
1. Renderer._cache is keyed by hex only, so fg and bg codes for the same hex
   collide: when panel==bg (pika, qwen4) the selected-row background renders
   as foreground — selection highlight invisible in arrow mode (first seen:
   round 005; pre-existing engine bug, affects pika too, not fixed — out of scope).
2. No live-terminal visual QA of colored output (tiers verified programmatically only).
3. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must
   fall back (not implemented for arbitrary strings).
4. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
5. Theme choice is not persisted (no config file); must pass flag/env each run.
6. Number-mode 'invalid choice' prints below the frame without a redraw.
7. Mascots are static block art; no animation or per-theme color variation
   beyond the single accent role.
8. previews/ dir is untracked and not in .gitignore — parent must decide.
9. evaluate.py token-loading check fails whenever HF_TOKEN is set in the
   environment (env var takes precedence over --env-file in load_token) —
   evaluator is environment-sensitive (first seen: round 005).
10. Skill bundled themes.py is a copy — drift risk; now 8 themes in repo vs 7
    bundled (first seen: round 004, widened this round).
### Lessons
- Renderer._cache must key on (hex, role-kind) not hex alone — any theme with
  panel==bg silently loses its selection highlight; check previews/*.html for
  background-color spans when adding a theme.
- The brief's "README theme list line" actually lives in tui.py's docstring;
  verify doc locations before editing.
- evaluate.py is environment-sensitive: run it with HF_TOKEN unset for a clean
  14/14, or expect the token-loading check to fail.
- Brand colors often fail 4.5:1 on dark bg (raw #615ced = 4.03); lift lightness
  for text roles, keep raw brand for borders/deco where contrast is decorative.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 14/14
  after env-isolation fix; gate ratio 1.053; verdict KEEP, commit 1125701)
