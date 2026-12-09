# notes.md — qwen-templates-installer

Budget: max 6 rounds / single session; target score: 100; done = evaluator
green (all checks pass) AND the installer attaches the Jinja template
automatically so a user who follows the README gets working effort-selector
inference without any manual paste.
Leaderboard (appended per round by parent):

| Round | Job | Correctness | Robustness | Perf | UX | Verdict |
|-------|-----|------------|------------|------|----|---------|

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