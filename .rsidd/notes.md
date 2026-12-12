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

## Round 008 — 2026-12-11 — feature/content (theme persistence)
### Changed
- tui.py: theme choice now persists. `_config_path()` -> %LOCALAPPDATA%/
  qwen-templates-installer/theme.txt (Windows) or $XDG_CONFIG_HOME/... 
  (elsewhere). `save_theme(name)` writes a valid name (refuses invalid,
  never raises); `load_saved_theme()` reads it back (garbage -> None).
  Resolution order: --theme flag > TUI_THEME env > saved file > default.
  `main()` saves on explicit --theme. Docstring corrected: selection is now
  '▸' cursor + bold accent (was stale 'reverse-video'), persistence noted.
- evaluate.py: +1 check `t_theme_persist` (check 17), total 17. Round-trip,
  invalid-name refusal, garbage-file safety, full precedence chain, missing
  file -> default. +import os (was missing; LSP caught it).
### Verified
- python evaluate.py (HF_TOKEN unset) -> SCORE: 100 (17/17), exit 0.
- Precedence chain exercised end-to-end in the check (flag > env > file >
  default), including the env-leak bug the first draft had (test caught it:
  TUI_THEME set in one step leaked into the next assertion).
- Gate: snapshot .rounds/008, check ratio 1.019, VERDICT: KEEP.
### NOT verified
- Real interactive run (arrow keys through the real TUI with persistence on)
  — headless monkeypatched checks only; no pty session this round.
- XDG path on a real Linux box (code path written, exercised only on Windows
  layout; the fallback branch is untested here).
- What happens when LOCALAPPDATA is unwritable (save_theme returns False,
  untested against a real permission error).
### Top-10 worst problems (carry forward, updated)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. ~~Theme choice is not persisted~~ FIXED this round (check 17 pins it).
5. Number-mode 'invalid choice' prints below the frame without a redraw.
6. Mascots are static block art; no animation or per-theme color variation.
7. previews/ dir untracked decision still open (evidence PNGs are tracked).
8. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
9. Skill bundled themes.py is a copy — drift risk; 8 themes repo vs 7 bundled.
10. Selected-row contrast floor pinned at 4.5:1 by check 16 (qwen4 5.11:1 worst).
### Lessons
- A test that mutates env must pop the var before the next assertion or the
  leak becomes a false failure — the precedence test caught exactly this.
- Persistence checks should monkeypatch the path resolver, not the real
  config dir, so the suite never writes to the user's actual profile.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 17/17
  after persistence feature + check; gate ratio 1.019; verdict KEEP)

## Round 009 — 2026-12-12 — harden/evaluator (repair .rsidd/ migration)
### Changed
- .rsidd/evaluate.py: ROOT was Path(__file__).parent — after commit 90f3451
  moved the evaluator into .rsidd/, every check resolved against .rsidd/ and
  failed (0/17 baseline). ROOT now parent.parent. t_dry_run() also needed
  sys.path.insert(0, ROOT) (previously relied on script cwd). Docstring
  updated: run as `python .rsidd/evaluate.py` from anywhere.
- Cron prompt self-check: rotation table updated with rounds 008 + 009.
### Verified
- python .rsidd/evaluate.py (HF_TOKEN unset) -> SCORE: 100 (17/17), exit 0.
- Gate: snapshot .rsidd/rounds/009 (stash/pop kept it pre-fix), check ratio
  1.001, test-cmd PASSED, VERDICT: KEEP.
### NOT verified
- The pre-fix 0/17 run was observed in this session before the fix; no
  automated regression test pins the ROOT location (a future move back to
  repo root would break it the same way — acceptable; the docstring names
  the expected location).
### Top-10 worst problems (carry forward)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. Number-mode 'invalid choice' prints below the frame without a redraw.
5. Mascots are static block art; no animation or per-theme color variation.
6. previews/ dir untracked decision still open (evidence PNGs are tracked).
7. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
8. Skill bundled themes.py is a copy — drift risk; 8 themes repo vs 7 bundled.
9. Selected-row contrast floor pinned at 4.5:1 by check 16 (qwen4 5.11:1 worst).
10. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
    ROOT resolution (round 009 was exactly this).
### Lessons
- Moving a script changes its __file__-relative assumptions; every path
  resolution must be re-audited in the same commit as the move.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 17/17;
  gate ratio 1.001; verdict KEEP)

## Round 010 — 2026-12-12 — polish/UX (previews regenerated + visual review)
### Changed
- previews/: all 16 files regenerated via preview.py (byte-identical to the
  008-era output — no code changed, confirming determinism).
- previews/evidence/: added sakura-full.png, qwen4-full.png, tokyo-full.png —
  full-frame 1000px browser captures at 100-col viewport (the round-006
  cursor shots were viewport-clipped; these show the complete frame incl.
  status bar and panel right edge).
- Visual review (session 'tui-themes', reused per skill rule): sakura — pink
  gradient wordmark, blossom mascot, ▸ cursor + bold accent row 1, rounded
  panel complete, status bar 'q cancels ✦'. qwen4 — violet brand ramp,
  pinwheel mascot on indigo, borders/cursor intact. tokyo — blue/teal
  gradient, desk mascot, borders clearly visible (round-007 lift holds).
  No defects found; no code changes needed this round.
### Verified
- python .rsidd/evaluate.py (HF_TOKEN unset) -> SCORE: 100 (17/17), exit 0.
- python preview.py -> 8 themes x {.txt,.html}, max width 100 each.
- Gate: snapshot .rsidd/rounds/010, ratio 1.000, test-cmd PASSED, VERDICT: KEEP.
- Visual: 3 full-frame screenshots reviewed (what-was-seen above).
### NOT verified
- The other 5 themes not screenshotted this round (programmatically covered
  by checks 12-16; sakura/qwen4/tokyo are the representative set).
- Live Windows Terminal rendering (browser HTML evidence only).
### Top-10 worst problems (carry forward)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. Number-mode 'invalid choice' prints below the frame without a redraw.
5. Mascots are static block art; no animation or per-theme color variation.
6. previews/ dir untracked decision still open (evidence PNGs are tracked).
7. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
8. Skill bundled themes.py is a copy — drift risk; 8 themes repo vs 7 bundled.
9. Selected-row contrast floor pinned at 4.5:1 by check 16 (qwen4 5.11:1 worst).
10. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
    ROOT resolution (round 009 was exactly this).
### Lessons
- Regenerating previews with unchanged code is a determinism check: identical
  bytes means the renderer has no hidden state or timestamp leakage.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 17/17;
  gate ratio 1.000; verdict KEEP; 3 full-frame screenshots reviewed)

## TUI theme campaign (2026-12-08)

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
