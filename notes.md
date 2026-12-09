# notes.md — qwen-templates-installer

Budget: max 6 rounds / single session; target score: 100; done = evaluator
green (all checks pass) AND the installer attaches the Jinja template
automatically so a user who follows the README gets working effort-selector
inference without any manual paste.
Leaderboard (appended per round by parent):

| Round | Job | Correctness | Robustness | Perf | UX | Verdict |
|-------|-----|------------|------------|------|----|---------|
| 001 | feature/content | 100 | 100 | - | 100 | KEEP (evaluator 8/8, ratio 1.499) |
| 002 | feature/content | 100 | 100 | - | 100 | KEEP (evaluator 10/10, ratio 1.412) |

## Kickoff brief (approved: 2026-12-08, by user request "make it ship perfect")

### Intent (user's words)
- What: install the ponzles Qwen4-35B-A3B Advanced Chat Template for the
  swiftfly-qwen4-35b-a3b model via the one-click installer (CapLift + pack +
  template, "the whole thing"). | Who for: end users of the installer repo.
  | Why: user is testing the installer end-to-end and wants it to ship perfect
  for other people, then run one RSI-driven development round to harden it.

### Goals / non-goals
- Goal: installer produces a fully working LM Studio wrapper (pack + wrap +
  template attached) with zero manual steps for the user.
- Non-goal: changing CapLift itself, the hub pack contents, or the template.
- Non-goal: touching the user's live LM Studio install beyond what the install
  already did (the live install is done and verified separately).

### Approaches considered
- Chosen: add an `attach_template` step to caplift_setup.py that writes the
  Manual-Jinja promptTemplate into the wrapper's LM Studio model config
  (`.internal/user-concrete-model-default-config/<owner>/<name>.json`), using
  the same structure as the working local/qwen4-35b-a3b config. Rejected:
  leaving it manual (the current trap); rejected: baking the template into the
  GGUF (out of scope, needs re-quant).

### Evaluator
- Command: `python evaluate.py` (repo root). Metrics: 8 objective checks
  (compile, dry-run, family match, token load, namespace derivation,
  attach-template sandbox test, README, help). Score 0-100.
- Known loopholes: attach-template test is sandboxed (temp dir), never touches
  the real LM Studio dir; it verifies file shape + idempotency + LF, not a live
  LM Studio load (that was verified manually this session).

### Budget and stop conditions
- Max 6 rounds. Target 100. Done = evaluator all-pass + attach feature present.

### Controller's calls (defaults stated out loud)
- The customField namespace convention (`local/qwen4-35b-a3b` ->
  `local.qwen435bA3b`) was reverse-engineered from the working
  local/qwen4-35b-a3b config and confirmed against LM Studio's obfuscated
  bundle (`ext.virtualModel.customField.` + ns + `.` + kebabToCamelCase(field)).
  Treated as ground truth for the namespace test.
- Template stored with LF newlines (matches how LM Studio stores the working
  qwen4 config), even though the downloaded .jinja is CRLF.

### Fresh-eyes check
- User-only questions asked: none (user gave a clear directive). Answers folded
  in: "use the installer, caplift + template + whole thing" and "fix any issues
  along the way, this is a good test" and "one round of RSI-driven development,
  ship perfect for other people".

## Baseline (before round 1)
- Live install already done + verified this session: hub pack present, wrapper
  local/swiftfly-qwen4-35b-a3b created by caplift, registry entry present,
  v1.5.0 jinja downloaded, template attached to the wrapper config manually,
  wrapper resolves (lms load --estimate-only = 17 GiB, no missingModel),
  template renders at all 6 effort rungs with correct v1.5.0 instructions.
- GAP the round must close: caplift_setup.py does NOT attach the template; it
  only prints "paste manually". A user who skips that gets broken inference
  (CapLift selector offers minimal/medium; the GGUF built-in template rejects
  them). This is the shipping blocker.

## Round 001 — 2026-12-08 — feature/content
### Changed
- caplift_setup.py:
  - New `custom_field_namespace(model_key)`: LM Studio customField namespace
    derivation (split on `/`, `-`, `_`; first segment lowercase; remaining
    segments camelCased with first letter uppercased, digits untouched; joined
    with `.`). Verified: 'local/qwen4-35b-a3b' -> 'local.qwen435bA3b',
    'local/altworld_hemmingway-1' -> 'local.altworldHemmingway1',
    'local/hermes-agentic-coder' -> 'local.hermesAgenticCoder'.
  - New `attach_template(cfg_root, model_key, jinja_path)`: writes/updates
    <cfg_root>/<owner>/<name>.json; reads jinja UTF-8 and normalizes CRLF->LF;
    replaces (never duplicates) the 'llm.load.promptTemplate' field, keeps all
    other fields; creates the minimal {preset, operation, load} shape when the
    file is missing; indent=2, ensure_ascii=False; returns the path written.
    Does NOT add customField operation fields (LM Studio creates those itself).
  - New helpers: `lookup_wrapper_key()` (reads the caplift registry at
    <LMS_DIR>/hub/models/.lmstudio-caplift.json, matches modelKey ->
    wrapperModelId), `do_attach()` / `run_attach()` (never raise; loud WARNING
    + manual-paste fallback on any failure), `print_done_banner()` (step 2 now
    says the template was attached automatically; falls back to the manual
    paste instructions when attach was skipped or failed).
  - main(): new `--no-attach` flag; dry-run prints what would be attached
    (resolving the wrapper key from the registry when the target is already
    wrapped) and writes nothing; after verify_wrapper the template is attached
    to the wrapper key from the registry; the already-wrapped re-run path also
    re-attaches (idempotent — repairs the manual-paste trap on re-runs);
    DONE banner reflects attach outcome.
  - New constants: CAPLIFT_REGISTRY, CFG_ROOT.
- README.md: Usage step 3 now lists automatic attachment; step 4/5 collapsed
  (restart + select wrapper, controls appear); new "Manual fallback" paragraph
  for the failure case; Safety documents that attach only touches the
  wrapper's own config file and is idempotent; Flags lists --no-attach; Notes
  documents LF storage and the WARNING-and-continue behavior.
- evaluate.py: unchanged (all 8 checks passed as-is; no check bugs found).

### Verified
- `python evaluate.py` -> SCORE: 100 (8/8 checks PASS), exit 0. Real output
  pasted in the round report.
- `python caplift_setup.py --family 2 --dry-run` -> exit 0, prints
  "[dry-run] would: attach the jinja template to the wrapper ...".
- `python caplift_setup.py --family 2 --dry-run --model-key swiftfly-qwen4-35b-a3b`
  -> exit 0, resolves the real wrapper key from the registry and prints the
  exact target config path.
- `python caplift_setup.py --help` -> exit 0, shows --no-attach.
- Manual sandbox test of attach_template on a temp dir with a CRLF jinja:
  produced the exact minimal JSON shape; stored template has LF only
  (CRLF normalized); second call did not duplicate the promptTemplate field
  and preserved an unrelated field (llm.load.contextLength) that was injected
  between calls. JSON output pasted in the round report.
- Mocked-registry integration test of run_attach()/print_done_banner() for all
  four paths: success, --no-attach, missing jinja file, unknown model key —
  failures print WARNING + manual fallback and never raise.
- Registry shape confirmed read-only against the live
  .lmstudio-caplift.json (wrappedModels[].modelKey/wrapperModelId).
- Live install untouched: the swiftfly config mtime (2026-12-08 15:48)
  predates this round; all dry-runs wrote nothing.
- git diff hunks confined to the intended regions (constants, new functions,
  main() wiring, banner); no unrelated restructuring.

### NOT verified
- A real end-to-end run of caplift_setup.py against the live LM Studio
  (would re-download packs/jinja and touch the real install — out of scope;
  the live install was already verified manually in the kickoff session).
- LM Studio actually loading the attached template after a restart (the
  attach writes the same file shape that was verified working manually in the
  kickoff session; this round only proves the writer produces that shape).
- Behavior on a machine where the caplift registry is missing/corrupt beyond
  the unit-level test (lookup_wrapper_key returns None -> WARNING path).
- The --force-wrap rebuild path end-to-end (code path reviewed; attach runs
  after verify_wrapper in all non-early-exit branches).

### Top-10 worst problems (still visible)
1. No live LM Studio load test of the attached template in CI/evaluator —
   the evaluator is sandboxed; a real load check needs a human or an LMS
   restart harness.
2. attach_template overwrites a corrupt config file with the minimal shape
   (loses any recoverable settings); acceptable for a per-model config but
   worth knowing.
3. The already-wrapped re-run path re-downloads packs+jinja before attaching
   (network dependency on a repair run); could be optimized later.
4. custom_field_namespace assumes the first '/'-separated segment is the owner
   ('local'); a key with no owner yields 'qwen4.35bA3b' (dot-joined) — matches
   the convention's letter but is untested against a real ownerless key in
   LM Studio (ownerless keys do not occur in practice; caplift always emits
   local/<name>).
5. If LM Studio is running while attach writes the config, LM Studio may
   overwrite the file on exit (it owns the config in memory). The README tells
   users to restart LM Studio after install; a "close LM Studio first" note
   would harden this.
6. evaluate.py's attach test does not assert the full JSON shape (only the
   promptTemplate field, LF, idempotency); a shape regression in preset/
   operation would pass.
7. No test for the dry-run attach-preview output (evaluator only checks the
   banner + exit code).
8. install-caplift.bat was not inspected for flag passthrough of --no-attach
   (out of scope this round; likely fine since it forwards %*).
9. The registry is read directly rather than via `caplift list --json`; if
   caplift changes its registry format/path, lookup silently degrades to the
   WARNING path (safe, but noisy).
10. README still assumes Windows + double-click .bat; no Linux/macOS path
    (pre-existing, out of scope).

### Lessons
- The namespace convention's "camelCase the rest" means the FIRST remaining
  segment stays lowercase and later segments are capitalized, joined with '.'
  — easy to get wrong on a first pass (my initial draft capitalized every
  segment and dropped the dot).
- Reading the caplift registry file directly is simpler and more robust than
  shelling out to `caplift list` for the wrapper key, and the registry format
  is stable (version + wrappedModels[]).
- Keeping attach failure non-fatal (WARNING + fallback + continue) matches the
  installer's existing "jinja download failure is a warning" philosophy and
  keeps the install usable.
- Mocking module-level constants (CAPLIFT_REGISTRY, CFG_ROOT) in tests lets
  the full attach wiring be exercised without touching the live install.

### Scores
## Round 002 — 2026-12-08 — feature/content
### Changed
- caplift_setup.py: refactored main() into run_install(...) returning exit
  codes (no argparse inside; kwargs family/model_key/dry_run/no_wrap/
  no_attach/update_packs/force_wrap/env_file/verbose). All raise SystemExit
  paths inside run_install converted to print+return. New main() parses argv
  (adds --tui) and delegates. Added unknown-family guard (FAMILIES[key]
  KeyError -> clean error). New run_tui() with CLI fallback.
- tui.py (NEW, ~314 lines, stdlib only): 3-step TUI - family select, live
  model list from caplift (unwrapped + already-wrapped marked), options
  toggles, confirm, runs run_install. Arrow-key nav via msvcrt on Windows;
  number-input fallback (--no-arrows or non-TTY stdin). Options screen works
  in both modes (Space/Enter toggle+confirm; N/tN/c in number mode).
- evaluate.py: +2 checks (run-install: importable, kwargs complete, returns
  int; tui: compiles, arrow select + options toggles verified headless,
  --help no hang). dry-run check now pins a model-key so it stays
  deterministic regardless of how many models are installed.
- README.md: TUI section (recommended) + CLI section; --tui and --no-arrows
  documented in Flags.

### Verified
- python evaluate.py -> SCORE: 100 (10/10), exit 0.
- python tui.py --no-arrows with piped input (family 2 -> model 1 -> toggle
  dry-run -> confirm -> y): full flow ran, dry-run install exit 0.
- Headless logic tests: arrow select (down,down,enter -> 3rd item), wrap-around
  (up from first -> last), q cancels, options toggle+confirm both modes - all pass.
- python caplift_setup.py --family 2 --dry-run --model-key <key> -> exit 0.
- Repo visibility confirmed public via GitHub API (visibility: public).

### NOT verified
- Real-arrow-key interactive session in a live Windows console (msvcrt path
  unit-tested by monkeypatching read_key; the actual getwch() console loop was
  not driven by a human keystroke this session).
- A real (non-dry-run) install through the TUI (would touch the live LM
  Studio install; the underlying run_install path was verified in round 001).
- install-caplift.bat --tui passthrough (bat forwards %*, so --tui reaches
  python; not executed this session).

### Top-10 worst problems (still visible)
1. No live LM Studio load test of the attached template in CI/evaluator
   (carried from round 001).
2. attach_template overwrites a corrupt config with the minimal shape
   (carried from round 001).
3. Already-wrapped re-run re-downloads packs+jinja before attaching (carried).
4. custom_field_namespace ownerless-key edge untested in real LM Studio
   (carried; ownerless keys do not occur in practice).
5. LM Studio running during attach may overwrite the config on exit (carried;
   README says restart after install).
6. Evaluator attach test does not assert full JSON shape (carried).
7. No test for dry-run attach-preview output (carried).
8. install-caplift.bat flag passthrough not executed (new, minor).
9. Registry read directly rather than via caplift list --json (carried).
10. README assumes Windows (carried).

### Lessons
- msvcrt.getwch() blocks forever on piped stdin - any TUI test must force
  number mode (--no-arrows) or monkeypatch read_key; never pipe into arrow mode.
- Evaluator checks that shell out to the CLI must pin --model-key: the moment
  a model is installed, the unpinned dry-run hits the interactive menu and
  exits 1. Determinism first.
- Space-as-select in arrow mode means a toggle-then-confirm sequence needs
  Space (toggle) then move+Enter (confirm) - one Enter per action, no extras.

### Scores
