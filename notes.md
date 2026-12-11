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

## Round 007 — 2026-12-11 — harden/evaluator (WCAG contrast check)
### Changed
- evaluate.py: +1 check `t_text_contrast` (check 16), total 16. WCAG relative
  luminance + contrast ratio; every theme's text/accent roles must be >= 4.5:1
  on bg, muted/title/border >= 3:1. Mascot/gradient roles exempt (decorative).
- themes.py: tokyo border #545c7e -> #5f6993 (was 2.61:1, below 3:1 floor);
  omarchy border #3a3f4d -> #626b80 (was 1.77:1). Both still read as the same
  cool-slate accent; only lightness raised. All other themes passed unchanged.
- previews/: regenerated all 16 files (border changes visible in tokyo/omarchy).
### Verified
- python evaluate.py (HF_TOKEN unset) -> SCORE: 100 (16/16), exit 0.
- New check fails correctly on the old borders (verified before fix: tokyo
  2.61:1, omarchy 1.77:1 both raised AssertionError).
- python preview.py -> 8 themes x {.txt,.html} rewritten, max width 100 each.
- Gate: snapshot .rounds/007, check ratio 1.000, VERDICT: KEEP.
### NOT verified
- Live-terminal visual of the two new borders (preview HTML only; the change
  is two hex values, programmatic contrast check is the evidence).
- The contrast formula itself (WCAG 2.x sRGB) not cross-checked against an
  external calculator; implementation is the standard textbook one.
### Top-10 worst problems (carry forward, updated)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. Theme choice is not persisted (no config file); must pass flag/env each run.
5. Number-mode 'invalid choice' prints below the frame without a redraw.
6. Mascots are static block art; no animation or per-theme color variation.
7. previews/ dir untracked decision still open (evidence PNGs are tracked).
8. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
9. Skill bundled themes.py is a copy — drift risk; 8 themes repo vs 7 bundled.
10. Selected-row contrast depends on accent fg only; floor now pinned at 4.5:1
    by check 16 (qwen4 5.11:1 is the current worst).
### Lessons
- An evaluator check is only as good as the first thing it fails on: write it,
  run it against current state, and let it surface real defects (two borders)
  before committing to a green suite.
- Decorative roles (mascot, gradient stops, borders-as-art) need a different
  floor than text roles; one blanket 4.5:1 rule would have failed valid themes.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 16/16
  after contrast check + 2 border fixes; gate ratio 1.000; verdict KEEP)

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

## Round 006 — 2026-12-10 — harden/evaluator (selection-cursor check)
### Changed
- evaluate.py: +1 check `t_selection_render` (check 15), registered as
  check("selection-render", ...) — total now 15. Verifies the 32de50c
  contract via themes.render_list directly, all 8 themes:
  arrow mode: selected row starts with '▸' (plain) / accent fg 38;2 (truecolor)
  and is bold-wrapped; exactly one '▸' across a 3-item list; unselected rows
  start with two spaces, no '▸', no bold; NO background SGR (48x) on any row —
  the old full-width reverse-video bar can never regress silently.
  Number mode: '1) 2) 3)' present, no '▸'. Width: every row visible_width
  <= 100 in all three modes. Existing 14 checks untouched.
- notes.md: Rounds 003 + 004 blocks rotated to notes-archive.md (budget rule;
  notes.md back to ~183 lines, Round 005 + 006 remain).
- previews/: regenerated all 16 files via preview.py (post-32de50c frames).
### Verified
- python evaluate.py (HF_TOKEN unset) → SCORE: 100 (15/15 checks), exit 0.
- python preview.py → 8 themes x {.txt,.html} rewritten, max width 100 each.
- Browser visual evidence (session 'tui-themes'): previews/evidence/
  sakura-cursor.png + qwen4-cursor.png. Sakura: ▸ cursor on row 1, pink bold
  accent text, unselected rows plain text color, no reverse-video bar, no
  glitch. qwen4: ▸ cursor + bold violet accent on row 1, panel borders/pinwheel
  mascot intact on indigo-black, no glitch. HTML source spot-check: selection
  row spans carry only fg + font-weight (the only bg span is the panel body
  fill, matching theme bg — not a selection bar).
### NOT verified
- Live arrow-key session in a real Windows Terminal (msvcrt + VT on screen);
  headless/monkeypatched and browser-HTML evidence only.
- 256/16-color tiers of the new cursor rendering (check exercises plain +
  truecolor only; engine code path is tier-generic but unexercised here).
- The other 6 themes were not re-screenshotted this round (check 15 covers
  them programmatically; sakura + qwen4 are the representative visuals).
- previews/evidence PNGs viewed by the agent in-browser, not by a human.
### Top-10 worst problems (carry forward + update)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. Theme choice is not persisted (no config file); must pass flag/env each run.
5. Number-mode 'invalid choice' prints below the frame without a redraw.
6. Mascots are static block art; no animation or per-theme color variation.
7. previews/ dir is untracked and not in .gitignore — parent must decide.
8. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates it itself, but ambient env still affects dry-run paths).
9. Skill bundled themes.py is a copy — drift risk; 8 themes in repo vs 7 bundled.
10. Selected-row contrast now depends on accent fg only; themes with weak
    accent-on-bg contrast lose selection salience (qwen4 accent 5.11:1 is the
    floor — any future darker accent would hurt).
(REMOVED this round: old #1 Renderer._cache fg/bg collision — the
selection-cursor fix 32de50c no longer uses bg for selection, so the
collision is no longer user-visible; _cache still keyed by hex alone, latent.)
### Lessons
- Assert on the SGR pattern (no 48x codes), not just glyph presence — that is
  what actually pins the anti-regression contract of 32de50c.
- A per-row content assertion must match the row's own content (selected row
  holds only its own text); asserting all items in one row fails confusingly.
- Rotating the oldest notes block first keeps notes.md near the ~200-line
  budget; do it before appending, not after.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 15/15
  after new selection-render check; gate ratio 1.038; verdict KEEP; previews
  regenerated; visual evidence sakura-cursor.png + qwen4-cursor.png reviewed:
  ▸ cursor + bold accent, no reverse-video bar)
