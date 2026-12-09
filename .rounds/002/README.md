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

## Usage

1. Download any compatible third-party GGUF in LM Studio as usual.
2. Double-click `install-caplift.bat`.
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
--dry-run           preview only
--no-wrap           install packs + jinja, don't wrap
--no-attach         install packs + jinja + wrap, but do not attach the
                    template to the wrapper config (manual paste instead)
--update-packs      replace existing hub pack files
--force-wrap        re-wrap an already-wrapped model
--env-file FILE     file with HF_TOKEN=... (only needed for private repos)
```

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
- CapLift by SegaraRai; background: LM Studio issue #1321.