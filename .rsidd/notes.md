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
- R019 Document the theme system in README.md (curr — KEEP, score 29
- R020 In-TUI theme picker: a themed screen (reusin — KEEP, score 100
- R021 Search/filter for long lists: '/' (or a lett — KEEP, score 100
- R022 Post-install verification: after run_install — KEEP, score 100

## Round 023 — Verify-only mode: --verify flag checks an existing wrapper's config read-back (llm.load.promptTemplate attached + matches a re-downloaded jinja) without installing/wrapping; prints OK or WARNING with manual-paste steps; add evaluator check - concept-check first
- verdict: KEEP | score: 100
- scope: caplift_setup.py, .rsidd/evaluate.py, README.md
- verified: python .rsidd/evaluate.py: 33/33 PASS score 100 (new check verify-only: run_verify OK/tampered/missing/offline/corrupt-registry all correct; config byte-identical after every run = read-only guarantee; --verify in --help); python -m rsidd.cli eval .: SCORE 100.0/100 (theme_evaluator exit 0); all 32 pre-existing checks still pass; real-env smoke: python caplift_setup.py --verify checked 62 real wrappers (5 OK incl. qwen4-35b-a3b, 57 WARNING w/ manual-paste steps + cached jinja path), exit 1, zero config writes; diff purely additive +282 lines across the 3 in-scope files
- NOT verified: no TUI entry point for --verify (CLI only this round); offline-degrade path exercised only via sandboxed evaluator (no real network outage simulated)

## Round 024 — Verify repair mode: --verify --fix re-attaches the template (idempotent attach_template) to every wrapper that failed verification, then re-verifies; prints a fixed/still-broken summary - concept-check first (evidence: round-023 real run found 57/62 wrappers unattached or stale)
- verdict: KEEP | score: 100
- scope: caplift_setup.py, .rsidd/evaluate.py, README.md
- verified: python .rsidd/evaluate.py: 34/34 PASS score 100 (new check verify-fix: run_verify(fix) 2 fixed/0 still broken exit 0, all configs verify on disk, per-run download cache 1 dl/family, unrelated fields preserved, offline -> 0 fixed/1 still broken exit 1, --fix in --help and implies --verify); python -m rsidd.cli eval .: SCORE 100.0/100 (theme_evaluator exit 0); all 33 pre-existing checks still pass; real-env smoke: python caplift_setup.py --verify --fix on 62 real wrappers -> 57 broken, 57 fixed, 0 still broken, 62/62 verified after repair, exit 0
- NOT verified: no TUI entry point for --fix (CLI only this round); repair verified at write-time read-back only - LM Studio can still clobber configs later (inherent, re-run --verify --fix anytime); real LM Studio restart cycle not driven end-to-end (sandbox contract)

## Round 025 — TUI entry point for verify/repair: expose --verify and --verify --fix from the TUI (menu action that runs the verify pass and, with repair, shows the fixed/still-broken summary in-frame); add an evaluator check - concept-check first
- verdict: KEEP | score: 100
- scope: tui.py, caplift_setup.py, .rsidd/evaluate.py, README.md
- verified: evaluator 35/35 score 100 (new check tui-verify-entry: menu mapping both modes, stdout captured no leaks, fixed/still-broken summary in-frame, rc propagated, scroll+indicators, stable height); visual: real TUI frames rendered to PNG and inspected - action menu (install/verify/repair) and in-frame verify+repair results panel both correct
- NOT verified: no live end-to-end run against the real caplift registry from inside the TUI (registry has real wrappers; a repair run would write real configs - evaluator sandbox + fake-run_verify covers the path instead)

## Round 026 — TUI action menu shows the tracked-wrapper count on the verify/repair entries (e.g. 'Verify wrappers (read-only) - 62 tracked'), read from the caplift registry at menu build; concept-check first
- verdict: KEEP | score: 100
- scope: tui.py, .rsidd/evaluate.py, README.md
- verified: python .rsidd/evaluate.py: 36/36 PASS score 100 (new check tui-tracked-count: tracked_count 62/None/0/None for populated/missing/empty/corrupt registry; menu shows ' - 62 tracked' on verify+repair only, ' - no wrappers tracked' at zero, no suffix on missing/corrupt; install entry untouched; <=100 cols); negative probe proven: stashing the tui.py change makes the check FAIL (35/36, SCORE 97); python -m rsidd.cli eval .: SCORE 100.0/100 exit 0; all 35 pre-existing checks still pass (no regressions); round_guard check vs rounds/030 snapshot: ratio 1.020 KEEP, test-cmd PASSED; visual QA: real action_menu frames rendered to PNG headlessly (evaluator harness style, truecolor tier) and inspected - 62-tracked shows ' - 62 tracked' on both verify/repair entries (install untouched), zero-tracked shows ' - no wrappers tracked', missing-registry shows no suffix; all frames 100x22 cells, no artifacts/tofu
- NOT verified: no live end-to-end run of the menu against the real LM Studio caplift registry from a real TTY (registry read verified against a temp sandbox file in the evaluator; the real registry was read read-only for the concept check: 62 wrappers); interactive arrow-key rendering on a real terminal (headless fake-key harness only)

## Round 027 — install progress indicator in the TUI: run_install currently streams raw caplift output mid-frame; show step-by-step progress (pack download / wrap / attach / verify) in-frame instead, concept-check first
- verdict: pending | score: -
- scope: tui.py,  .rsidd/evaluate.py,  README.md

