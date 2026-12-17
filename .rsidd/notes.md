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
- R012 feature/content: incorporate TUI help-overla — KEEP, score 100
- R013 feature/content: themed deco divider under t — KEEP, score 100
- R014 harden/evaluator: theme schema check - valid — KEEP, score 100
- R015 feature/content: scrolling viewport pattern  — KEEP, score 100
- R016 polish/previews: preview freshness - add the — KEEP, score 100
- R017 Add 12th theme rose-pine (full schema + masc — KEEP, score 28
- R018 Deterministic evidence PNGs: evidence.py ren — KEEP, score 28

## Round 019 — Document the theme system in README.md (currently zero theme mentions: --theme/TUI_THEME/--list-themes/persistence/--no-color) + evaluator check readme-themes
- verdict: KEEP | score: 29
- scope: README.md, .rsidd/evaluate.py
- verified: evaluator 29/29 at gate; readme-themes negative probe: stripped --list-themes mention -> AssertionError naming the token, restored -> green; README hunk purely additive (section between Usage and Safety, no reflow); theme facts grounded in source (12 themes, DEFAULT_THEME sakura, persistence path per tui._config_path)
- NOT verified: live-TTY interactive theme switching (headless harness only)

## Round 020 — In-TUI theme picker: a themed screen (reusing the select/panel/help-overlay machinery) to browse and live-apply any of the 12 themes, persisting the choice; add an evaluator check for it
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py, .rsidd/eval.toml, README.md, preview.py, previews
- verified: eval 30/30 green incl. new theme-picker check: live-apply on arrow move, Enter/number apply+save_theme persistence, q/Esc revert w/o save, help overlay, select() 't' hook in BOTH arrow+number modes ('t' never invalid-choice), <=100 cols width cap
- NOT verified: live-terminal visual QA of the picker (headless harness + frame capture only; picker never seen in a real terminal)

## Round 021 — Search/filter for long lists: '/' (or a letter key) starts an inline filter on select() lists with >= 12 items - live-narrows the 10-row viewport to matching entries, Esc clears the filter, Enter selects the highlighted match; add an evaluator check
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py, .rsidd/eval.toml, README.md, preview.py, previews
- verified: python .rsidd/evaluate.py: 31/31 PASS, score 100 (new check list-filter: '/' filter narrows 30-item list live, Enter picks highlighted match, up/down within matches, Esc clears, q types not cancels, backspace deletes, short lists ignore '/', help documents '/'); python -m rsidd.cli eval .: SCORE 100.0/100 (theme_evaluator exit 0); All 30 pre-existing checks still pass - no regressions (scroll-viewport, help-overlay, theme-picker, previews-fresh, panel-height-stable); Real select() code path driven headless: captured frame shows '/ item-' prompt, narrowed viewport with indicators, 'filtering' status bar; <=100 cols
- NOT verified: No graphical terminal screenshot: background terminal has no stdin/pty on this backend, so interactive key-presses into a real console could not be driven; verification drove the real select() code path headless (evaluator list-filter harness) and inspected captured real frames; Filtering not exercised against a live caplift/LM Studio model list end-to-end (no real model input available here); the feature is list-agnostic and covered by the 30-item harness

## Round 022 — Post-install verification: after run_install, read the wrapper's LM Studio config back and confirm the llm.load.promptTemplate field is attached; print a clear summary (attached OK, or loud WARNING with the manual-paste fallback steps) - concept-check first
- verdict: KEEP | score: 100
- scope: caplift_setup.py, tui.py, .rsidd/evaluate.py, README.md
- verified: python .rsidd/evaluate.py: 32/32 PASS score 100 (new check attach-verify: verify_attachment positive/0-field/duplicate/tampered/corrupt-JSON all correct; do_attach prints '[attach] OK ... verified on disk' only on successful read-back; simulated LM Studio clobber -> loud WARNING + manual-paste fallback + jinja path, returns False); python -m rsidd.cli eval .: SCORE 100.0/100 (theme_evaluator exit 0); all 31 pre-existing checks still pass - no regressions (dry-run, attach-template, run-install, list-filter, theme-picker)
- NOT verified: real LM Studio end-to-end: the installer was never run against the live LM Studio install (evaluator contract: sandbox only); read-back verified against a sandboxed config written by the real attach_template code path

## Round 023 — Verify-only mode: --verify flag checks an existing wrapper's config read-back (llm.load.promptTemplate attached + matches a re-downloaded jinja) without installing/wrapping; prints OK or WARNING with manual-paste steps; add evaluator check - concept-check first
- verdict: pending | score: -
- scope: caplift_setup.py, .rsidd/evaluate.py, README.md

