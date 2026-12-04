#!/usr/bin/env python3
"""One-click CapLift installer for the ponzles Qwen chat-template packs.

Wraps an installed third-party GGUF with the ponzles LM Studio hub pack
(8-level Reasoning Effort selector + thinking toggles) using lmstudio-caplift,
and downloads the pack + raw jinja template if missing.

NEVER overwrites existing models, wrappers, or hub pack files by default:
existing packs are kept (use --update-packs to replace them deliberately) and
already-wrapped models are skipped (use --force-wrap to redo one).

Stdlib only. See README.md. Use --dry-run to preview.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))
LMS_DIR = USERPROFILE / ".lmstudio"
HUB_MODELS = LMS_DIR / "hub" / "models"
CAPLIFT_DIR = USERPROFILE / ".lmstudio-caplift"
CAPLIFT_EXE = CAPLIFT_DIR / "lmstudio-caplift.exe"
RELEASE_API = "https://api.github.com/repos/SegaraRai/lmstudio-caplift/releases/latest"
PACK_FILES = ["model.yaml", "manifest.json", "README.md", "thumbnail.png"]

FAMILIES = {
    "1": {
        "label": "Qwen 3.5 / 3.8 family",
        "hub": "ponzles/qwen3.8-27b",
        "pack_subdir": "qwen3.8-27b",
        "hf_repo": "ponzles/Qwen3.5-3.8-Advanced-Chat-Template",
        "arch_re": re.compile(r"qwen3[._\-]?[358]|qwen35", re.I),
    },
    "2": {
        "label": "Qwen 4 family",
        "hub": "ponzles/qwen4-35b-a3b",
        "pack_subdir": "qwen4-35b-a3b",
        "hf_repo": "ponzles/Qwen4-35B-A3B-Advanced-Chat-Template",
        "arch_re": re.compile(r"qwen4", re.I),
    },
}


def http_get(url, token=None, as_bytes=True):
    req = urllib.request.Request(url, headers={"User-Agent": "qwen-templates-installer"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    return data if as_bytes else data.decode("utf-8")


def load_token(args):
    if os.environ.get("HF_TOKEN"):
        return os.environ["HF_TOKEN"]
    if args.env_file:
        try:
            with open(args.env_file, encoding="utf-8-sig") as fh:
                for line in fh:
                    m = re.match(r"\s*HF_TOKEN\s*=\s*(.+?)\s*$", line)
                    if m:
                        return m.group(1).strip().strip('"').strip("'")
        except FileNotFoundError:
            raise SystemExit(f"ERROR: --env-file not found: {args.env_file}")
    return None


def find_lms():
    cand = LMS_DIR / "bin" / "lms.exe"
    if cand.exists():
        return str(cand)
    return shutil.which("lms")


def ensure_caplift():
    """Return path to caplift exe, downloading the release if missing."""
    if CAPLIFT_EXE.exists():
        return str(CAPLIFT_EXE)
    print(f"[caplift] not found at {CAPLIFT_EXE} - downloading latest release...")
    try:
        rel = json.loads(http_get(RELEASE_API, as_bytes=False))
    except (urllib.error.URLError, json.JSONDecodeError, OSError) as e:
        raise SystemExit(f"ERROR: could not fetch caplift release info: {e}")
    tag = rel.get("tag_name", "?")
    asset = None
    for a in rel.get("assets", []):
        n = a.get("name", "")
        if n.lower().endswith(".zip") and any(w in n.lower() for w in ("windows", "win64", "win32")):
            asset = a
            break
    if not asset:
        raise SystemExit("ERROR: no Windows zip asset in latest caplift release")
    tmp = Path(tempfile.mkdtemp(prefix="caplift-dl-"))
    try:
        zpath = tmp / asset["name"]
        try:
            zpath.write_bytes(http_get(asset["browser_download_url"]))
        except (urllib.error.URLError, OSError) as e:
            raise SystemExit(f"ERROR: could not download caplift release: {e}")
        try:
            zf = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            raise SystemExit(f"ERROR: downloaded caplift zip is corrupt: {asset['name']}")
        with zf:
            inner = [n for n in zf.namelist() if n.lower().endswith("lmstudio-caplift.exe")]
            if not inner:
                raise SystemExit("ERROR: caplift zip has no lmstudio-caplift.exe")
            zf.extract(inner[0], tmp)
            CAPLIFT_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy(tmp / inner[0], CAPLIFT_EXE)
        print(f"[caplift] installed {tag} -> {CAPLIFT_EXE}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return str(CAPLIFT_EXE)


def ensure_packs(fam, token, update):
    """Download pack files into the hub dir. Existing files are KEPT unless update."""
    dst = HUB_MODELS / "ponzles" / fam["pack_subdir"]
    for f in PACK_FILES:
        target = dst / f
        if target.exists() and not update:
            print(f"[pack] {f}: already present, keeping (use --update-packs to replace)")
            continue
        url = f"https://huggingface.co/{fam['hf_repo']}/resolve/main/lm-studio/{fam['pack_subdir']}/{f}"
        try:
            data = http_get(url, token=token)
            dst.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            print(f"[pack] {f} -> {dst}")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SystemExit(
                    f"ERROR: {fam['hf_repo']} is private (HTTP {e.code}). "
                    "Set HF_TOKEN (or --env-file) with your HF account, or run after the repo is public."
                )
            raise
        except Exception as e:
            raise SystemExit(f"ERROR downloading {f}: {e}")
    return dst


def caplift_json(caplift, lms, *extra):
    cmd = [caplift, "list", "--json", *extra]
    if lms:
        cmd += ["--lms", lms]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                             encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise SystemExit("ERROR: caplift list timed out")
    if out.returncode != 0:
        raise SystemExit(f"ERROR: caplift list failed:\n{out.stderr or out.stdout}")
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError as e:
        raise SystemExit(f"ERROR: caplift returned unparseable JSON: {e}\n{out.stdout[:300]}")


def family_candidates(models, fam):
    out = []
    for m in models:
        blob = " ".join(str(m.get(k, "")) for k in ("architecture", "displayName", "path", "publisher"))
        if fam["arch_re"].search(blob):
            out.append(m)
    return out


def verify_wrapper(model_key):
    """Check the generated wrapper model.yaml per the CapLift guide gotchas."""
    for w in caplift_json(CAPLIFT_EXE, None).get("wrappedModels", []):
        if w.get("modelKey") != model_key:
            continue
        myaml = Path(w.get("targetDir", "")) / "model.yaml"
        if not myaml.exists():
            print(f"[verify] WARNING: {myaml} missing")
            return
        text = myaml.read_text(encoding="utf-8-sig", errors="replace")
        n_cf = len(re.findall(r"^customFields:", text, re.M))
        wrapped_base = [b for b in re.findall(r"^\s*key:\s*(\S+)", text, re.M) if b.startswith("ponzles/")]
        print(f"[verify] wrapper: {w.get('wrapperModelId', '?')} | customFields blocks: {n_cf}")
        if n_cf == 0:
            print(f"[verify] WARNING: no customFields in {myaml} - effort/thinking controls will not appear")
        if n_cf > 1:
            print(f"[verify] WARNING: duplicate customFields in {myaml} - keep only the first block")
            print("[verify]        (LM Studio merges customFields from base + wrapper)")
        if wrapped_base:
            print(f"[verify] WARNING: base points at hub wrapper {wrapped_base} - repoint to the raw GGUF key")
        if n_cf == 1 and not wrapped_base:
            print("[verify] OK")
        return
    print("[verify] wrapper not found in tracked list; skipping")


def main():
    ap = argparse.ArgumentParser(description="Install ponzles CapLift packs + wrap a GGUF")
    ap.add_argument("--family", choices=list(FAMILIES), help="skip the family menu")
    ap.add_argument("--model-key", help="skip the model menu (caplift modelKey)")
    ap.add_argument("--dry-run", action="store_true", help="preview only; no writes")
    ap.add_argument("--no-wrap", action="store_true", help="install packs + jinja, do not wrap")
    ap.add_argument("--update-packs", action="store_true", help="replace existing hub pack files")
    ap.add_argument("--force-wrap", action="store_true", help="re-wrap even if already wrapped")
    ap.add_argument("--env-file", default=None, help="file with HF_TOKEN=... for private repo downloads")
    args = ap.parse_args()

    print("=" * 60)
    print(" ponzles chat-template packs - CapLift installer")
    print("=" * 60)

    if not LMS_DIR.exists():
        raise SystemExit(f"ERROR: LM Studio directory not found: {LMS_DIR}")
    lms = find_lms()
    if not lms:
        raise SystemExit("ERROR: lms.exe not found (LM Studio CLI). Install LM Studio first.")
    print(f"[lms] {lms}")
    token = load_token(args)

    if args.family:
        fam = FAMILIES[args.family]
        print(f"[family] {fam['label']}")
    else:
        print("\nWhich template family?")
        for k, f in FAMILIES.items():
            print(f"  {k}) {f['label']}")
        while True:
            try:
                c = input("choice [1/2, q to quit]: ").strip()
            except (EOFError, OSError):
                raise SystemExit("ERROR: no input for family menu; use --family 1 or --family 2")
            if c.lower() == "q":
                print("nothing done.")
                return
            if c in FAMILIES:
                fam = FAMILIES[c]
                break
        print(f"[family] {fam['label']}")

    if args.dry_run and not CAPLIFT_EXE.exists():
        # dry-run must not download/write anything
        caplift = None
        models = []
        tracked = []
        print("[note] caplift not installed; dry-run skips model listing")
    else:
        caplift = ensure_caplift()
        models = caplift_json(caplift, lms, "--available").get("availableModels", [])
        tracked = caplift_json(caplift, lms).get("wrappedModels", [])
    cands = family_candidates(models, fam)

    target = None
    if args.model_key:
        target = next((m for m in cands if m.get("modelKey") == args.model_key), None)
        if not target:
            # Already wrapped? (caplift --available hides wrapped models)
            t = next((w for w in tracked if w.get("modelKey") == args.model_key), None)
            if t:
                target = {"modelKey": t.get("modelKey", ""), "displayName": t.get("wrapperModelId", "?"),
                          "publisher": "(already wrapped)", "path": t.get("targetDir", "")}
            else:
                raise SystemExit(f"ERROR: --model-key {args.model_key} not among family candidates")
    elif cands:
        print(f"\nFound {len(cands)} matching model(s):")
        shown = list(cands)
        for i, m in enumerate(shown, 1):
            print(f"  {i}) {m.get('displayName')} - {m.get('publisher')} ({m.get('paramsString')})")
            print(f"     {m.get('path')}")
        # Offer already-wrapped family models too, so re-runs can hit the
        # "already wrapped - skipping" path instead of a dead end.
        wrapped_fam = [w for w in tracked
                       if fam["arch_re"].search(" ".join(str(w.get(k, "")) for k in
                           ("modelKey", "wrapperModelId", "baseModelId", "targetDir")))]
        for w in wrapped_fam:
            shown.append({"modelKey": w.get("modelKey", ""), "displayName": w.get("wrapperModelId", "?"),
                          "publisher": "(already wrapped)", "path": w.get("targetDir", "")})
            print(f"  {len(shown)}) {w.get('wrapperModelId', '?')} (already wrapped - {w.get('modelKey', '?')})")
        while True:
            try:
                c = input("\nWrap which model [number, q to quit]: ").strip()
            except (EOFError, OSError):
                print("\n[menu] no input available (non-interactive); use --model-key or --dry-run.")
                return
            if c.lower() == "q":
                print("nothing done.")
                return
            if c.isdigit() and 1 <= int(c) <= len(shown):
                target = shown[int(c) - 1]
                break

    print(f"\n[source] {fam['hub']}  ({fam['hf_repo']})")
    if target:
        print(f"[target] {target.get('displayName')} ({target.get('modelKey')})")

    if args.dry_run:
        print("\n[dry-run] would: download missing packs, download jinja, "
              + ("wrap via caplift + verify." if not args.no_wrap else "(no-wrap)"))
        return

    ensure_packs(fam, token, update=args.update_packs)

    jurl = f"https://huggingface.co/{fam['hf_repo']}/resolve/main/chat_template.jinja"
    CAPLIFT_DIR.mkdir(parents=True, exist_ok=True)
    jdst = CAPLIFT_DIR / f"chat_template-{fam['pack_subdir']}.jinja"
    try:
        jdst.write_bytes(http_get(jurl, token=token))
        print(f"[jinja] -> {jdst}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(f"[jinja] WARNING: {jurl} is private (HTTP {e.code}); set HF_TOKEN after publishing")
        else:
            print(f"[jinja] WARNING: download failed (HTTP {e.code}); continuing")
    except Exception as e:
        print(f"[jinja] WARNING: download failed ({e}); continuing")

    if args.no_wrap or not target:
        print("\n[no-wrap] packs + jinja installed; wrap skipped.")
        return

    already = [w for w in caplift_json(caplift, lms).get("wrappedModels", [])
               if w.get("modelKey") == target["modelKey"]]
    if already and not args.force_wrap:
        print(f"\n[wrap] already wrapped as {already[0]['wrapperModelId']} - leaving it untouched.")
        print("[wrap] (use --force-wrap to rebuild it)")
        return

    # NOTE: caplift `wrap` has no --lms flag (only `list` does); it finds LM
    # Studio via %USERPROFILE%\.lmstudio by default.
    # --force-wrap means the user explicitly asked to rebuild: pass --force
    # straight through instead of prompting.
    cmd = [caplift, "wrap", target["modelKey"], "--base-model-id", fam["hub"]]
    if args.force_wrap:
        cmd.append("--force")
    print(f"\n[wrap] running: {' '.join(cmd)}")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise SystemExit("ERROR: caplift wrap timed out")
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr)
        # Untracked wrapper dir already on disk? Offer --force-wrap rather
        # than dead-ending (caplift refuses to overwrite existing metadata).
        # caplift's error names the exact target files - parse the dir from it
        # instead of guessing the wrapper-name convention.
        m = re.search(r"already exists:\s*(.+?)[/\\](?:manifest\.json|model\.yaml)",
                      r.stdout + r.stderr)
        if m and not args.force_wrap:
            wdir = Path(m.group(1).strip())
            if wdir.is_dir():
                print(f"[wrap] wrapper dir already on disk: {wdir}")
                answer = "n"
                try:
                    if sys.stdin and sys.stdin.isatty():
                        answer = input("rebuild it with --force-wrap? [y/N]: ").strip().lower()
                except (EOFError, OSError):
                    pass
                if answer == "y":
                    cmd = [caplift, "wrap", target["modelKey"], "--base-model-id", fam["hub"], "--force"]
                    print(f"[wrap] running: {' '.join(cmd)}")
                    try:
                        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                                           encoding="utf-8", errors="replace")
                    except subprocess.TimeoutExpired:
                        raise SystemExit("ERROR: caplift wrap timed out")
                    print(r.stdout)
                else:
                    print("[wrap] leaving it untouched; re-run with --force-wrap to rebuild.")
                    raise SystemExit(2)
        if r.returncode != 0:
            answer = "n"
            try:
                if sys.stdin and sys.stdin.isatty():
                    answer = input("retry with --force? [y/N]: ").strip().lower()
            except (EOFError, OSError):
                pass
            if answer == "y" and "--force" not in cmd:
                try:
                    r = subprocess.run(cmd + ["--force"], capture_output=True, text=True, timeout=300,
                                       encoding="utf-8", errors="replace")
                except subprocess.TimeoutExpired:
                    raise SystemExit("ERROR: caplift wrap timed out")
                print(r.stdout)
            else:
                print("[wrap] not retrying with --force (it would replace existing files).")
        if r.returncode != 0:
            raise SystemExit("ERROR: wrap failed (see output above)")
    verify_wrapper(target["modelKey"])

    print("\n" + "=" * 60)
    print(" DONE - final steps:")
    print(f"  1. Restart LM Studio and select the local/... wrapper in the model picker.")
    print(f"  2. In the wrapper's settings, set Prompt Template to Manual Jinja and paste")
    print(f"     the raw file: {jdst}")
    print(f"     (use the file directly - do not copy from a web viewer,")
    print(f"      it HTML-escapes think tags)")
    print(f"  3. The Effort / Thinking / Preserve controls appear in the options panel.")
    print("=" * 60)


if __name__ == "__main__":
    main()