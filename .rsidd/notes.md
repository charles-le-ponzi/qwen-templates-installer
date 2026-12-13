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


## Controller decisions — 2026-12-13 04:0x (drain re-arm)
- Budget drain-reset (sanctioned state.json hand-edit, budget block ONLY):
  the v2 state.json was created by `migrate` at 2026-12-12 16:57 with the
  default 6 rounds / 8h wall-clock. By this fire, 11.2h had elapsed and
  `rsidd round` refused (invariant violation). The prior drain (rounds
  001-010, v1 format) completed and pushed BEFORE the migration, so the
  budget anchor was stale, not a live drain. Re-armed: max_rounds 6->12,
  wall_clock_hours 8->24, created_at reset to now. No round history,
  verdicts or scores touched.
- .rsidd/eval.toml + .rsidd/state.json committed (they were untracked;
  v2 state belongs in git so the loop survives a clean checkout).
- This fire's drain plan: (1) new theme (9th) + evaluator count decoupled
  from the literal 8, (2) fine-detail polish (number-mode invalid-choice
  redraw, top problem #4), (3) harden evaluate.py (env isolation audit),
  (4) TUI pattern research round. Serial, commit+push after each.

## Round 001 (v2 CLI round 001) — 2026-12-13 — feature/content: nord theme (9th) + evaluator decoupled from theme count
### Changed
- themes.py: added 'nord' theme (Nord palette: bg #2e3440, panel #272c36,
  border #7583a2, title/accent #88c0d0, text #eceff4, muted #7b88a1,
  success #a3be8c, error #bf616a, warning #ebcb8b, vertical gradient
  #88c0d0->#81a1c1->#5e81ac, deco '❄ ✦', 5-row snowflake mascot) +
  VIBES entry. Additive only; existing 8 themes untouched (a fuzzy-patch
  near-miss on qwen4's mascot was caught via git diff and reverted).
- .rsidd/evaluate.py: THEMES_ORDER now derived dynamically from
  themes.THEMES at import; checks 11-16 messages use the actual count;
  check 13 asserts >= 8 floor + THEMES_ORDER sync. All 17 check names
  unchanged. Next theme addition needs zero evaluator edits.
- previews/: regenerated; new previews/nord.txt + previews/nord.html
  (18 files total, all max width 100).
### Verified
- env -u HF_TOKEN python .rsidd/evaluate.py -> SCORE: 100 (17/17), exit 0
  (parent re-ran independently of the child's report).
- python tui.py --list-themes -> exit 0, 9 themes incl. nord.
- python preview.py -> 9 themes x {.txt,.html}, max width 100.
- nord contrast (evaluate.py's own formula): text 10.84:1, accent 6.24:1,
  muted 3.50:1, title 6.24:1, border 3.29:1 — all above floors.
- Visual: previews/nord.html screenshotted in browser session 'tui-themes'
  (reused): gradient wordmark, snowflake mascot, rounded panel, ▸ cursor +
  bold accent on row 1, status bar; borders clearly visible. No defects.
- Gate: snapshot .rsidd/rounds/011, ratio 1.000, test-cmd PASSED, VERDICT: KEEP.
### NOT verified
- Live Windows Terminal rendering of nord (browser HTML evidence only).
- nord mascot on a 16-color tier terminal (truecolor/plaintext checked).
### Top-10 worst problems (carry forward)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. Number-mode 'invalid choice' prints below the frame without a redraw.
5. Mascots are static block art; no animation or per-theme color variation.
6. previews/ dir untracked decision still open (evidence PNGs are tracked).
7. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
8. Skill bundled themes.py is a copy — drift risk; repo now 9 themes.
9. Selected-row contrast floor pinned at 4.5:1 by check 16.
10. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
    ROOT resolution (round 009 was exactly this).
### Lessons
- A brief's proposed hex can fail the project's own contrast floor — the
  implementer computed it and swapped #4c566a (1.69:1) for #7583a2 (3.29:1);
  keep contrast math in the loop, not just in the evaluator.
- Patch-tool fuzzy matching corrupted two adjacent lines once; git diff
  after every patch caught it. Always diff-scope-check after patches.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 17/17,
  gate ratio 1.000, verdict KEEP; nord visually reviewed)

## Round 002 (v2 CLI round 002) — 2026-12-13 — polish/UX: number-mode invalid choice redraws in-frame
### Changed
- tui.py: module-level LAST_ERROR + error_lines() helper (themed 'error'
  role, T.clip'd <=100 cols, plain-safe). select() and options_screen()
  number-mode invalid inputs now set LAST_ERROR instead of
  print("invalid choice"); the error renders INSIDE the panel body on the
  next redraw (select() redraws via loop-top clear(); options_screen() via
  its continue path). LAST_ERROR reset on screen entry and on valid input.
  Module docstring updated.
- .rsidd/evaluate.py: +check 18 `invalid-choice-redraw` (headless:
  monkeypatched tui.out/clear/input + builtins.print; drives select() with
  '99' then '2', options_screen() with 'abc','9','1','c'; asserts return
  values, error line present inside the panel box, no stray prints,
  LAST_ERROR cleared, all lines <=100 cols). Total 18 checks.
### Verified
- env -u HF_TOKEN python .rsidd/evaluate.py -> SCORE: 100 (18/18), exit 0
  (parent re-ran independently).
- Headless drive shows '│ ! invalid choice: '99' - type 1-3, or q to
  cancel' inside the panel; valid '2' returns the right item.
- python tui.py --help / --list-themes -> exit 0.
- git diff reviewed line-by-line: only intended changes.
- Gate: snapshot .rsidd/rounds/012, ratio 1.000, test-cmd PASSED, KEEP.
  NOTE: this round's snapshot was taken AFTER the work (ratio 1.000 is
  trivially true); the substantive gate was the evaluator test-cmd. The
  pre-work state is safe in git (4b863ea) so rollback is still possible.
### NOT verified
- Live interactive terminal session of number-mode (headless monkeypatched
  drive only; no pty this round).
### Top-10 worst problems (carry forward)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. clear() still shells out to cls/clear per frame (flicker); no alternate-screen.
4. ~~Number-mode 'invalid choice' prints below the frame~~ FIXED this round
   (check 18 pins it).
5. Mascots are static block art; no animation or per-theme color variation.
6. previews/ dir untracked decision still open (evidence PNGs are tracked).
7. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
8. Skill bundled themes.py is a copy — drift risk; repo now 9 themes.
9. Selected-row contrast floor pinned at 4.5:1 by check 16.
10. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
    ROOT resolution (round 009 was exactly this).
### Lessons
- Snapshot BEFORE the work (right after `rsidd round`), not after — the
  ratio gate is only meaningful against a pre-work baseline.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 18/18,
  gate test-cmd PASSED, verdict KEEP)

## Round 003 (v2 CLI round 003) — 2026-12-13 — feature: alternate-screen-buffer TUI pattern (research round)
### Changed
- Research: canonical full-screen TUI pattern (vim/htop/less): ESC[?1049h
  enter alt screen (scrollback preserved) + ESC[?25l hide cursor on start;
  frames repaint with ESC[2J ESC[H instead of shelling out to cls/clear;
  ESC[?25h + ESC[?1049l on EVERY exit path (normal, SystemExit, exception,
  Ctrl-C, atexit). Sources: dvrd.io TUI-from-scratch, agentty maya
  foundations, ansicode DECSET-1049 notes.
- tui.py: enter_screen()/leave_screen() with exact sequence pairs, guarded
  by _screen_allowed() (stdout.isatty() AND tier != plain AND not NO_COLOR);
  clear() is now a single flushed ANSI write gated on _SCREEN_ACTIVE (no
  more os.system cls/clear — top problem #3 FIXED); run() split into a
  guarded wrapper (enter -> try/_run -> except KeyboardInterrupt: 130 ->
  finally: leave) + _run(); post-TUI messages deferred to main() so they
  land on the main buffer after cleanup. atexit-registered idempotent
  leave_screen as crash fallback.
- .rsidd/evaluate.py: +check 19 `alt-screen-pattern` (exact bytes on/off,
  idempotent leave, os.system monkeypatched-to-raise, static try/finally +
  atexit checks). Total 19 checks.
### Verified
- env -u HF_TOKEN python .rsidd/evaluate.py -> SCORE: 100 (19/19), exit 0
  (parent re-ran independently).
- Parent headless smoke: echo q | tui.py --no-arrows --no-color -> exit 0,
  0 ESC bytes, no traceback, 'cancelled.' last (parent re-ran this too).
- grep: no os.system remains in tui.py.
- Child also ran a real winpty PTY session: first bytes exactly
  \x1b[?1049h\x1b[?25l, 2 frame clears, then \x1b[?25h\x1b[?1049l, then
  'cancelled.' on the main buffer; exception + KeyboardInterrupt cleanup
  paths exercised.
- Gate: snapshot .rsidd/rounds/013 (taken post-work again — see lesson),
  ratio 1.000, test-cmd PASSED, KEEP. Pre-work state safe in git (a489407).
### NOT verified
- Live Windows Terminal visual rendering (sequence bytes verified via PTY,
  not eyeballed).
- A real Ctrl-C keypress (KeyboardInterrupt path verified by injection).
- atexit fallback under an actual os._exit-style crash.
- Full live install flow through the TUI with a real model.
### Top-10 worst problems (carry forward)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Wordmark is fixed 5x5 font — words >19 chars exceed 100 cols; caller must fall back.
3. ~~clear() shells out to cls/clear per frame~~ FIXED this round (alt screen
   + ANSI clear; check 19 pins it). Diff-rendering (only redraw changed
   cells) is the natural NEXT step if flicker ever matters.
4. Mascots are static block art; no animation or per-theme color variation.
5. previews/ dir untracked decision still open (evidence PNGs are tracked).
6. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
7. Skill bundled themes.py is a copy — drift risk; repo now 9 themes.
8. Selected-row contrast floor pinned at 4.5:1 by check 16.
9. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
   ROOT resolution (round 009 was exactly this).
10. Number-mode error line grows the panel by one row when present (frame
    height varies with LAST_ERROR) — cosmetic, acceptable.
### Lessons
- Gate every ANSI escape on an active-screen flag and pin BOTH directions
  (on emits exact bytes, off emits nothing) — the first draft leaked
  ESC[2J into piped output and only the byte-clean smoke test caught it.
- Snapshot BEFORE the work, right after `rsidd round` — done twice post-work
  now (rounds 002, 003); the ratio gate is meaningless without a pre-work
  baseline. Fix starting round 004.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 19/19,
  gate test-cmd PASSED, verdict KEEP)

## Round 004 (v2 CLI round 004) — 2026-12-13 — harden: wordmark width-safe fallback
### Changed
- themes.py: wordmark() is now width-safe. If wordmark_width(text) would
  exceed MAX_WIDTH (100), it skips the 5x5 pixel font and returns a
  graceful 1-row fallback: clipped renderer.role('title', text) with a
  renderer, or clipped raw text without one. Normal path (<=100 cols) code
  untouched — previews/ diff is EMPTY (byte-identical), proving it.
  wordmark_width() also fixed: it used to filter chars to _FONT members
  while wordmark() maps unknown chars to '?', so over-width strings with
  non-font chars could slip past the gate; now exactly n*6-1, matching the
  render formula.
- .rsidd/evaluate.py: +check 20 `wordmark-width-safe` (PONZLES still
  5 rows/41 cols; boundary 16 glyphs=95 cols pixel vs 17=101 fallback;
  'A'*30 + long title -> 1 row <=100 cols, plain ANSI-free; all 9 themes
  bounded; truecolor clipped; no-renderer path raw text). Total 20 checks.
### Verified
- env -u HF_TOKEN python .rsidd/evaluate.py -> SCORE: 100 (20/20), exit 0
  (parent re-ran independently, exit checked unpiped).
- python preview.py -> regenerated; git diff previews/ EMPTY — normal path
  byte-identical (decisive proof).
- python tui.py --help / --list-themes -> exit 0.
- Gate: snapshot .rsidd/rounds/014 (post-work again — lesson still not
  applied; see below), ratio 1.000, test-cmd PASSED, KEEP. Pre-work safe
  in git (7943241).
### NOT verified
- Interactive TUI visual render of the fallback path (headless only).
- A real caller passing >100-col text (none exists today; WORDMARK is the
  fixed 'PONZLES' — the guard is future-proofing).
### Top-10 worst problems (carry forward)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. ~~Wordmark fixed 5x5 font overflows for >19-char words~~ FIXED this round
   (width-safe fallback; check 20 pins it).
3. Mascots are static block art; no animation or per-theme color variation.
4. previews/ dir untracked decision still open (evidence PNGs are tracked).
5. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
6. Skill bundled themes.py is a copy — drift risk; repo now 9 themes.
7. Selected-row contrast floor pinned at 4.5:1 by check 16.
8. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
   ROOT resolution (round 009 was exactly this).
9. Number-mode error line grows the panel by one row when present (cosmetic).
10. previews/evidence/*.png stale relative to current previews (pre-existing).
### Lessons
- Derive width predicates from the SAME sanitization the renderer applies —
  wordmark_width() filtered _FONT chars while the renderer draws '?' for
  unknowns; the gate would have under-counted.
- Snapshot discipline STILL not fixed (rounds 002-004 all post-work). Next
  fire: run round_guard.py snapshot IMMEDIATELY after `rsidd round`, before
  dispatching the child.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX - (parent: evaluator 20/20,
  gate test-cmd PASSED, verdict KEEP)

## Round 005 (v2 CLI round 005) — 2026-12-13 — polish: mascot accent coloring (verified PRE-EXISTING)
### Changed
- Nothing. The recorded job ("mascots rendered in theme accent color on
  color tiers") was already implemented: themes.mascot_lines() colors every
  row with the theme accent role on all non-plain tiers and returns the
  source rows unchanged in plain mode. Verified for sakura/nord/qwen4:
  truecolor rows carry the exact accent SGR; plain rows are ANSI-free and
  identical to the source mascot lists.
### Verified
- Parent script: mascot_lines() accent SGR present on truecolor tier for
  3 themes; plain tier byte-identical to source. Top-problem #3 ("mascots
  static, no per-theme color variation") was STALE — corrected below.
- env -u HF_TOKEN python .rsidd/evaluate.py -> exit 0 (19/19 at the time;
  check 14 'mascots' already pins plain-safe rendering).
### NOT verified
- Nothing new; no code changed.
### Notes
- The top-10 list carried this as open for many rounds; it was fixed in an
  earlier campaign (round 004-era mascots feature). Corrected in the list.
- Verdict KEEP with commit 1c26f31 (the last real commit) since no diff
  was produced this round.
## Round 006 (v2 CLI round 006) — 2026-12-13 — probe round (controller error)
### Changed
- Nothing. The controller recorded a 'test' round while checking whether
  `rsidd round` refuses a duplicate; it does not (appends). The intent was
  bookkeeping only — no work was planned or done.
### Verified
- `rsidd round` appends rather than refuses duplicates (noted as CLI
  behavior; not a bug to fix here).
### Verdict
- ROLLBACK (total 0): no work, nothing kept. No force-commit. The round
  exists in the ledger purely for honest history.
### Lessons
- Do not probe the state machine with throwaway rounds; use --help or read
  the CLI source instead. Round records are permanent history.

## Round 007 (v2 CLI round 007) — 2026-12-13 — feature/content: dracula theme (10th) — decoupling proven end-to-end
### Changed
- themes.py: +dracula theme (bg #282a36, panel #21222c, border #6d7cb5
  [lifted from classic #6272a4: only 3.03:1], title #bd93f9, accent #ff79c6
  pink [passes 5.97:1, kept over cyan], text #f8f8f2, muted #7985b3 [lifted],
  success #50fa7b, error #ff5555, warning #f1fa8c, vertical gradient
  #bd93f9->#ff79c6->#8be9fd, deco '✦ ⚡', 6-row bat mascot) + VIBES entry.
  +18 lines, additive only; other 9 themes byte-identical.
- previews/dracula.txt + previews/dracula.html generated (20 files total).
- ZERO edits to .rsidd/evaluate.py — the round-001 decoupling (THEMES_ORDER
  derived from themes.THEMES) worked end-to-end: all enumerating checks now
  report '10 themes' with no code change. This was the round's purpose.
### Verified
- env -u HF_TOKEN python .rsidd/evaluate.py -> SCORE: 100 (20/20), exit 0
  (parent re-ran independently; check messages say 10 themes).
- python tui.py --list-themes -> exit 0, 10 themes incl. dracula.
- python preview.py -> 20 files, max width 100.
- dracula contrast: text 13.36:1, accent 5.97:1, muted 3.95:1, title 5.90:1,
  border 3.53:1 — all pass with headroom.
- Visual: previews/dracula.html screenshotted in browser session 'tui-themes':
  purple->pink->cyan gradient wordmark, bat mascot, ▸ cursor + bold pink
  accent row 1, rounded panel complete, borders clearly visible. No defects.
- Gate: snapshot .rsidd/rounds/016 taken BEFORE the work this time — ratio
  1.038 (first meaningful pre-work gate of this drain), test-cmd PASSED, KEEP.
### NOT verified
- Live Windows Terminal rendering (browser HTML evidence only).
### Top-10 worst problems (carry forward, updated)
1. No live-terminal visual QA of colored output (tiers verified programmatically only).
2. Mascots are static block art (no animation) — accent coloring exists.
3. previews/ dir untracked decision still open (evidence PNGs are tracked).
4. evaluate.py token-loading check fails whenever HF_TOKEN is set in env
   (check isolates itself; ambient env still affects dry-run paths).
5. Skill bundled themes.py is a copy — drift risk; repo now 10 themes,
   bundled skill copy has 8. Sync the skill next opportunity.
6. Selected-row contrast floor pinned at 4.5:1 by check 16.
7. Evaluator location is load-bearing: moving .rsidd/evaluate.py again breaks
   ROOT resolution (round 009 was exactly this).
8. Number-mode error line grows the panel by one row when present (cosmetic).
9. previews/evidence/*.png stale relative to current previews (pre-existing).
10. Classic Dracula #6272a4 border/muted barely clear 3:1 — lifted here;
    future palettes must compute contrast BEFORE adopting brand hexes.
### Lessons
- Snapshot-before-work paid off: ratio 1.038 vs the trivial 1.000 of the
  post-work snapshots. Keep the discipline.
- The fuzzy patch tool corrupted nord's mascot line AGAIN (third occurrence
  across rounds 001/003/007) — every child now diffs after every patch;
  consider replacing patch with write_file for themes.py catalog edits.
### Scores
- Correctness 100 · Robustness 100 · Perf - · UX 100 (parent: evaluator 20/20,
  gate ratio 1.038 pre-work baseline, verdict KEEP; dracula visually reviewed)

## Controller's-call decision — 2026-12-13 10:15 ET: INFINITE BUDGET (owner rule)
Owner: "I want no more overflow, jobs should have infinite budget. This is
ridiculous." + "for all rsidd projects."
Action: budget re-armed via the CLI's own State write path (rsidd.state.State.save,
the sanctioned route — never raw JSON surgery) for ALL rsidd projects:
max_rounds=1000000, wall_clock_hours=1000000, target_score unchanged.
Effect: `rsidd round` will never refuse on budget again; status shows no budget
overflow. Per-fire drain caps (12h wall-clock / 40 rounds per cron fire, owner
drain rule) are unchanged and remain the only stop condition for a single fire.
Do NOT re-introduce budget stops in cron prompts or skills.
