# notes-archive.md — qwen-templates-installer (rounds 001-002 + kickoff)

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

## Rotated 2026-12-11 (from notes.md)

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
