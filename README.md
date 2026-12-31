# ponzles Qwen chat-template packs — CapLift installer

One-click installer that gives any third-party Qwen GGUF in LM Studio the
ponzles **6-level Reasoning Effort selector** (None → Extra High) + thinking
toggles, via [lmstudio-caplift](https://github.com/SegaraRai/lmstudio-caplift).

Families:

| # | Family | Hub pack | Template repo |
|---|--------|----------|---------------|
| 1 | Qwen 3.5 / 3.8 | `ponzles/qwen3.8-27b` | `ponzles/Qwen3.5-3.8-Advanced-Chat-Template` |
| 2 | Qwen 4 | `ponzles/qwen4-35b-a3b` | `ponzles/Qwen4-35B-A3B-Advanced-Chat-Template` |

## Requirements

- Windows, LM Studio installed (with its `lms` CLI)
- Python 3 on PATH (stdlib only — no pip installs)

## Quickstart

Steps from zero to a working selector on a fresh machine:

1. Install LM Studio from lmstudio.ai, and Python 3 (see Requirements above).
2. Download any Qwen GGUF in LM Studio. The installer wraps a GGUF you already downloaded.
3. Run the installer: `python caplift_setup.py`. It asks which family and which GGUF. Then it downloads the pack, wraps your GGUF, and attaches the template. On Windows, you can double-click `install-caplift.bat` instead — it opens the TUI, which runs the same install (`python tui.py` opens the TUI directly).
4. Proof: run `python caplift_setup.py --verify`. A passing run prints `[verify] OK` for each wrapper. It ends with a summary like `[verify] 62/62 wrapper(s) verified`.
5. Restart LM Studio and select the `local/…` wrapper. The Effort / Thinking / Preserve controls appear in the model's options panel.

## Usage

### TUI (recommended)

```
python tui.py
```

or double-click `install-caplift.bat` and add `--tui` (or just run the .bat —
it drops you into the same menus). The TUI walks you through:

0. **Action** — install, **verify** wrappers (read-only config read-back,
   same as `--verify`), or **verify + repair** (re-attaches the template to
   every wrapper that fails verification, then shows the fixed / still-broken
   summary in-frame — same as `--verify --fix`). The verify/repair entries
   show the tracked-wrapper count from the caplift registry at menu build
   (e.g. `Verify wrappers (read-only) - 62 tracked`), so you can see at a
   glance whether verify is worth running; with no registry the entries
   simply render without the count.
1. **Family** — Qwen 3.5/3.8 or Qwen 4 (arrow keys + Enter, or type the number)
2. **Model** — live list of your installed GGUFs for that family, including
   already-wrapped ones (marked `[wrapped]`; picking one re-attaches the
   template instead of re-wrapping)
3. **Options** — toggle dry-run / no-wrap / no-attach / force-wrap / update-packs
4. **Confirm** — shows exactly what will run, then executes

Arrow-key navigation (Windows `msvcrt`); `--no-arrows` forces number-input mode
(also automatic when stdin is not a TTY).

On model lists with 12+ items, press `/` (arrow mode) to start an inline
filter: every key types into the filter, the list live-narrows to matching
entries, `Esc` clears the filter, `Enter` selects the highlighted match.
Number mode is unaffected (typed numbers already reach any row directly).

### CLI

```
python caplift_setup.py --family 2 --model-key <key>
```

1. Download any compatible third-party GGUF in LM Studio as usual.
2. Double-click `install-caplift.bat` (or run `python caplift_setup.py`).
3. Pick the family, pick your GGUF. The script:
   - installs `lmstudio-caplift.exe` (if missing) to `%USERPROFILE%\.lmstudio-caplift\`
   - downloads the hub pack into `%USERPROFILE%\.lmstudio\hub\models\ponzles\…`
   - wraps your GGUF with the pack (`local/…` wrapper)
   - downloads the raw `chat_template.jinja` next to the exe
   - **attaches the template automatically** to the wrapper's LM Studio config
     (`.internal/user-concrete-model-default-config/local/….json`) — no manual
     paste needed
4. Restart LM Studio and select the `local/…` wrapper. The Effort / Thinking /
   Preserve controls appear in the model's options panel.

**Manual fallback (only if automatic attachment failed):** if the installer
printed an attach WARNING, open the wrapper's settings, set **Prompt Template →
Manual Jinja**, and paste the raw jinja file it downloaded (open it in a plain
editor and copy — do not copy from a web viewer, it HTML-escapes think tags).

## Uninstall / rollback

`--uninstall` removes what the installer added and leaves LM Studio's
original config in place:

```
python caplift_setup.py --uninstall                          # everything tracked
python caplift_setup.py --uninstall --model-key <key>        # one wrapper
```

- Detaches the `llm.load.promptTemplate` field from each wrapper's config
  (every other field is kept) and removes the uninstalled wrappers' entries
  from the caplift registry. It never deletes the GGUF, the hub pack, or the
  wrapper itself — for those, use LM Studio / caplift directly.
- With `--model-key`, only that wrapper is uninstalled. Without it, every
  wrapper tracked in the registry is uninstalled (you get a confirmation
  prompt on a TTY; `--yes` skips it for scripts).
- Safe to re-run: uninstalling an already-uninstalled wrapper is a no-op,
  and missing/corrupt configs or a missing registry are reported, never
  crash the run. Hub packs and the `lmstudio-caplift.exe` install are left
  in place (they are shared and harmless; remove them manually if you want
  a full cleanup).

## Themes

The TUI ships a themed catalog. Run `python tui.py --list-themes` for the
live list (names + one-line vibes) — that command is the source of truth,
so nothing here goes stale.

- **Choose:** `--theme NAME` flag or the `TUI_THEME` env var (default
  theme: `sakura`).
- **In-TUI picker:** press `t` on any select screen (or type `t` in
  number mode) to open a themed live-preview browser — arrow keys apply
  each theme as you move, Enter confirms and saves it (same persistence
  as `--theme`), `q`/Esc reverts. No restart needed.
- **It sticks:** the choice persists across runs — saved to
  `%LOCALAPPDATA%/qwen-templates-installer/theme.txt` on Windows
  (`~/.config/...` elsewhere) — and is restored on the next run unless
  `--theme`/`TUI_THEME` overrides it.
- **Plain mode:** `--no-color` forces no ANSI colors (layout kept).

## Safety

- **Never overwrites** existing hub packs or existing wrappers. Existing pack
  files are kept as-is; already-wrapped models are skipped.
- Template attachment only touches the wrapper's own per-model config file
  (`<LM Studio dir>/.internal/user-concrete-model-default-config/<owner>/<name>.json`):
  it replaces the `llm.load.promptTemplate` field and leaves every other
  setting untouched. It is idempotent — re-running the installer just refreshes
  the template.
- `--update-packs` replaces pack files deliberately; `--force-wrap` rebuilds a
  wrapper.
- `--dry-run` previews everything (including what would be attached) without
  writes.

## Flags

```
--family 1|2        skip the family menu
--model-key KEY     skip the model menu (caplift modelKey)
--tui               launch the interactive TUI (tui.py)
--dry-run           preview only
--no-wrap           install packs + jinja, don't wrap
--no-attach         install packs + jinja + wrap, but do not attach the
                    template to the wrapper config (manual paste instead)
--update-packs      replace existing hub pack files
--force-wrap        re-wrap an already-wrapped model
--env-file FILE     file with HF_TOKEN=... (only needed for private repos)
--verify            verify-only mode: read back every wrapped model's LM
                    Studio config and confirm the attached template matches
                    a freshly downloaded jinja; prints OK or a loud WARNING
                    with manual-paste steps; installs/wraps nothing
                    (combine with --model-key to check one wrapper)
--fix               with --verify: repair mode - re-attach the template to
                    every wrapper that failed verification (idempotent),
                    then re-verify; prints a fixed/still-broken summary
--uninstall         uninstall/rollback: remove the attached template from
                    wrapper configs and clean the caplift registry
                    (combine with --model-key to target one wrapper)
--yes               with --uninstall: skip the confirmation prompt (scripts)
```

`tui.py` also accepts `--no-arrows` (force number-input mode).

## Notes

- The template repos are **public**, so the script works anonymously. `--env-file`
  (or an `HF_TOKEN` env var) is only needed if you point it at a private repo.
- Wrapper gotchas (duplicate custom fields, HTML-escaped think tags) are
  checked/printed at the end, per the CapLift guide.
- Automatic attachment writes the template with LF newlines (how LM Studio
  stores it) even though the downloaded `.jinja` uses CRLF.
- If attachment fails for any reason the installer prints a loud WARNING and
  keeps going — use the manual-paste fallback above (the jinja file location is
  printed too).
- **Post-install verification:** after writing, the installer reads the
  wrapper's config back from disk and confirms the `llm.load.promptTemplate`
  field is really there (LM Studio owns that directory and can rewrite
  configs). You only see `[attach] OK: ... verified on disk` when the
  read-back passed; anything else prints a loud WARNING with the
  manual-paste steps.
- **Re-check anytime with `--verify`:** verify-only mode reads the existing
  wrappers' configs and compares the attached template against a freshly
  downloaded jinja — no packs, no wrapping, no config writes. Use it after a
  LM Studio update or when inference looks wrong.
- **Repair in one command with `--verify --fix`:** every wrapper that fails
  verification gets its template re-attached automatically (the same
  idempotent attach the installer uses — unrelated config fields are kept),
  then re-verified; the run ends with a `fixed / still broken` summary.
  `--fix` alone implies `--verify`.
- CapLift by SegaraRai; background: LM Studio issue #1321.

## Troubleshooting

Common failures, most common first. Every entry follows the same order:
**Symptom** (what you see) → **Cause** → **Fix** (exact command) →
**Verify** (read-only check that confirms it). When in doubt, start with
`python caplift_setup.py --doctor` — a read-only health checklist over the
registry, hub cache, wrapper attaches, config validity, pack revisions and
the installer version (exit 0 when nothing failed; `--json` for scripts).

### Offline install (no network / HF unreachable)

- **Symptom:** `ERROR downloading <file>: network unreachable - check your
  connectivity and re-run; downloads resume from cache (already-downloaded
  files are kept)`, or `ERROR: could not fetch caplift release info: ...`.
- **Cause:** HuggingFace (or GitHub, for the caplift release) is
  unreachable. Downloads retry on transient failures only, then stop with
  this guidance — never a raw traceback. Already-downloaded files are kept.
- **Fix:** restore connectivity, then re-run the installer:
  `python caplift_setup.py`. It resumes from cache and re-downloads only
  what is missing.
- **Verify:** `python caplift_setup.py --doctor`. Offline, the
  pack-revisions and installer-ver groups degrade to `[WARN]` ("re-run
  --doctor when the network is back") instead of failing; once online they
  should report pass.

### Corrupt config (wrapper config unreadable / template missing)

- **Symptom:** doctor prints `[FAIL] config-validity ... config
  unreadable/corrupt (...)` (or `config not found ... (never attached?)`),
  or `--verify` prints `[verify] WARNING: ... config unreadable/unparseable
  on read-back`.
- **Cause:** a wrapper's LM Studio config
  (`.internal/user-concrete-model-default-config/local/….json`) was
  truncated, hand-edited into invalid JSON, or the template field was
  removed. The installer's own writes are atomic (temp + fsync +
  `os.replace`, with a `.bak` snapshot), so this is almost always an
  external edit or a crash mid-write by something else.
- **Fix:** `python caplift_setup.py --verify --fix` — re-attaches the
  template to every wrapper that failed verification (idempotent; unrelated
  config fields are kept), then re-verifies and prints a fixed / still-broken
  summary.
- **Verify:** `python caplift_setup.py --verify` (read-only) ends with
  `[verify] OK` per wrapper, or `python caplift_setup.py --doctor` shows
  config-validity and wrapper-attach passing.

### Missing caplift (`lmstudio-caplift.exe` not found)

- **Symptom:** `[caplift] not found at ...\lmstudio-caplift\lmstudio-caplift.exe
  - downloading latest release...`, possibly followed by
  `ERROR: could not download caplift release: ...` (offline) or
  `ERROR: downloaded caplift zip is corrupt: ...`.
- **Cause:** the caplift CLI is not installed at
  `%USERPROFILE%\.lmstudio-caplift\`. The installer downloads the latest
  GitHub release automatically on first run; the errors above mean that
  download failed (usually offline).
- **Fix:** restore connectivity and re-run `python caplift_setup.py` — it
  installs `lmstudio-caplift.exe` itself. No manual download needed.
- **Verify:** the re-run prints `[caplift] installed <tag> -> ...` and
  continues; `python caplift_setup.py --doctor` then reports the registry
  group pass.

### Tampered pack (SHA256 mismatch)

- **Symptom:** `[pack] <file>: sha256 mismatch (expected <64-hex>, got
  <64-hex>) - re-downloading once from upstream`, then
  `ERROR: <file> failed SHA256 verification against the upstream manifest
  (expected <64-hex>, got <64-hex>) - the download is corrupt or tampered
  with; refusing to write unverified bytes (fail closed, re-run after
  checking upstream)`.
- **Cause:** downloaded pack bytes do not match the SHA256 the upstream
  manifest publishes. The installer re-downloads once automatically; a
  second mismatch means the bytes on disk (or upstream) are bad, so it
  refuses to write them (fail closed) and names both full digests.
- **Fix:** `python caplift_setup.py --update-packs` — replaces the hub pack
  files deliberately with freshly verified downloads. (For routine
  revisions, `python caplift_setup.py --check-updates` reports what changed
  and `python caplift_setup.py --update` applies it; `--update --dry-run`
  prints the exact plan first.)
- **Verify:** `python caplift_setup.py --doctor` — hub-cache and
  pack-revisions groups pass; `--check-updates` reports up-to-date.