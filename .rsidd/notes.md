# notes — qwen-templates-installer (derived view; source of truth is .rsidd/state.json)

Budget: 1000000 rounds / 1000000h | target score 100
- R001 feature/content: add 9th theme (nord) + deco — KEEP, score 100
- R002 polish/UX: number-mode invalid choice redraw — KEEP, score 100
- R003 feature: alternate-screen-buffer pattern (10 — KEEP, score 100
- R004 harden: wordmark() width-safe fallback for a — KEEP, score 100
- R005 polish: mascots rendered in theme accent col — KEEP, score 100
- R006 test — ROLLBACK, score 0
- R007 feature/content: add 10th theme (dracula) +  — KEEP, score 100

## Round 008 — feature/content: add 11th theme (monokai) - classic Monokai palette, zero evaluator edits
- verdict: KEEP | score: 100
- scope: themes.py, previews/monokai.txt, previews/monokai.html
- verified: evaluator 20/20 SCORE 100, 11 themes checked (dynamic count, zero evaluator edits); contrast: text 13.94:1, accent 9.58:1, title 10.44:1, border/muted 3.03:1 on bg #272822; preview.py regen: only monokai files new, other 10 previews byte-identical; tui.py --list-themes includes monokai; git diff clean after every patch
- NOT verified: HTML preview viewed in a real browser (only .txt frame inspected); 256/16-color tier appearance (evaluator does not test these); live-terminal visual QA

## Round 009 — polish/UX: constant panel height when inline error shows - reserve error slot in select/options panels + lock with new evaluator check panel-height-stable
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py
- verified: evaluator 21/21 SCORE 100 incl. new panel-height-stable check (clean vs error frames same line count, error inside panel borders); error_lines() returns exactly 1 line in both states (probe: plain + truecolor tiers); panel height 5==5; invalid-choice-redraw still passes; tui.py --help exit 0; minimal diff (error slot reserved, blank when clean)
- NOT verified: interactive arrow-mode rendering on a real TTY (headless harness only); live-terminal visual QA

## Round 010 — harden/evaluator: silence TUI frame leaks from check harnesses during scoring - stdout stays clean, no check behavior change
- verdict: KEEP | score: 100
- scope: .rsidd/evaluate.py
- verified: evaluator output now exactly 24 lines (2 separators + 21 results + SCORE), zero stray TUI frame lines; was 149 lines/126 stray; all 21 check names + result details byte-identical pre/post; SCORE 100 (21/21) both runs; eval runtime 5.5s; failure path keeps captured stdout tail (last 300 chars) in detail for diagnostics
- NOT verified: captured-stdout-tail diagnostic path unexercised (no check currently fails)

## Round 011 — polish/docs: sync hardcoded theme lists in tui.py user-facing text (module docstring, help epilog) with the real catalog - derive from THEMES where possible
- verdict: KEEP | score: 100
- scope: tui.py
- verified: evaluator 21/21 SCORE 100 after change; tui.py --help epilog now derives all 11 themes dynamically from themes.THEMES, default marked via DEFAULT_THEME; --theme help no longer hardcodes 'sakura'; grep: zero hardcoded theme names remain in tui.py
- NOT verified: interactive TUI behavior beyond evaluator coverage

## Round 012 — feature/content: incorporate TUI help-overlay pattern - ? or h toggles a themed keybindings panel over the current screen (arrow + number modes), Esc/?/h closes; evaluator check help-overlay
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py
- verified: evaluator 22/22 SCORE 100 incl. new help-overlay check; deterministic across 3 runs; ?/h toggle in-frame in arrow+number modes; number-mode ? never sets LAST_ERROR; q/Esc/Enter close; status bars show '? help' hint; all lines <=100 cols; existing invalid-choice-redraw + panel-height-stable checks pass unchanged (byte-compatible select/cancel)
- NOT verified: live interactive TTY keystrokes (headless faked read_key/input harness only); live-terminal visual QA of the help panel


## Controller notes — 2026-12-14 drain (rounds 008-012)
- Self-check: cron prompt was stale on one point — rsidd CLI needs PYTHONPATH=H:/HermesWorkspace/rsidd-v2 (default python lacks the module). Prompt updated twice (PYTHONPATH + counts 11 themes / 22-22 checks + verdict-amend pattern).
- Verdict amend: rounds 008-012 were gated before their commit hashes existed; re-ran `verdict --round N --verdict KEEP --commit <hash>` (idempotent by design) instead of a hand-edit or a separate chore commit.
- Problem resolved: stale docstring theme list (round 011). Remaining carry-forward: skill-bundled themes.py stale copy (out of scope), evidence PNGs stale, no live-terminal visual QA.
