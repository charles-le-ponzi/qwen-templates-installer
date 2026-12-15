# notes — qwen-templates-installer (derived view; source of truth is .rsidd/state.json)

Budget: 1000000 rounds / 1000000h | target score 100
- R001 feature/content: add 9th theme (nord) + deco — KEEP, score 100
- R002 polish/UX: number-mode invalid choice redraw — KEEP, score 100
- R003 feature: alternate-screen-buffer pattern (10 — KEEP, score 100
- R004 harden: wordmark() width-safe fallback for a — KEEP, score 100
- R005 polish: mascots rendered in theme accent col — KEEP, score 100
- R006 test — ROLLBACK, score 0
- R007 feature/content: add 10th theme (dracula) +  — KEEP, score 100
- R008 feature/content: add 11th theme (monokai) -  — KEEP, score 100
- R009 polish/UX: constant panel height when inline — KEEP, score 100
- R010 harden/evaluator: silence TUI frame leaks fr — KEEP, score 100
- R011 polish/docs: sync hardcoded theme lists in t — KEEP, score 100

## Round 012 — feature/content: incorporate TUI help-overlay pattern - ? or h toggles a themed keybindings panel over the current screen (arrow + number modes), Esc/?/h closes; evaluator check help-overlay
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py
- verified: evaluator 22/22 SCORE 100 incl. new help-overlay check; deterministic across 3 runs; ?/h toggle in-frame in arrow+number modes; number-mode ? never sets LAST_ERROR; q/Esc/Enter close; status bars show '? help' hint; all lines <=100 cols; existing invalid-choice-redraw + panel-height-stable checks pass unchanged (byte-compatible select/cancel)
- NOT verified: live interactive TTY keystrokes (headless faked read_key/input harness only); live-terminal visual QA of the help panel

## Round 013 — feature/content: themed deco divider under the header mascot - themes.py helper renders theme deco glyphs as a centered decorative separator on every screen; evaluator check deco-divider
- verdict: KEEP | score: 100
- scope: themes.py, tui.py, .rsidd/evaluate.py
- verified: evaluator 23/23 SCORE 100 incl. new deco-divider check (11 themes: plain ANSI-free, glyphs present, <=100 cols, header ends with divider, select() frame carries it); guard ratio 1.011 KEEP; diff insertions-only 123 lines; tui.py --list-themes/--help exit 0; piped --no-arrows smoke frame shows divider
- NOT verified: live interactive TTY rendering of truecolor/256/16 tiers (headless evaluator only); actual install run against LM Studio (no models in env)

## Round 014 — harden/evaluator: theme schema check - validate all 12 color roles are #rrggbb hex for every theme + selected_fg/selected_bg contrast floor 3:1 (WCAG large-text equivalent)
- verdict: KEEP | score: 100
- scope: .rsidd/evaluate.py
- verified: evaluator 24/24 SCORE 100 incl. new theme-schema check; deterministic (byte-identical double run); additive-only diff +38 lines, 23 existing checks untouched; guard ratio 1.006 KEEP; parent negative-path probe: bad hex '#xyz' caught, 1.15:1 selected pair caught
- NOT verified: child did not run negative-path probe itself (parent did, in-memory, no disk mutation); live-terminal rendering

## Round 015 — feature/content: scrolling viewport pattern for long lists - select() windows the item list around the cursor with up/down overflow indicators when items exceed the panel body cap; short lists render byte-identical; evaluator check scroll-viewport
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py
- verified: evaluator 25/25 SCORE 100 incl. new scroll-viewport check; deterministic (byte-identical double run); guard ratio 1.035 KEEP; short-list rendering byte-identical to T.render_list (asserted in-check, both modes); 10-row window follows cursor across 14 downs; out-of-window number pick 25 -> items[24]; both indicators always present while overflowing (constant body height); <=100 cols every line; plain tier ANSI-free; tui.py --list-themes/--help exit 0
- NOT verified: real interactive TTY arrow-key behavior (headless fake-key harness only); truecolor-tier rendering of indicators (plain-only smoke; role() tier-safe by construction)

## Round 016 — polish/previews: preview freshness - add the deco divider to preview.py render_frame (mirrors tui.py header), regenerate all theme previews, evaluator check previews-fresh (on-disk .txt byte-identical to a fresh plain-tier render_frame per theme)
- verdict: KEEP | score: 100
- scope: preview.py, .rsidd/evaluate.py, previews
- verified: evaluator 26/26 SCORE 100 incl. new previews-fresh check; deterministic (byte-identical double run); guard ratio 1.021 KEEP; negative probe: stale previews/nord.txt -> FAIL naming nord (SCORE 96), restored; nord.txt diff = exactly the divider line added; 22 preview files +1 line each; preview.py +3 mirrors tui.py header
- NOT verified: HTML byte-level freshness not covered by check (only .txt per spec; HTML regen verified via +1-line diff); previews/evidence/*.png still stale (out of scope)

