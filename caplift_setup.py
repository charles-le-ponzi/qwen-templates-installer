#!/usr/bin/env python3
"""One-click CapLift installer for the ponzles Qwen chat-template packs.

Wraps an installed third-party GGUF with the ponzles LM Studio hub pack
(6-level Reasoning Effort selector, None to Extra High, + thinking toggles)
using lmstudio-caplift, and downloads the pack + raw jinja template if missing.

NEVER overwrites existing models, wrappers, or hub pack files by default:
existing packs are kept (use --update-packs to replace them deliberately) and
already-wrapped models are skipped (use --force-wrap to redo one).

Stdlib only. See README.md. Use --dry-run to preview.
"""
import argparse
import hashlib
import json
import os
import random
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))
LMS_DIR = USERPROFILE / ".lmstudio"
HUB_MODELS = LMS_DIR / "hub" / "models"
CAPLIFT_DIR = USERPROFILE / ".lmstudio-caplift"
CAPLIFT_EXE = CAPLIFT_DIR / "lmstudio-caplift.exe"
CAPLIFT_REGISTRY = HUB_MODELS / ".lmstudio-caplift.json"
CFG_ROOT = LMS_DIR / ".internal" / "user-concrete-model-default-config"
RELEASE_API = "https://api.github.com/repos/SegaraRai/lmstudio-caplift/releases/latest"
PACK_FILES = ["model.yaml", "manifest.json", "README.md", "thumbnail.png"]

# --- installer self-update check (round 44) --------------------------------
# Local version of this installer script. Bump it whenever caplift_setup.py
# ships a change worth telling users about; --check-updates compares it
# against the latest GitHub release tag of THIS repository (the /latest
# endpoint already excludes drafts and pre-releases). Tag format is
# semver-ish: an optional leading 'v', dot-separated numbers, and any
# suffix is tolerated (see compare_installer_versions).
INSTALLER_VERSION = "1.0.0"
SELF_UPDATE_API = ("https://api.github.com/repos/"
                   "charles-le-ponzi/qwen-templates-installer/releases/latest")

FAMILIES = {
    "1": {
        "label": "Qwen 3.5 / 3.8 family",
        "hub": "ponzles/qwen3.8-27b",
        "pack_subdir": "qwen3.8-27b",
        "hf_repo": "ponzles/Qwen3.5-3.8-Advanced-Chat-Template",
        # Negative lookahead rejects Qwen3 size variants (qwen3-8b/32b/30b);
        # 'qwen35'/'qwen 3.5'/'qwen3.8' still match. Prefer the architecture
        # field (see family_candidates); this regex is the name fallback.
        "arch_re": re.compile(r"qwen\s*3[ ._\-]?[358](?![0-9b])", re.I),
    },
    "2": {
        "label": "Qwen 4 family",
        "hub": "ponzles/qwen4-35b-a3b",
        "pack_subdir": "qwen4-35b-a3b",
        "hf_repo": "ponzles/Qwen4-35B-A3B-Advanced-Chat-Template",
        "arch_re": re.compile(r"qwen\s*4(?![0-9])", re.I),
    },
}

# --- JSON output mode (round 41) ------------------------------------------
# One stable envelope for every --json mode. Same shape for 0, 1, or N
# results:
#   {"ok": <bool>, "mode": "<verify|fix|check-updates|batch|install>",
#    "data": <mode-specific>, "error": null or {"message": "..."}}
# Rules:
#   - stdout carries ONLY the JSON document. All other text goes to stderr.
#   - "ok" mirrors the exit code: rc 0 -> true, non-zero -> false.
#   - Fields you cannot compute are omitted, never placeholder strings.
#   - Empty computed collections are [].
# The modes take an explicit json_mode parameter (default False), so the
# text output is unchanged unless --json is passed.


def json_emit(mode, ok, data=None, error=None):
    """Print the one JSON envelope that --json modes write to stdout.

    `mode` names the mode that ran. `ok` is True on success (it mirrors
    the exit code). `data` is the mode payload: a dict whose values use
    [] for empty collections and omit fields that cannot be computed.
    `error` is null, or {"message": "..."} when the run could not finish.
    This is the only thing printed on stdout in JSON mode; it never
    raises and returns nothing.
    """
    doc = {"ok": bool(ok), "mode": mode,
           "data": data if data is not None else {},
           "error": error}
    print(json.dumps(doc, ensure_ascii=False))


def http_get(url, token=None, as_bytes=True):
    req = urllib.request.Request(url, headers={"User-Agent": "qwen-templates-installer"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    return data if as_bytes else data.decode("utf-8")


# --- download retry policy (round 43) --------------------------------------
# Transient network failures (connection/DNS errors, socket timeouts and
# resets, HTTP 408/429/500/502/503/504) are retried with bounded
# exponential backoff + small jitter. Permanent failures (HTTP
# 401/403/404 and other 4xx, TLS trust errors) are NEVER retried: they
# fail immediately with their existing guidance. Sleep is injectable so
# tests can assert the schedule without actually waiting.
RETRY_ATTEMPTS = 3          # total tries: 1 initial + 2 retries
RETRY_BASE_DELAY = 0.5      # seconds; schedule ~0.5s, 1s (capped, +jitter)
RETRY_MAX_DELAY = 2.0
RETRYABLE_CODES = frozenset({408, 429, 500, 502, 503, 504})
RETRY_JITTER = 0.1          # +/- 10% of the computed delay


def _is_transient(exc):
    """True when `exc` is a transient network failure worth retrying.

    Retried: URLError wrapping connection/DNS/socket problems (anything
    that is not a TLS trust error) and HTTPError 408/429/500/502/503/504.
    Never retried: HTTPError 401/403/404 (and other non-retryable codes),
    TLS certificate trust errors, and any non-network exception.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in RETRYABLE_CODES
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, ssl.SSLCertVerificationError):
            return False  # certificate trust problem: retrying cannot fix it
        return True       # DNS failure, connection refused/reset, timeout...
    if isinstance(exc, (socket.timeout, ConnectionError, TimeoutError)):
        return True
    return False


def _retry_delay(attempt):
    """Backoff delay in seconds before retry number `attempt` (1-based).

    Exponential (RETRY_BASE_DELAY * 2**(attempt-1)), capped at
    RETRY_MAX_DELAY, plus up to RETRY_JITTER of random jitter. Pure
    apart from the jitter draw, so tests can pin the schedule.
    """
    delay = min(RETRY_BASE_DELAY * (2 ** (attempt - 1)), RETRY_MAX_DELAY)
    return delay * (1.0 + random.uniform(-RETRY_JITTER, RETRY_JITTER))


def _download_guidance(exc):
    """Clear guidance text for an exhausted download (no traceback).

    Distinguishes 'offline / unreachable' (DNS, connection, timeout) from
    'server error' (HTTP 5xx/408/429) so the user knows what to check.
    The HTTP code itself is added by the caller when known.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return ("server error - this is usually temporary; check the "
                "upstream repo status and re-run")
    return ("network unreachable - check your connectivity and re-run; "
            "downloads resume from cache (already-downloaded files are kept)")


def http_get_with_retry(url, token=None, as_bytes=True, sleep=None):
    """http_get() with bounded retry on transient failures only.

    Returns the response like http_get(). Raises the LAST exception
    unchanged when every attempt failed transiently (callers turn it into
    guidance), or immediately on a permanent failure (401/403/404, TLS
    trust). `sleep` is injectable for tests (default time.sleep, resolved
    at call time so it can be stubbed).
    """
    if sleep is None:
        sleep = time.sleep
    last = None
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            return http_get(url, token=token, as_bytes=as_bytes)
        except Exception as exc:  # noqa: BLE001 - classified below
            last = exc
            if not _is_transient(exc):
                raise
            if attempt < RETRY_ATTEMPTS:
                sleep(_retry_delay(attempt))
    raise last


def load_token(args):
    if os.environ.get("HF_TOKEN"):
        return os.environ["HF_TOKEN"]
    if args.env_file:
        try:
            with open(args.env_file, encoding="utf-8-sig") as fh:
                for line in fh:
                    # tolerate 'export HF_TOKEN=*** and trailing # comments
                    m = re.match(r"\s*(?:export\s+)?HF_TOKEN\s*=\s*(.+?)(?:\s+#.*)?\s*$", line)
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


# --- upstream SHA256 verification of downloaded pack bytes (round 49) -----
# When a pack's manifest.json publishes a checksum table, every OTHER pack
# file downloaded in the same run is verified against it BEFORE its bytes
# touch the disk. The rules, in order of strictness:
#   - A mismatch gets exactly one fresh re-download (never a retry from any
#     cached bytes); if it mismatches again, the installer fails loudly with
#     both full 64-char digests. Nothing is written on failure.
#   - A file the manifest publishes checksums for but whose entry is missing
#     or malformed (not a 64-hex string) fails closed: no install, no
#     silent downgrade to the unverified path.
#   - A checksum section of the wrong type under "checksums"/"sha256" is a
#     malformed manifest: fail closed. "files" is a generic key, so a wrong
#     type there is skipped rather than fatal.
#   - Manifests that publish NO checksums at all keep the legacy behavior:
#     files are written unverified and the content-hash fallback in
#     compare_pack_versions() stays the only integrity signal.
# manifest.json itself is the carrier of the table and is never required to
# carry an entry for its own bytes.
CHECKSUM_KEYS = ("checksums", "sha256")
CHECKSUM_FILE_KEY = "files"


def _coerce_digest(value):
    """Normalize a published digest: 64 hex chars -> lowercase str, else None."""
    if isinstance(value, str):
        v = value.strip().lower()
        if len(v) == 64 and all(c in "0123456789abcdef" for c in v):
            return v
    return None


def _checksum_name(raw_name):
    """Normalize a published filename to a bare basename ('./x/y' -> 'y')."""
    if not isinstance(raw_name, str):
        return None
    name = raw_name.strip().replace("\\", "/").rstrip("/")
    if not name:
        return None
    return name.rsplit("/", 1)[-1]


def _harvest_checksums(raw):
    """Parse manifest.json bytes into (table, publishes).

    `table` maps a bare filename to its sha256 hex (lowercase), or to None
    when the manifest published a checksum section but this file's entry is
    missing a usable digest (fail-closed at verification time). `publishes`
    is True only when the manifest publishes at least one checksum entry;
    otherwise the caller keeps the legacy unverified path.

    Accepted shapes (merged; first key wins per filename):
      "checksums" / "sha256": {filename: "<64-hex>"}
      "files": {filename: "<64-hex>"}  or  [{"name"|"path"|"file"|"filename": ...,
                                            "sha256"|"checksum"|"digest": ...}, ...]
    A list entry that names a file and carries a digest-like field with a
    malformed value yields a None digest (fail closed); an entry with no
    digest-like field at all is not a checksum entry and is skipped.
    Raises SystemExit when "checksums"/"sha256" holds a wrong-typed value:
    a manifest that tries to publish checksums but is malformed must not
    silently downgrade to the unverified path.
    """
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, AttributeError):
        return {}, False
    if not isinstance(data, dict):
        return {}, False
    table = {}
    for key in CHECKSUM_KEYS:
        if key not in data:
            continue
        section = data[key]
        if not isinstance(section, dict):
            raise SystemExit(
                f"ERROR: manifest.json publishes a malformed checksum section "
                f"(\"{key}\" is {type(section).__name__}, expected an object "
                "mapping filename -> sha256); refusing to install "
                "unverified pack bytes (fail closed)")
        for name, value in section.items():
            bare = _checksum_name(name)
            if bare is not None:
                table.setdefault(bare, _coerce_digest(value))
    if CHECKSUM_FILE_KEY in data:
        section = data[CHECKSUM_FILE_KEY]
        entries = []
        if isinstance(section, dict):
            entries = [(name, value) for name, value in section.items()]
        elif isinstance(section, list):
            for entry in section:
                if not isinstance(entry, dict):
                    continue
                name = None
                for nk in ("name", "path", "file", "filename"):
                    if isinstance(entry.get(nk), str):
                        name = entry[nk]
                        break
                if name is None:
                    continue
                digest = None
                for dk in ("sha256", "checksum", "digest"):
                    if dk in entry:
                        digest = _coerce_digest(entry[dk])
                        break
                entries.append((name, digest))
        # A wrong-typed "files" value is skipped, not fatal: the key is too
        # generic to treat as a checksum declaration on its own.
        for name, digest in entries:
            bare = _checksum_name(name)
            if bare is not None:
                table.setdefault(bare, digest)
    return table, bool(table)


def _verify_pack_bytes(fname, data, url, token, expected):
    """Verify downloaded bytes against the published sha256; re-download once.

    Returns verified bytes. On the first mismatch the file is fetched once
    more from upstream (the bad bytes are never written anywhere); a second
    mismatch raises SystemExit naming both full 64-char digests. A
    transient network error on the re-download propagates to the caller's
    existing download-failure guidance.
    """
    actual = hashlib.sha256(data).hexdigest()
    if actual == expected:
        return data
    print(f"[pack] {fname}: sha256 mismatch (expected {expected}, got "
          f"{actual}) - re-downloading once from upstream")
    data2 = http_get_with_retry(url, token=token)
    actual2 = hashlib.sha256(data2).hexdigest()
    if actual2 == expected:
        print(f"[pack] {fname}: re-download verified OK")
        return data2
    raise SystemExit(
        f"ERROR: {fname} failed SHA256 verification against the upstream "
        f"manifest (expected {expected}, got {actual2}) - the download is "
        "corrupt or tampered with; refusing to write unverified bytes "
        "(fail closed, re-run after checking upstream)")


# --- shared pack resolution (round 52) ------------------------------------
# One resolution rule for "which pack files would a real run download",
# used by ensure_packs() AND by the --dry-run plan printer, so a preview
# can never drift from the execution. All four helpers read local state
# only: no network, no writes.

def _pack_order():
    """Pack file download order: manifest.json first (it carries checksums)."""
    return ["manifest.json"] + [f for f in PACK_FILES if f != "manifest.json"]


def _pack_dir(fam):
    """Hub directory where a family's pack files live."""
    return HUB_MODELS / "ponzles" / fam["pack_subdir"]


def _pack_url(fam, fname):
    """The HuggingFace download URL for one pack file of a family."""
    return (f"https://huggingface.co/{fam['hf_repo']}/resolve/main/"
            f"lm-studio/{fam['pack_subdir']}/{fname}")


def _missing_pack_files(fam, update):
    """Pack files a real install would download, in download order.

    Same rule ensure_packs() applies per file: keep what exists unless
    `update` is set. Reads the local hub dir only.
    """
    dst = _pack_dir(fam)
    return [f for f in _pack_order() if update or not (dst / f).exists()]


def ensure_packs(fam, token, update):
    """Download pack files into the hub dir. Existing files are KEPT unless update.

    manifest.json is fetched first so its published checksum table (round
    49, see the verification block above) is known before any other pack
    file is written. When the manifest publishes no checksums at all, the
    download behavior is exactly the legacy one.
    """
    dst = _pack_dir(fam)
    ordered = _pack_order()
    table, publishes = {}, False
    for f in ordered:
        target = dst / f
        if target.exists() and not update:
            print(f"[pack] {f}: already present, keeping (use --update-packs to replace)")
            if f == "manifest.json":
                # Other files may still be downloading: harvest the checksum
                # table from the kept local copy. A kept manifest that is
                # unreadable or malformed degrades to the legacy path with a
                # loud WARNING (it is not a fresh download to fail closed on).
                try:
                    table, publishes = _harvest_checksums(target.read_bytes())
                except SystemExit as e:
                    print(f"[pack] WARNING: local manifest.json is malformed "
                          f"({e}); pack files download unverified")
                    table, publishes = {}, False
                except OSError:
                    table, publishes = {}, False
            continue
        url = _pack_url(fam, f)
        try:
            data = http_get_with_retry(url, token=token)
            if f == "manifest.json":
                table, publishes = _harvest_checksums(data)
            elif publishes:
                expected = table.get(f)
                if expected is None:
                    raise SystemExit(
                        f"ERROR: upstream manifest publishes pack checksums "
                        f"but has no valid SHA256 entry for {f}; refusing to "
                        "install unverified bytes (fail closed)")
                data = _verify_pack_bytes(f, data, url, token, expected)
            dst.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            print(f"[pack] {f} -> {dst}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise SystemExit(
                    f"ERROR: {f} not found in {fam['hf_repo']} (file may have been removed upstream)")
            if e.code in (401, 403):
                raise SystemExit(
                    f"ERROR: cannot download {f} from {fam['hf_repo']} (HTTP {e.code}). "
                    "The repo may be private, or your HF_TOKEN missing/invalid/expired. "
                    "Set HF_TOKEN (or --env-file), or run after the repo is public."
                )
            # Transient HTTP failure (retries already exhausted): guidance.
            raise SystemExit(f"ERROR downloading {f}: HTTP {e.code} - "
                             f"{_download_guidance(e)}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            # Offline / connection failure after retries: clear guidance,
            # still a hard failure (rc 1), never a raw traceback.
            raise SystemExit(f"ERROR downloading {f}: {_download_guidance(e)}")
        except Exception as e:
            raise SystemExit(f"ERROR downloading {f}: {e}")
    return dst


def compare_pack_versions(local, upstream):
    """Pure pack version check. No network, no disk, no prompts.

    `local` and `upstream` are dicts with these keys (all optional):
        revision     - integer "revision" from manifest.json, or None
        manifest_sha - sha256 hex of manifest.json bytes, or None
        model_sha    - sha256 hex of model.yaml bytes, or None

    Returns (verdict, detail). The verdict is one of:
        "up-to-date"       - same revision, or matching content hashes
        "update-available" - upstream revision is newer, or hashes differ
        "unknown"          - no usable revision or hash to compare

    Signal order: integer revision first, then the manifest.json hash,
    then the model.yaml hash. A newer local revision is not an update.
    """
    lr = local.get("revision")
    ur = upstream.get("revision")
    if (isinstance(lr, int) and not isinstance(lr, bool)
            and isinstance(ur, int) and not isinstance(ur, bool)):
        if ur > lr:
            return "update-available", f"revision {lr} -> {ur}"
        if ur == lr:
            return "up-to-date", f"revision {lr}"
        return "up-to-date", f"local revision {lr} is newer than upstream {ur}"
    lm = local.get("manifest_sha")
    um = upstream.get("manifest_sha")
    if lm and um:
        if lm == um:
            return "up-to-date", "manifest.json hashes match"
        return "update-available", "manifest.json hashes differ"
    ly = local.get("model_sha")
    uy = upstream.get("model_sha")
    if ly and uy:
        if ly == uy:
            return "up-to-date", "model.yaml hashes match"
        return "update-available", "model.yaml hashes differ"
    return "unknown", "no usable revision or content hashes to compare"


def _parse_semverish(tag):
    """Parse a semver-ish version string into a tuple of ints, or None.

    Pure. Tolerates: surrounding whitespace, a leading 'v'/'V', any number
    of dot-separated numeric components (shorter ones are padded with
    zeros by the caller), and any trailing suffix ('-rc1', '+build.2',
    '-win', ...). Returns None when there is no leading numeric core, so
    the caller can degrade to an 'unknown' verdict instead of guessing.
    """
    if not isinstance(tag, str):
        return None
    core = tag.strip().lstrip("vV")
    m = re.match(r"^(\d+(?:\.\d+)*)", core)
    if not m:
        return None
    return tuple(int(p) for p in m.group(1).split("."))


def compare_installer_versions(local, upstream_tag):
    """Pure installer self-update check. No network, no disk, no prompts.

    `local` is the installer's own version string (INSTALLER_VERSION);
    `upstream_tag` is the latest GitHub release tag_name (the /latest
    endpoint already excludes drafts and pre-releases). Both are parsed
    semver-ish (optional leading 'v', dot-separated numbers, trailing
    suffix tolerated; see _parse_semverish).

    Returns (verdict, detail). The verdict is one of:
        "up-to-date"       - same version, or the local build is newer
        "update-available" - the upstream tag is strictly newer
        "unknown"          - either side has no parseable numeric core

    A newer local version is NOT an update (same rule as
    compare_pack_versions); an unparseable tag degrades to "unknown"
    and never raises.
    """
    lv = _parse_semverish(local)
    uv = _parse_semverish(upstream_tag)
    if lv is None:
        return "unknown", f"local version {local!r} is not parseable"
    if uv is None:
        return "unknown", f"upstream tag {upstream_tag!r} is not parseable"
    n = max(len(lv), len(uv))
    lp = lv + (0,) * (n - len(lv))
    up = uv + (0,) * (n - len(uv))
    if up > lp:
        return "update-available", f"version {local} -> {upstream_tag}"
    if up == lp:
        return "up-to-date", f"version {local}"
    return "up-to-date", f"local version {local} is newer than upstream {upstream_tag}"


def _fetch_installer_release():
    """Fetch the latest release tag for the installer's own repo. Read-only.

    No token is sent: the GitHub release feed is public and the HF token
    belongs on huggingface.co, never on a third-party host.

    Returns (tag, err): the release's tag_name string, or None plus an
    error string explaining why. Never raises: offline, a bad upstream
    response, or HTTP 404 (no releases published yet) all degrade to an
    error string, mirroring _fetch_upstream_manifest() so the self-update
    check cannot crash the run.
    """
    try:
        raw = http_get(SELF_UPDATE_API, as_bytes=False)
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None, "installer release info is not a JSON object"
        tag = data.get("tag_name")
        if not isinstance(tag, str) or not tag.strip():
            return None, "installer release has no usable tag_name"
        return tag.strip(), None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            # No releases (and no tags) published for this repo yet: this
            # is the normal state before the first release, not a failure.
            return None, "no releases published yet"
        return None, f"installer release fetch failed: HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 - self-update check degrades, never crashes
        return None, f"installer release fetch failed ({e})"


def _sha256_file(path):
    """sha256 hex of a file's bytes; None when the file is missing/unreadable."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _fetch_upstream_manifest(fam, token=None):
    """Fetch and parse a family's upstream manifest.json. Read-only.

    Returns (data, raw, err): the parsed manifest, its raw bytes, and an
    error string. On failure data/raw are None and err explains why.
    Never raises: offline or a bad upstream response degrades to an error
    string, so the version check cannot crash.
    """
    url = (f"https://huggingface.co/{fam['hf_repo']}/resolve/main/"
           f"lm-studio/{fam['pack_subdir']}/manifest.json")
    try:
        raw = http_get(url, token=token)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return None, None, f"upstream manifest is not a JSON object ({url})"
        return data, raw, None
    except urllib.error.HTTPError as e:
        return None, None, f"upstream manifest fetch failed: HTTP {e.code} ({url})"
    except Exception as e:  # noqa: BLE001 - version check degrades, never crashes
        return None, None, f"upstream manifest fetch failed ({url}: {e})"


def _read_local_pack(pack_dir):
    """Build the local side of compare_pack_versions() from a pack dir.

    Returns (local, manifest_ok). manifest_ok is False when manifest.json
    is missing or unparseable; the caller then reports an update, because
    the update path re-downloads the pack files.
    """
    pack_dir = Path(pack_dir)
    local = {"revision": None,
             "manifest_sha": _sha256_file(pack_dir / "manifest.json"),
             "model_sha": _sha256_file(pack_dir / "model.yaml")}
    manifest_ok = False
    try:
        data = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            manifest_ok = True
            rev = data.get("revision")
            if isinstance(rev, int) and not isinstance(rev, bool):
                local["revision"] = rev
    except (OSError, ValueError):  # missing, unreadable, or not valid JSON
        pass
    return local, manifest_ok


def run_check_updates(env_file=None, json_mode=False):
    """--check-updates: compare installed packs against upstream. Read-only.

    For every family that has a pack installed locally, fetch the upstream
    manifest.json and compare the "revision" field (content hashes are the
    fallback when a revision is missing). Print up-to-date or
    update-available with the local vs upstream revision, and point at the
    update path. Nothing is ever written; a network failure prints a clear
    message and the run continues with the other families.

    The installer itself is checked too (round 44): INSTALLER_VERSION is
    compared against the latest GitHub release tag of this repository
    (compare_installer_versions; the /latest endpoint already skips
    pre-releases). The installer verdict is advisory for the exit code:
    only a definitive "update-available" flips rc to 1. Fetch failures
    (offline, HTTP 404 = no releases published yet, unparseable tag)
    print a WARNING-style line and do NOT flip rc on their own, because
    the repo legitimately has no releases before its first one and the
    pack-check rc contract is pinned by the existing test suite. This is
    the deliberate reading of "a check could not complete" for the
    self-update part: it degrades to informational, never fatal.

    Returns 0 when every installed pack is up-to-date (and no installer
    update is available), 1 when an update is available or a pack check
    could not complete.

    json_mode=True prints exactly one JSON document on stdout (every other
    line goes to stderr) and keeps the same return code. The envelope
    shape is documented at json_emit(). Default False keeps the text
    output byte-identical.
    """
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    real_stdout = sys.stdout
    if json_mode:
        sys.stdout = sys.stderr  # JSON mode: every prose line goes to stderr
    payload = {"families": [], "counts": None, "error": None, "installer": None}
    try:
        rc = _check_updates_pass(env_file, payload)
    except SystemExit as e:  # only reachable in JSON mode (env-file errors)
        if not json_mode:
            raise
        payload["error"] = {"message": e.code if isinstance(e.code, str)
                            else "check could not start"}
        rc = 1
    finally:
        sys.stdout = real_stdout
    if json_mode:
        data = dict(payload["counts"] or {})
        data["families"] = payload["families"]
        data["installer"] = payload["installer"]
        json_emit("check-updates", rc == 0, data, payload["error"])
    return rc


def _check_updates_pass(env_file, payload):
    """The version-check pass itself. Returns the exit code (0 or 1).

    `payload` (a dict) collects the --json data: payload["families"] gets
    one record per installed family, payload["installer"] the self-update
    record, payload["counts"] the summary counts and payload["error"] a
    message when the run cannot start. Text mode never reads payload, so
    its output is unchanged.

    Exit code: 1 when a pack update is available, a pack check could not
    complete, or the installer itself has an update available. Installer
    fetch failures (offline, HTTP 404 = no releases yet, unparseable tag)
    are informational and do NOT flip rc on their own - see
    run_check_updates() for the reasoning.
    """
    token = None
    if env_file or os.environ.get("HF_TOKEN"):
        import argparse as _ap
        token = load_token(_ap.Namespace(env_file=env_file))
    print("=" * 60)
    print(" pack version check - local packs vs upstream")
    print("=" * 60)
    n_checked = n_update = n_fail = 0
    fams = payload["families"]
    for fam_key in sorted(FAMILIES):
        fam = FAMILIES[fam_key]
        label = fam["pack_subdir"]
        pack_dir = HUB_MODELS / "ponzles" / label
        if not any((pack_dir / f).exists() for f in PACK_FILES):
            print(f"[check] {label}: not installed locally - skipping")
            continue
        n_checked += 1
        local, manifest_ok = _read_local_pack(pack_dir)
        if not manifest_ok:
            n_update += 1
            fams.append({"family_key": fam_key, "family": label,
                         "verdict": "update-available",
                         "local_revision": local.get("revision"),
                         "upstream_revision": None,
                         "detail": "local manifest.json is missing or corrupt"})
            print(f"[check] {label}: UPDATE AVAILABLE - local manifest.json "
                  "is missing or corrupt")
            print(f"[check]        update path: python caplift_setup.py "
                  f"--family {fam_key} --update-packs")
            continue
        upstream, raw, err = _fetch_upstream_manifest(fam, token=token)
        if upstream is None:
            n_fail += 1
            fams.append({"family_key": fam_key, "family": label,
                         "verdict": "unknown",
                         "local_revision": local.get("revision"),
                         "upstream_revision": None, "detail": err})
            print(f"[check] {label}: WARNING check could not complete - {err}")
            print("[check]        offline or upstream unreachable; "
                  "nothing was changed")
            continue
        up = {"revision": upstream.get("revision"),
              "manifest_sha": hashlib.sha256(raw).hexdigest(),
              "model_sha": None}
        if not (isinstance(up["revision"], int)
                and not isinstance(up["revision"], bool)):
            # No usable upstream revision: best-effort fetch of model.yaml
            # so the content-hash fallback has both sides to compare.
            yurl = (f"https://huggingface.co/{fam['hf_repo']}/resolve/main/"
                    f"lm-studio/{fam['pack_subdir']}/model.yaml")
            try:
                up["model_sha"] = hashlib.sha256(http_get(yurl, token=token)).hexdigest()
            except Exception:  # noqa: BLE001 - fallback signal only
                pass
        verdict, detail = compare_pack_versions(local, up)
        rec = {"family_key": fam_key, "family": label, "verdict": verdict,
               "local_revision": local.get("revision"),
               "upstream_revision": up.get("revision"), "detail": detail}
        if verdict == "update-available":
            n_update += 1
            fams.append(rec)
            lrev, urev = local.get("revision"), up.get("revision")
            if (isinstance(lrev, int) and not isinstance(lrev, bool)
                    and isinstance(urev, int) and not isinstance(urev, bool)):
                rev_info = f"local revision {lrev}, upstream revision {urev}"
            else:
                rev_info = "no usable revision; content hashes differ"
            print(f"[check] {label}: UPDATE AVAILABLE ({rev_info})")
            print(f"[check]        update path: python caplift_setup.py "
                  f"--family {fam_key} --update-packs")
        elif verdict == "up-to-date":
            fams.append(rec)
            lrev, urev = local.get("revision"), up.get("revision")
            if (isinstance(lrev, int) and not isinstance(lrev, bool)
                    and isinstance(urev, int) and not isinstance(urev, bool)):
                rev_info = f"revision {lrev}"
            else:
                rev_info = "content hashes match"
            print(f"[check] {label}: up-to-date ({rev_info})")
        else:
            n_fail += 1
            fams.append(rec)
            print(f"[check] {label}: WARNING version unknown - {detail}")
            print("[check]        run the installer with --update-packs to "
                  "refresh the pack files")
    # --- installer self-update check (round 44) --------------------------
    # Compare INSTALLER_VERSION against the latest GitHub release tag of
    # this repo. Fetch failures (offline, HTTP 404 = no releases yet,
    # unparseable tag) degrade to an informational line and do NOT flip
    # rc; only a definitive update-available does (see run_check_updates).
    inst_tag, inst_err = _fetch_installer_release()
    if inst_tag is not None:
        inst_verdict, inst_detail = compare_installer_versions(
            INSTALLER_VERSION, inst_tag)
    else:
        inst_verdict, inst_detail = "unknown", inst_err
    n_inst_update = 1 if inst_verdict == "update-available" else 0
    payload["installer"] = {"local_version": INSTALLER_VERSION,
                            "upstream_tag": inst_tag,
                            "verdict": inst_verdict,
                            "detail": inst_detail}
    if inst_verdict == "update-available":
        print(f"[check] installer: UPDATE AVAILABLE - local {INSTALLER_VERSION},"
              f" latest release {inst_tag}")
        print("[check]        update path: download the latest caplift_setup.py"
              " from https://github.com/charles-le-ponzi/"
              "qwen-templates-installer/releases")
    elif inst_verdict == "up-to-date":
        print(f"[check] installer: up-to-date (version {INSTALLER_VERSION})")
    elif inst_tag is not None:
        # Fetched fine, but the tag has no parseable numeric core.
        print(f"[check] installer: WARNING version unknown - {inst_detail}")
    elif inst_err == "no releases published yet":
        print("[check] installer: no releases published yet")
    else:
        print(f"[check] installer: WARNING check could not complete - {inst_err}")
        print("[check]        offline or GitHub unreachable; nothing was changed")

    payload["counts"] = {"checked": n_checked,
                         "up_to_date": n_checked - n_update - n_fail,
                         "update_available": n_update, "unknown": n_fail,
                         "installer_update_available": n_inst_update}
    print("\n" + "=" * 60)
    if n_checked == 0:
        print("[check] no family packs installed locally - nothing to check.")
        print("[check] run the installer first: python caplift_setup.py")
        if n_inst_update:
            print("[check] installer update available - see the update path "
                  "above")
        return 1 if n_inst_update else 0
    print(f"[check] {n_checked} pack(s) checked: {n_update} update(s) "
          f"available, {n_fail} check(s) failed")
    if n_update:
        print("[check] to update: re-run the installer with --update-packs "
              "(see the update path above)")
    if n_fail:
        print("[check] WARNING: some checks could not complete (offline?). "
              "Re-run when the network is back.")
    if n_inst_update:
        print("[check] installer update available - download the latest "
              "caplift_setup.py (see the update path above)")
    print("=" * 60)
    return 1 if (n_update or n_fail or n_inst_update) else 0


def _update_resolve_family(fam_key, fam, token):
    """Resolve one family for --update: verdict + the data the apply needs.

    The SAME resolution path --check-updates uses: installed-pack probe,
    local manifest read, upstream manifest fetch, compare_pack_versions().
    Returns a dict:
        verdict   - 'update-available' | 'up-to-date' | 'unknown'
        detail    - human-readable reason (verdict source)
        local_rev / upstream_rev - revision ints or None
        reason    - why a non-update verdict is not an update
    Never raises: a fetch failure degrades to verdict 'unknown' with the
    error in detail (the caller leaves the family untouched).
    """
    label = fam["pack_subdir"]
    pack_dir = _pack_dir(fam)
    if not any((pack_dir / f).exists() for f in PACK_FILES):
        return {"verdict": "not-installed", "detail": "not installed locally",
                "local_rev": None, "upstream_rev": None}
    local, manifest_ok = _read_local_pack(pack_dir)
    if not manifest_ok:
        return {"verdict": "update-available",
                "detail": "local manifest.json is missing or corrupt",
                "local_rev": local.get("revision"), "upstream_rev": None}
    upstream, raw, err = _fetch_upstream_manifest(fam, token=token)
    if upstream is None:
        return {"verdict": "unknown", "detail": err,
                "local_rev": local.get("revision"), "upstream_rev": None}
    up = {"revision": upstream.get("revision"),
          "manifest_sha": hashlib.sha256(raw).hexdigest(),
          "model_sha": None}
    verdict, detail = compare_pack_versions(local, up)
    return {"verdict": verdict, "detail": detail,
            "local_rev": local.get("revision"),
            "upstream_rev": up.get("revision")}


def _update_family_wrappers(fam_key, fam):
    """Caplift registry entries belonging to a family (update scope).

    Reads the registry directly (same file lookup_wrapper_key uses): an
    entry is in the family's update scope when its baseModelId is the
    family hub or its wrapper/name matches the family. Returns [] when
    the registry is missing/unreadable (nothing tracked to re-attach).
    """
    try:
        reg = json.loads(CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(reg, dict):
        return []
    out = []
    for w in reg.get("wrappedModels", []):
        if not isinstance(w, dict):
            continue
        probe = {"displayName": w.get("wrapperModelId", ""),
                 "path": w.get("targetDir", ""),
                 "publisher": w.get("baseModelId", "")}
        if probe["publisher"] == fam["hub"] or matches_family(probe, fam):
            out.append(w)
    return out


def _print_update_plan(fam_key, fam, info):
    """Print the exact plan --update would apply for one family. Read-only.

    Every fact comes from the same resolvers the real run uses
    (_missing_pack_files with update=True for the pack re-downloads,
    _pack_url/_pack_dir for the URLs, lookup_wrapper_key +
    _config_path_for for the attach targets), so the preview cannot
    drift from the execution. This function prints only: no downloads,
    no writes, no subprocess calls. Every line carries the '[update]'
    marker so tooling can tell update lines from other modes' lines.
    """
    label = fam["pack_subdir"]
    print(f"[update] plan - {label} (family {fam_key}): "
          f"{info['verdict']} ({info['detail']})")
    if info["verdict"] != "update-available":
        if info["verdict"] == "not-installed":
            print(f"[update]        {label}: not installed locally; "
                  "nothing to update")
        elif info["verdict"] == "up-to-date":
            print(f"[update]        {label}: up-to-date; left untouched")
        else:
            print(f"[update]        {label}: check could not complete "
                  f"({info['detail']}); left untouched")
        return
    step = 0
    # 1. Pack re-downloads: the same missing-file rule ensure_packs()
    #    applies with update=True (every pack file is replaced).
    step += 1
    dst = _pack_dir(fam)
    missing = _missing_pack_files(fam, True)
    print(f"[update]        {step}. re-download {len(missing)} pack "
          f"file(s) into {dst} (update=True replaces existing files):")
    for f in missing:
        print(f"[update]           {f}  <-  {_pack_url(fam, f)}")
    # 2. Jinja re-download + cache write (same URL/path as the run).
    step += 1
    jurl = f"https://huggingface.co/{fam['hf_repo']}/resolve/main/chat_template.jinja"
    jdst = CAPLIFT_DIR / f"chat_template-{fam['pack_subdir']}.jinja"
    print(f"[update]        {step}. re-download the jinja template and "
          f"write {jdst}  <-  {jurl}")
    # 3. Re-wrap + re-attach + verify: the wrappers in this family's
    #    update scope, each named by its registry-resolved config path.
    step += 1
    entries = _update_family_wrappers(fam_key, fam)
    if not entries:
        print(f"[update]        {step}. no wrappers tracked for this "
              "family in the caplift registry; nothing to re-attach")
    else:
        print(f"[update]        {step}. re-verify and re-attach "
              f"{len(entries)} wrapper(s) (re-wrap via the install "
              "pipeline if a wrapper is broken):")
        for w in entries:
            mk = w.get("modelKey", "?")
            wk = w.get("wrapperModelId", "")
            if wk:
                cfg = _config_path_for(CFG_ROOT, wk)
                print(f"[update]           {mk} (wrapper {wk}): verify, "
                      f"re-attach if needed -> {cfg}")
            else:
                print(f"[update]           {mk}: registry entry has no "
                      "wrapperModelId; reported, not repaired")
    print(f"[update]        {step + 1}. verify the family's wrappers "
          "after re-attach (read-back against the fresh jinja)")
    print("[update] end of plan - nothing was downloaded or written "
          "(dry-run).")


def run_update(env_file=None, dry_run=False, family=None, json_mode=False):
    """--update: APPLY mode - apply what --check-updates reports.

    Runs the same pack revision check --check-updates does (same
    resolution: _update_resolve_family -> compare_pack_versions), then
    for every family with verdict 'update-available':
      1. ensure_packs(fam, token, update=True) re-downloads the pack
         files (existing files are replaced; the manifest's SHA256
         table is verified fail-closed as in every download path);
      2. the family's jinja template is re-downloaded into the cache;
      3. the family's tracked wrappers are re-verified and re-attached
         with the fresh template (fix_one_wrapper: the same repair the
         --verify --fix path uses), then re-verified.
    Families that are up-to-date are never touched. Families whose
    check could not complete (offline/unknown) are left untouched and
    reported. A failure in one family never corrupts another: each
    family's apply is isolated (SystemExit from a download becomes a
    reported failure, the next family still runs).

    `family` optionally pins the scope to one family key ('1'/'2');
    None checks and updates every installed family.

    dry_run=True prints the full plan through the same resolvers the
    real run uses and writes nothing (zero network beyond the manifest
    fetches the check itself needs; offline degrades gracefully like
    --check-updates).

    Returns 0 when every installed family is up-to-date or was updated
    successfully, 1 when an update could not be applied or a check
    could not complete.

    json_mode=True prints exactly one JSON document on stdout (every
    other line goes to stderr) and keeps the same return code. The
    envelope shape is documented at json_emit(). Default False keeps
    the text output.
    """
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    real_stdout = sys.stdout
    if json_mode:
        sys.stdout = sys.stderr  # JSON mode: every prose line goes to stderr
    payload = {"families": [], "error": None}
    try:
        rc = _update_pass(env_file, dry_run, family, payload)
    except SystemExit as e:  # only reachable in JSON mode (env-file errors)
        if not json_mode:
            raise
        payload["error"] = {"message": e.code if isinstance(e.code, str)
                            else "update could not start"}
        rc = 1
    finally:
        sys.stdout = real_stdout
    if json_mode:
        fams = payload["families"]
        counts = {"updated": sum(1 for f in fams if f["verdict"] == "updated"),
                  "up_to_date": sum(1 for f in fams
                                    if f["verdict"] == "up-to-date"),
                  "failed": sum(1 for f in fams
                                if f["verdict"] in ("failed", "unknown"))}
        data = {"families": fams, "counts": counts, "dry_run": bool(dry_run)}
        json_emit("update", rc == 0, data, payload["error"])
    return rc


def _update_pass(env_file, dry_run, family, payload):
    """The --update pass itself. Returns the exit code (0 or 1).

    `payload` (a dict) collects the --json data: payload["families"]
    gets one record per installed family (verdict/detail/per-family
    apply outcome) and payload["error"] a message when the run cannot
    start. Text mode never reads payload, so its output is unchanged.

    Exit code: 1 when an update could not be applied or a family check
    could not complete; 0 when every installed family is up-to-date or
    was updated successfully. A dry run returns 0 unless the plan
    itself could not be resolved (env-file error).
    """
    if family is not None and family not in FAMILIES:
        print(f"ERROR: unknown family {family!r}; valid: "
              f"{', '.join(FAMILIES)}")
        return 1
    token = None
    if env_file or os.environ.get("HF_TOKEN"):
        import argparse as _ap
        token = load_token(_ap.Namespace(env_file=env_file))
    print("=" * 60)
    print(" pack update - apply reported pack updates"
          + (" (dry-run: plan only)" if dry_run else ""))
    print("=" * 60)
    fams = payload["families"]
    n_updated = n_uptodate = n_failed = 0
    jinja_cache = {}
    fam_keys = [family] if family else sorted(FAMILIES)
    for fam_key in fam_keys:
        fam = FAMILIES[fam_key]
        label = fam["pack_subdir"]
        info = _update_resolve_family(fam_key, fam, token)
        rec = {"family_key": fam_key, "family": label,
               "verdict": info["verdict"], "detail": info["detail"],
               "local_revision": info["local_rev"],
               "upstream_revision": info["upstream_rev"]}
        fams.append(rec)
        if dry_run:
            # Plan-resolution mode: print the plan for EVERY in-scope
            # family (including not-installed and unknown ones) and
            # write nothing.
            _print_update_plan(fam_key, fam, info)
            continue
        if info["verdict"] == "not-installed":
            print(f"[update] {label}: not installed locally - skipping")
            continue
        if info["verdict"] == "up-to-date":
            n_uptodate += 1
            rec["verdict"] = "up-to-date"
            print(f"[update] {label}: up-to-date ({info['detail']}) - "
                  "left untouched")
            continue
        if info["verdict"] == "unknown":
            # Check could not complete (offline/unknown): leave untouched,
            # report, and count as a failure (same contract as
            # --check-updates: a check that could not run is not a pass).
            n_failed += 1
            rec["verdict"] = "unknown"
            print(f"[update] {label}: WARNING check could not complete - "
                  f"{info['detail']}")
            print(f"[update]        {label} left untouched; re-run when "
                  "the network is back")
            continue
        # --- verdict update-available: apply it, isolated per family ---
        print(f"[update] {label}: UPDATE AVAILABLE ({info['detail']}) - "
              "applying")
        try:
            _update_apply_family(fam_key, fam, token, jinja_cache)
        except SystemExit as e:
            # ensure_packs() and the download paths raise SystemExit with
            # guidance on failure; one family's failure must not abort
            # the others (failure isolation like run_batch).
            n_failed += 1
            rec["verdict"] = "failed"
            rec["error"] = str(e)
            print(f"[update] {label}: FAILED to update - {e}")
            continue
        except Exception as e:  # noqa: BLE001 - isolation: never crash
            n_failed += 1
            rec["verdict"] = "failed"
            rec["error"] = str(e)
            print(f"[update] {label}: FAILED to update ({e})")
            continue
        n_updated += 1
        rec["verdict"] = "updated"
        print(f"[update] {label}: updated OK")
    print("\n" + "=" * 60)
    if not fams:
        print("[update] no family packs installed locally - nothing to "
              "update.")
        print("[update] run the installer first: python caplift_setup.py")
        print("=" * 60)
        return 0
    print(f"[update] summary: {n_updated} updated, {n_uptodate} "
          f"up-to-date, {n_failed} failed")
    if dry_run:
        print("[update] dry-run: nothing was downloaded or written; "
              "re-run without --dry-run to apply")
    print("=" * 60)
    return 1 if n_failed else 0


def _update_restore_pack(fam, saved):
    """Put a family's pack dir back to its pre-update state (best effort).

    `saved` maps each pack file to its pre-update bytes, False when the
    file did not exist before the update (a failed update that created
    it: remove it again), None when it existed but was unreadable (leave
    whatever is there now). Never raises: a restore failure prints a
    WARNING; the original download error still wins.
    """
    dst = _pack_dir(fam)
    for f, data in saved.items():
        p = dst / f
        try:
            if data is None:
                continue
            if data is False:
                if p.exists():
                    p.unlink()
            else:
                p.write_bytes(data)
        except OSError as e:
            print(f"[update] WARNING: could not restore {f} ({e}); the "
                  "family may be left in a mixed state - re-run with "
                  "--update-packs once the network is back")


def _update_apply_family(fam_key, fam, token, jinja_cache):
    """Apply one family's update. Raises SystemExit on download failure.

    Steps (all reuse the existing machinery):
      1. ensure_packs(fam, token, update=True): re-download every pack
         file, replacing the existing ones; the manifest checksum table
         is verified fail-closed inside ensure_packs. The existing pack
         files are snapshotted first and restored byte-for-byte if the
         re-download fails partway: ensure_packs writes each file as it
         lands, so a failure after manifest.json landed would otherwise
         leave a NEW manifest over OLD pack files - and every later
         revision check would call that family up-to-date (revision
         match) while its files stay stale.
      2. Re-download the family's jinja template into the caplift cache
         (the same file the verify/fix paths compare against).
      3. Re-verify + re-attach the family's tracked wrappers with the
         fresh template (fix_one_wrapper: idempotent attach + read-back
         verify). Wrappers that verify clean are left byte-identical;
         broken ones are repaired.
    A wrapper that cannot be repaired is a loud WARNING, not a crash:
    the family still counts as updated (the pack landed), mirroring how
    the install pipeline treats a failed attach.
    """
    label = fam["pack_subdir"]
    # 1. Pack re-download (update=True replaces existing files), with the
    #    old files snapshotted so a partway failure restores them instead
    #    of leaving a new manifest over stale pack files (see docstring).
    dst = _pack_dir(fam)
    saved = {}
    for f in PACK_FILES:
        p = dst / f
        if not p.exists():
            saved[f] = False  # did not exist: restore removes it again
            continue
        try:
            saved[f] = p.read_bytes()
        except OSError:
            saved[f] = None  # unreadable: leave whatever lands
    try:
        ensure_packs(fam, token, update=True)
    except BaseException:
        _update_restore_pack(fam, saved)
        raise
    # 2. Jinja re-download into the cache (same path the fix path uses).
    text, err = _jinja_cache_get(jinja_cache, fam_key, token)
    if text is None:
        print(f"[update] {label}: WARNING jinja re-download failed "
              f"({err}); wrappers keep their current template")
    else:
        try:
            CAPLIFT_DIR.mkdir(parents=True, exist_ok=True)
            jdst = CAPLIFT_DIR / f"chat_template-{label}.jinja"
            jdst.write_text(text, encoding="utf-8")
            print(f"[update] [jinja] -> {jdst}")
        except OSError as e:
            print(f"[update] {label}: WARNING could not cache the jinja "
                  f"({e}); wrappers keep their current template")
    # 3. Re-verify + re-attach the family's wrappers. The shared cache
    #    keeps the fresh jinja in memory: verify/fix never re-download it.
    entries = _update_family_wrappers(fam_key, fam)
    if not entries:
        print(f"[update] {label}: no wrappers tracked for this family; "
              "pack updated, nothing to re-attach")
        return
    cache = jinja_cache
    n_ok = n_fixed = n_broken = 0
    for w in entries:
        mk = w.get("modelKey", "?")
        if verify_one_wrapper(w, token=token, cache=cache):
            n_ok += 1
            continue
        # Failed verify: repair it (re-attach the fresh template, then
        # re-verify). fix_one_wrapper never raises.
        if fix_one_wrapper(w, token=token, cache=cache):
            n_fixed += 1
            print(f"[update] {label}: {mk} re-attached and re-verified")
        else:
            n_broken += 1
            print(f"[update] {label}: WARNING {mk} could not be "
                  "re-attached; manual fallback: paste the jinja into "
                  "the wrapper's Prompt Template")
    print(f"[update] {label}: wrappers: {n_ok} verified, {n_fixed} "
          f"re-attached, {n_broken} still broken")


def run_doctor(env_file=None, json_mode=False):
    """--doctor: read-only health check of the install state.

    Runs a grouped pass/warn/fail checklist over six areas:
      registry        - the caplift registry exists and parses
      hub-cache       - every installed/resolved family has its pack files
      wrapper-attach  - each wrapper's template matches the cached jinja
      config-validity - each wrapper config parses with the required shape
      pack-revisions  - local packs vs upstream (network; warn when offline)
      installer-ver   - this script vs the latest GitHub release (warn when
                        offline or when no releases are published yet)

    Read-only: nothing is written, downloaded to disk, or mutated. A
    broken probe degrades to a failed check, never a crash. An update
    being available is a WARN, not a fail: only a fail flips the exit
    code (0 = no fails, warnings allowed; 1 = any fail).

    json_mode=True prints exactly one JSON document on stdout (every
    other line goes to stderr) and keeps the same return code. The
    envelope shape is documented at json_emit().
    """
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    real_stdout = sys.stdout
    if json_mode:
        sys.stdout = sys.stderr  # JSON mode: every prose line goes to stderr
    payload = {"checks": [], "error": None}
    try:
        rc = _doctor_pass(env_file, payload)
    except SystemExit as e:  # only reachable via a broken env file
        if not json_mode:
            raise
        payload["error"] = {"message": e.code if isinstance(e.code, str)
                            else "doctor could not start"}
        rc = 1
    finally:
        sys.stdout = real_stdout
    if json_mode:
        checks = payload["checks"]
        counts = {"pass": 0, "warn": 0, "fail": 0}
        for c in checks:
            counts[c["status"]] = counts.get(c["status"], 0) + 1
        data = {"checks": checks, "counts": counts,
                "total": len(checks)}
        json_emit("doctor", rc == 0, data, payload["error"])
    return rc


def _doctor_check(checks, group, name, status, detail, fix=None):
    """Append one doctor check record. status is pass/warn/fail."""
    rec = {"group": group, "check": name, "status": status,
           "detail": detail}
    if fix:
        rec["fix"] = fix
    checks.append(rec)
    return rec


def _doctor_resolve_families(reg_entries):
    """Family keys in scope for the hub-cache check.

    A family is in scope when its pack dir holds at least one pack file
    or a registry entry resolves to it (baseModelId or wrapper name,
    same matchers the installer uses). Returns sorted family keys.
    """
    in_scope = set()
    for fk, fam in FAMILIES.items():
        dst = _pack_dir(fam)
        if any((dst / f).exists() for f in PACK_FILES):
            in_scope.add(fk)
    for w in reg_entries:
        probe = {"displayName": w.get("wrapperModelId", ""),
                 "path": w.get("targetDir", ""),
                 "publisher": w.get("baseModelId", "")}
        for fk, fam in FAMILIES.items():
            if probe.get("publisher") == fam["hub"] or matches_family(probe, fam):
                in_scope.add(fk)
    return sorted(in_scope)


def _doctor_cached_jinja(fam_keys):
    """First existing cached jinja file for the candidate families.

    Returns (path, fam_key) or (None, None). Doctor never downloads: it
    compares against the jinja a previous install/verify run cached.
    """
    for fk in fam_keys:
        p = CAPLIFT_DIR / ("chat_template-%s.jinja"
                           % FAMILIES[fk]["pack_subdir"])
        if p.exists():
            return p, fk
    return None, None


def _doctor_pass(env_file, payload):
    """The doctor pass itself. Returns the exit code (0 or 1).

    Every check is wrapped so a broken probe becomes a fail record,
    never a crash. `payload` collects the check records for the --json
    envelope. Exit code: 0 when no check failed (warnings allowed),
    1 when any check failed.
    """
    checks = payload["checks"]
    print("=" * 60)
    print(" CapLift doctor - install health check (read-only)")
    print("=" * 60)

    token = None
    try:
        if env_file or os.environ.get("HF_TOKEN"):
            import argparse as _ap
            token = load_token(_ap.Namespace(env_file=env_file))
    except SystemExit as e:
        _doctor_check(checks, "registry", "env-file", "fail", str(e))

    # --- (a) registry: present + parseable ------------------------------
    reg_entries = []
    try:
        reg = json.loads(CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
        if isinstance(reg, dict) and isinstance(reg.get("wrappedModels"), list):
            reg_entries = reg["wrappedModels"]
            _doctor_check(checks, "registry", "registry", "pass",
                          f"{CAPLIFT_REGISTRY}: {len(reg_entries)} wrapper(s) "
                          "tracked")
        else:
            _doctor_check(checks, "registry", "registry", "fail",
                          f"{CAPLIFT_REGISTRY} is not a registry object "
                          "(wrappedModels list missing)",
                          fix="re-run the installer, or delete the file and "
                              "re-wrap")
    except FileNotFoundError:
        _doctor_check(checks, "registry", "registry", "fail",
                      f"registry not found: {CAPLIFT_REGISTRY}",
                      fix="run the installer: python caplift_setup.py")
    except (OSError, json.JSONDecodeError) as e:
        _doctor_check(checks, "registry", "registry", "fail",
                      f"registry unreadable/corrupt ({e})",
                      fix="re-run the installer, or delete the file and "
                          "re-wrap")

    # --- (b) hub cache: pack files for installed/resolved families ------
    fam_keys = _doctor_resolve_families(reg_entries)
    if not fam_keys:
        _doctor_check(checks, "hub-cache", "packs", "warn",
                      "no family packs installed and none resolved from the "
                      "registry",
                      fix="run the installer: python caplift_setup.py")
    for fk in fam_keys:
        fam = FAMILIES[fk]
        label = fam["pack_subdir"]
        try:
            missing = [f for f in _pack_order()
                       if not (_pack_dir(fam) / f).exists()]
            if missing:
                _doctor_check(checks, "hub-cache", f"packs-{label}", "fail",
                              f"{label}: missing pack file(s): "
                              + ", ".join(missing),
                              fix=f"run the installer: python caplift_setup.py "
                                  f"--family {fk}")
            else:
                _doctor_check(checks, "hub-cache", f"packs-{label}", "pass",
                              f"{label}: all {len(_pack_order())} pack "
                              "files present")
        except OSError as e:
            _doctor_check(checks, "hub-cache", f"packs-{label}", "fail",
                          f"{label}: pack dir unreadable ({e})")

    # --- (c)+(d) per-wrapper: config validity + attach content ----------
    for w in reg_entries:
        model_key = w.get("modelKey", "?")
        wrapper_key = w.get("wrapperModelId", "")
        if not wrapper_key:
            _doctor_check(checks, "wrapper-attach", model_key, "fail",
                          "registry entry has no wrapperModelId",
                          fix="re-run the installer")
            _doctor_check(checks, "config-validity", model_key, "fail",
                          "registry entry has no wrapperModelId; config "
                          "path unknown")
            continue
        cfg_path = _config_path_for(CFG_ROOT, wrapper_key)
        # Family resolution for the cached-jinja pick (same matchers as
        # verify_one_wrapper): single match wins, else try every family.
        probe = {"displayName": wrapper_key,
                 "path": w.get("targetDir", ""),
                 "publisher": w.get("baseModelId", "")}
        cand = [k for k, f in FAMILIES.items() if matches_family(probe, f)]
        if not cand:
            cand = list(FAMILIES)
        # (d) config validity: exists, parses, load.fields is a list.
        cfg = None
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if not isinstance(cfg, dict):
                raise ValueError("config is not a JSON object")
            fields = cfg.get("load", {}).get("fields")
            if not isinstance(fields, list):
                raise ValueError("config load.fields missing/not a list")
        except FileNotFoundError:
            _doctor_check(checks, "config-validity", model_key, "fail",
                          f"config not found: {cfg_path} (never attached?)",
                          fix="re-run the installer, or use --verify --fix")
        except (OSError, json.JSONDecodeError, ValueError, AttributeError) as e:
            _doctor_check(checks, "config-validity", model_key, "fail",
                          f"config unreadable/corrupt ({e})",
                          fix="re-run the installer, or use --verify --fix")
        if cfg is not None:
            _doctor_check(checks, "config-validity", model_key, "pass",
                          "config parses; load.fields present")
            # (c) wrapper attach: template content vs the cached jinja.
            jpath, jfk = _doctor_cached_jinja(cand)
            if jpath is not None:
                try:
                    ok, detail = verify_attachment(cfg_path, jpath)
                except Exception as e:  # noqa: BLE001 - probe degrades
                    ok, detail = False, f"attach probe failed ({e})"
                if ok:
                    _doctor_check(checks, "wrapper-attach", model_key,
                                  "pass", detail)
                else:
                    _doctor_check(checks, "wrapper-attach", model_key,
                                  "fail", detail,
                                  fix="re-run the installer, or use "
                                      "--verify --fix")
            else:
                n = len([f for f in cfg.get("load", {}).get("fields", [])
                         if isinstance(f, dict)
                         and f.get("key") == "llm.load.promptTemplate"])
                if n == 1:
                    _doctor_check(checks, "wrapper-attach", model_key,
                                  "warn",
                                  "template attached; content NOT compared "
                                  "(no cached jinja on disk)",
                                  fix="run --verify online to compare "
                                      "against a fresh download")
                else:
                    _doctor_check(checks, "wrapper-attach", model_key,
                                  "fail",
                                  f"{n} promptTemplate field(s) (expected "
                                  "1); no cached jinja to compare",
                                  fix="re-run the installer, or use "
                                      "--verify --fix")

    # --- (e) pack revisions: local vs upstream (network, warn offline) --
    n_rev_checked = 0
    for fk in fam_keys:
        fam = FAMILIES[fk]
        label = fam["pack_subdir"]
        pack_dir = _pack_dir(fam)
        if not (pack_dir / "manifest.json").exists():
            continue  # hub-cache already reported the missing files
        n_rev_checked += 1
        try:
            local, manifest_ok = _read_local_pack(pack_dir)
            if not manifest_ok:
                _doctor_check(checks, "pack-revisions", label, "fail",
                              "local manifest.json is missing or corrupt",
                              fix=f"run the installer: python caplift_setup.py "
                                  f"--family {fk} --update-packs")
                continue
            upstream, raw, err = _fetch_upstream_manifest(fam, token=token)
            if upstream is None:
                _doctor_check(checks, "pack-revisions", label, "warn",
                              f"could not compare with upstream - {err}",
                              fix="re-run --doctor when the network is back")
                continue
            up = {"revision": upstream.get("revision"),
                  "manifest_sha": hashlib.sha256(raw).hexdigest(),
                  "model_sha": None}
            verdict, detail = compare_pack_versions(local, up)
            if verdict == "up-to-date":
                _doctor_check(checks, "pack-revisions", label, "pass",
                              f"up-to-date ({detail})")
            elif verdict == "update-available":
                _doctor_check(checks, "pack-revisions", label, "warn",
                              f"update available ({detail})",
                              fix=f"run the installer: python caplift_setup.py "
                                  f"--family {fk} --update-packs")
            else:
                _doctor_check(checks, "pack-revisions", label, "warn",
                              f"version unknown ({detail})")
        except Exception as e:  # noqa: BLE001 - a broken probe is a fail
            _doctor_check(checks, "pack-revisions", label, "fail",
                          f"revision probe failed ({e})")
    if n_rev_checked == 0 and fam_keys:
        _doctor_check(checks, "pack-revisions", "revisions", "warn",
                      "no installed manifest to compare (pack files "
                      "missing? see hub-cache)")

    # --- (f) installer version (network, warn offline/404) --------------
    try:
        inst_tag, inst_err = _fetch_installer_release()
        if inst_tag is not None:
            verdict, detail = compare_installer_versions(
                INSTALLER_VERSION, inst_tag)
            if verdict == "up-to-date":
                _doctor_check(checks, "installer-ver", "installer", "pass",
                              f"up-to-date ({detail})")
            elif verdict == "update-available":
                _doctor_check(checks, "installer-ver", "installer", "warn",
                              f"update available ({detail})",
                              fix="download the latest caplift_setup.py "
                                  "from the GitHub releases page")
            else:
                _doctor_check(checks, "installer-ver", "installer", "warn",
                              f"version unknown ({detail})")
        else:
            _doctor_check(checks, "installer-ver", "installer", "warn",
                          f"could not check - {inst_err}",
                          fix="re-run --doctor when the network is back")
    except Exception as e:  # noqa: BLE001 - a broken probe is a warn here
        _doctor_check(checks, "installer-ver", "installer", "warn",
                      f"version probe failed ({e})")

    # --- summary: stable group by area (first appearance wins), so the
    #     rendered report and the --json checks share one order.
    order = []
    for c in checks:
        if c["group"] not in order:
            order.append(c["group"])
    checks[:] = [c for g in order for c in checks if c["group"] == g]
    n_pass = sum(1 for c in checks if c["status"] == "pass")
    n_warn = sum(1 for c in checks if c["status"] == "warn")
    n_fail = sum(1 for c in checks if c["status"] == "fail")
    print("=" * 60)
    for g in order:
        print(f"[doctor] {g}:")
        for c in checks:
            if c["group"] != g:
                continue
            mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[c["status"]]
            print(f"[doctor]   [{mark}] {c['check']}: {c['detail']}")
            if c.get("fix"):
                print(f"[doctor]          fix: {c['fix']}")
    print("-" * 60)
    print(f"[doctor] summary: {n_pass} pass, {n_warn} warn, {n_fail} fail")
    if n_fail:
        print("[doctor] RESULT: FAIL - problems found above; see the fix "
              "lines")
    elif n_warn:
        print("[doctor] RESULT: OK with warnings - the install works; the "
              "warnings are advisory")
    else:
        print("[doctor] RESULT: OK - install is healthy")
    print("=" * 60)
    return 1 if n_fail else 0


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


def matches_family(model, fam):
    """Match a caplift model to a template family.

    Prefer the architecture field (caplift exposes e.g. 'qwen35', 'qwen4exp');
    fall back to a name regex over display/path/publisher. Returns True/False.
    """
    arch = str(model.get("architecture") or "")
    if arch:
        a = arch.lower()
        if fam["hub"].startswith("ponzles/qwen3.8"):   # family 1
            # lookahead rejects size variants like qwen3-32b / qwen3moe
            return bool(re.search(r"qwen\s*3[ ._\-]?[358](?![0-9b])|qwen35(?![0-9b])|qwen3[_.][58]", a))
        else:                                           # family 2
            return bool(re.search(r"qwen\s*4(?![0-9])", a))
    blob = " ".join(str(model.get(k, "")) for k in ("displayName", "path", "publisher"))
    return bool(fam["arch_re"].search(blob))


def family_candidates(models, fam):
    return [m for m in models if matches_family(m, fam)]


def custom_field_namespace(model_key):
    """Derive the LM Studio customField config-key namespace from a model key.

    LM Studio convention (reverse-engineered from working configs and confirmed
    against LM Studio's bundle: 'ext.virtualModel.customField.' + ns + '.' + field):
    split the key on '/', '-' and '_' (all act as separators), drop separators,
    lowercase the first segment, then camelCase the rest: the first remaining
    segment stays lowercase, every following segment gets its first letter
    uppercased (digits stay as-is). Segments are joined with '.'.

    Examples:
        'local/qwen4-35b-a3b'        -> 'local.qwen435bA3b'
        'local/altworld_hemmingway-1'-> 'local.altworldHemmingway1'
        'local/hermes-agentic-coder' -> 'local.hermesAgenticCoder'
    """
    parts = [p for p in re.split(r"[/\-_]", model_key) if p]
    if not parts:
        return ""
    result = parts[0].lower()
    rest = []
    for i, part in enumerate(parts[1:]):
        if i == 0 or not part[0].isalpha():
            rest.append(part)  # first segment of the name stays lowercase
        else:
            rest.append(part[0].upper() + part[1:])
    if rest:
        result += "." + "".join(rest)
    return result


# --- Atomic config writes (round 57) ---------------------------------------
# Every config write in this installer (LM Studio wrapper configs and the
# caplift registry) goes through write_config_atomic(): a crash-safe
# temp-file write plus an atomic os.replace, with an optional .bak snapshot
# that is restored when the write fails, so a config on disk is never left
# partial or corrupted.
#
# Why these pieces (verified against the CPython docs and real Windows
# reports of atomic-write failures):
#   - The temp file lives in the SAME directory as the target: os.replace is
#     only atomic within one filesystem.
#   - os.replace, NOT os.rename: on Windows os.rename always raises
#     FileExistsError when the target exists; os.replace overwrites
#     atomically (MoveFileExW with MOVEFILE_REPLACE_EXISTING).
#   - Windows can refuse the rename transiently (PermissionError, WinError
#     5/32) when another process briefly holds the target open (AV scanner,
#     indexer, a concurrent reader): retry a few times with a short backoff.
#   - flush() + os.fsync() before the rename: the new bytes are on disk
#     before anyone can see them.
#   - Directory fsync after the rename is best-effort: Windows cannot open
#     a directory, so it is a no-op there (POSIX durability hardening).
#   - The temp file gets the target's permission bits BEFORE the rename:
#     os.replace swaps inodes, so the target's old permissions do not
#     follow automatically.

_ATOMIC_REPLACE_ATTEMPTS = 5
_ATOMIC_REPLACE_BACKOFF = 0.02  # seconds; doubles per attempt on Windows


def _replace_with_retry(src, dst):
    """os.replace(src, dst) with a short bounded retry for Windows locks."""
    for attempt in range(_ATOMIC_REPLACE_ATTEMPTS):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            # WinError 5/32: another handle briefly holds the target open.
            # Only retried on Windows; elsewhere this is a real error.
            if os.name != "nt" or attempt == _ATOMIC_REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_ATOMIC_REPLACE_BACKOFF * (2 ** attempt))


def _fsync_dir_best_effort(dirpath):
    """Best-effort directory fsync (POSIX only; Windows cannot open dirs)."""
    try:
        fd = os.open(str(dirpath), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def write_config_atomic(path, text, backup=True):
    """Write text (UTF-8) to path atomically; never leave it partial.

    backup=True snapshots the current file to <path>.bak (shutil.copy2)
    BEFORE the risky write. On any failure the temp file is removed and the
    .bak is copied back over the target, so the config is restored to the
    last-known-good state. The .bak is NOT re-rotated during a restore (it
    stays as the last-known-good snapshot). Raises OSError on failure;
    callers decide how to report.
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    bak = Path(str(p) + ".bak") if backup else None
    tmp = None
    try:
        if bak is not None and p.exists():
            shutil.copy2(str(p), str(bak))
        # mkstemp in the target's directory: same filesystem, so the
        # rename below is atomic. Prefix keeps stray temps identifiable.
        fd, tmp = tempfile.mkstemp(dir=str(p.parent),
                                   prefix=p.name + ".", suffix=".tmp")
        # newline=None (default): the same byte translation the old
        # Path.write_text() calls used, so config bytes stay byte-compatible.
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        # Carry the target's permission bits onto the temp file BEFORE the
        # rename (os.replace swaps inodes). New files get the umask-default
        # mode a plain open() would have created.
        try:
            if p.exists():
                mode = stat.S_IMODE(os.stat(str(p)).st_mode)
            else:
                umask = os.umask(0)
                os.umask(umask)
                mode = 0o666 & ~umask
            os.chmod(tmp, mode)
        except OSError:
            pass
        _replace_with_retry(tmp, str(p))
        tmp = None  # consumed by the rename; nothing to clean up
        _fsync_dir_best_effort(p.parent)
    except BaseException:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if bak is not None and bak.exists():
            try:
                # Restore WITHOUT re-rotating: copy2 keeps the .bak in place
                # as the last-known-good snapshot.
                shutil.copy2(str(bak), str(p))
            except OSError:
                pass
        raise


def attach_template(cfg_root, model_key, jinja_path):
    """Attach a Jinja chat template to an LM Studio model's config.

    Writes/updates <cfg_root>/<owner>/<name>.json where owner/name come from
    model_key (e.g. 'local/swiftfly-qwen4-35b-a3b' -> <cfg_root>/local/swiftfly-qwen4-35b-a3b.json).

    The config JSON mirrors LM Studio's working format:
        {"preset": "", "operation": {"fields": []}, "load": {"fields": [
            {...},
            {"key": "llm.load.promptTemplate", "value": {"type": "jinja", "jinjaPromptTemplate": {"template": "..."}}}
        ]}}

    Rules:
        - Read jinja file as UTF-8; normalize CRLF -> LF (LM Studio stores LF).
        - If config exists: load it, REPLACE any existing 'llm.load.promptTemplate' field,
          keep all other fields untouched, write back with indent=2 and ensure_ascii=False.
        - If config does not exist: create the minimal shape above.
        - Create parent dirs as needed.
        - Return the path written.

    Does NOT add customField operation fields (LM Studio creates those itself when
    the wrapper is selected in the UI; the hub pack's model.yaml already defines them).
    """
    # Parse model_key into owner/name
    if '/' in model_key:
        owner, name = model_key.split('/', 1)
    else:
        # Fallback: treat entire key as name under 'local'
        owner, name = 'local', model_key
    
    cfg_path = Path(cfg_root) / owner / f"{name}.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Read jinja template and normalize line endings
    jinja_text = Path(jinja_path).read_text(encoding='utf-8')
    jinja_text = jinja_text.replace('\r\n', '\n')  # CRLF -> LF
    
    # Load existing config or create minimal shape
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError):
            # Corrupt or unreadable: start fresh
            cfg = {"preset": "", "operation": {"fields": []}, "load": {"fields": []}}
    else:
        cfg = {"preset": "", "operation": {"fields": []}, "load": {"fields": []}}
    
    # Ensure the expected structure exists
    cfg.setdefault("preset", "")
    cfg.setdefault("operation", {"fields": []})
    cfg.setdefault("load", {"fields": []})
    if "fields" not in cfg["operation"]:
        cfg["operation"]["fields"] = []
    if "fields" not in cfg["load"]:
        cfg["load"]["fields"] = []
    
    # Build the promptTemplate field
    template_field = {
        "key": "llm.load.promptTemplate",
        "value": {
            "type": "jinja",
            "jinjaPromptTemplate": {"template": jinja_text}
        }
    }
    
    # Replace any existing promptTemplate field, keep others
    fields = cfg["load"]["fields"]
    fields = [f for f in fields if f.get("key") != "llm.load.promptTemplate"]
    fields.append(template_field)
    cfg["load"]["fields"] = fields
    
    # Write back with indent=2 and ensure_ascii=False, atomically:
    # crash-safe temp + os.replace in the same directory, with a .bak
    # snapshot restored if the write fails (config never left partial).
    write_config_atomic(cfg_path, json.dumps(cfg, indent=2, ensure_ascii=False))
    
    return str(cfg_path)


def detach_template(cfg_root, model_key):
    """Remove the llm.load.promptTemplate field attach_template() added.

    Pure inverse of attach_template(): deletes only the installer's field
    from <cfg_root>/<owner>/<name>.json and keeps every other field. Never
    raises and never creates files. Returns True when the field was removed
    and the config rewritten, False when there was nothing to remove
    (config missing/unreadable/corrupt, no promptTemplate field) or the
    rewrite failed. Idempotent: a second call is a safe no-op.
    """
    if '/' in model_key:
        owner, name = model_key.split('/', 1)
    else:
        # Same fallback as attach_template(): entire key under 'local'
        owner, name = 'local', model_key
    cfg_path = Path(cfg_root) / owner / f"{name}.json"
    try:
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        # Missing or corrupt: nothing the installer added remains here.
        return False
    if not isinstance(cfg, dict):
        return False
    try:
        fields = cfg.get("load", {}).get("fields")
    except AttributeError:
        return False
    if not isinstance(fields, list):
        return False
    kept = [f for f in fields
            if not (isinstance(f, dict) and f.get("key") == "llm.load.promptTemplate")]
    if len(kept) == len(fields):
        return False  # field not present: nothing to remove
    cfg["load"]["fields"] = kept
    try:
        write_config_atomic(cfg_path, json.dumps(cfg, indent=2, ensure_ascii=False))
    except OSError:
        return False
    return True


def lookup_wrapper_key(model_key):
    """Find the wrapperModelId for a target modelKey in the caplift registry.

    The registry lives at <LMS_DIR>/hub/models/.lmstudio-caplift.json and is
    written by `caplift wrap`. Returns the wrapper model key (e.g.
    'local/swiftfly-qwen4-35b-a3b') or None if not found / unreadable.
    """
    try:
        data = json.loads(CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    for w in data.get("wrappedModels", []):
        if w.get("modelKey") == model_key:
            wid = w.get("wrapperModelId")
            if wid:
                return wid
    return None


def verify_attachment(cfg_path, jinja_path):
    """Read the wrapper config back from disk and confirm the attach landed.

    Returns (ok, detail). ok is True only when the file parses as JSON,
    contains EXACTLY ONE 'llm.load.promptTemplate' field, and its template
    matches the jinja source (LF-normalized). LM Studio owns this directory
    and can rewrite configs, so a successful write call alone is not proof;
    the read-back is.
    """
    try:
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return False, f"config unreadable/unparseable on read-back ({e})"
    try:
        fields = data.get("load", {}).get("fields", [])
    except AttributeError:
        return False, "config 'load.fields' missing/malformed on read-back"
    pt = [f for f in fields if f.get("key") == "llm.load.promptTemplate"]
    if len(pt) != 1:
        return False, f"expected 1 promptTemplate field on read-back, found {len(pt)}"
    try:
        want = Path(jinja_path).read_text(encoding="utf-8").replace("\r\n", "\n")
        got = pt[0].get("value", {}).get("jinjaPromptTemplate", {}).get("template", "")
    except (OSError, AttributeError) as e:
        return False, f"template comparison failed ({e})"
    if got != want:
        return False, "template content mismatch on read-back (file changed after write?)"
    return True, "llm.load.promptTemplate verified on disk"


def do_attach(model_key, jinja_path):
    """Attach jinja_path to the wrapper for model_key. Returns True on success.

    Never raises: on any failure prints a loud WARNING plus the manual-paste
    fallback and returns False, so an attach problem never fails the install.
    After writing, the config is read back and the promptTemplate field is
    confirmed present before reporting success (post-install verification).
    If verification fails, the pre-attach .bak snapshot written by
    write_config_atomic() is copied back over the config (best effort, the
    .bak is never re-rotated) so the config returns to its last-known-good
    state before the WARNING + manual fallback are reported.
    """
    wrapper_key = lookup_wrapper_key(model_key)
    if not wrapper_key:
        print(f"[attach] WARNING: no wrapper found for {model_key} in the caplift registry")
        print(f"[attach]          manual fallback: paste {jinja_path} into the wrapper's Prompt Template")
        return False
    out = None
    try:
        out = attach_template(CFG_ROOT, wrapper_key, jinja_path)
        ok, detail = verify_attachment(out, jinja_path)
    except Exception as e:  # noqa: BLE001 - attach must never fail the install
        ok, detail = False, f"attach failed ({e})"
        # NOTE: out keeps the config path when attach_template succeeded and
        # verify_attachment raised, so the restore below can still run. When
        # attach_template itself raised, out stays None and no restore runs
        # (write_config_atomic already restored the config on its own failure).
    if ok:
        print(f"[attach] OK: {detail} -> {out}")
        return True
    # Verification failed: restore the config from the .bak snapshot
    # write_config_atomic() took before the attach write (copy .bak -> config,
    # NEVER re-rotating the .bak) so the config is back at its last-known-good
    # state. Best effort: no .bak (first-ever attach) or a failed copy simply
    # leaves the config as written; nothing here may raise.
    if out is not None:
        cfg_path = Path(out)
        bak = Path(str(cfg_path) + ".bak")
        if bak.exists():
            try:
                shutil.copy2(str(bak), str(cfg_path))
                print(f"[attach] restored {out} from {bak.name} "
                      f"to last-known-good state")
            except OSError:
                print(f"[attach] WARNING: restore from {bak.name} failed "
                      f"({cfg_path}); the config stays as written")
    print(f"[attach] WARNING: {detail}")
    print(f"[attach]          manual fallback: paste {jinja_path} into the wrapper's Prompt Template")
    return False


def run_attach(target_model_key, jdst, jurl, no_attach):
    """Attach step used by main(). Returns attach_ok: True/False, or None if skipped."""
    if no_attach:
        print("[attach] skipped (--no-attach)")
        return None
    if not Path(jdst).exists():
        print("[attach] WARNING: jinja file not available; cannot attach")
        print(f"[attach]          manual fallback: download and paste {jurl}")
        return False
    return do_attach(target_model_key, jdst)


def print_done_banner(jdst, attach_ok, no_attach):
    """Print the final DONE steps, reflecting whether the template was attached."""
    print("\n" + "=" * 60)
    print(" DONE - final steps:")
    print("  1. Restart LM Studio and select the local/... wrapper in the model picker.")
    if no_attach:
        print("  2. In the wrapper's settings, set Prompt Template to Manual Jinja and paste")
        print(f"     the raw file: {jdst}")
        print("     (use the file directly - do not copy from a web viewer,")
        print("      it HTML-escapes think tags)")
    elif attach_ok:
        print("  2. The chat template was attached automatically - no manual paste needed.")
        print("     (If inference still looks wrong, you can paste manually from:")
        print(f"      {jdst})")
    else:
        print("  2. WARNING: automatic template attach did not complete. Set Prompt Template")
        print("     to Manual Jinja and paste the raw file:")
        print(f"     {jdst}")
        print("     (use the file directly - do not copy from a web viewer,")
        print("      it HTML-escapes think tags)")
    print("  3. The Effort / Thinking / Preserve controls appear in the options panel.")
    print("=" * 60)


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


def _config_path_for(cfg_root, model_key):
    """Mirror attach_template()'s owner/name config-path resolution."""
    if '/' in model_key:
        owner, name = model_key.split('/', 1)
    else:
        owner, name = 'local', model_key
    return Path(cfg_root) / owner / f"{name}.json"


def _download_jinja_text(fam, token=None):
    """Re-download a family's raw jinja template. Returns (text|None, err|None).

    Used by --verify: the check compares the attached template against a
    FRESH download, not a possibly-stale local copy.
    """
    jurl = f"https://huggingface.co/{fam['hf_repo']}/resolve/main/chat_template.jinja"
    try:
        return http_get(jurl, token=token, as_bytes=False), None
    except Exception as e:  # noqa: BLE001 - verify degrades, never crashes
        return None, f"{jurl} ({e})"


def _check_attached_against(cfg_path, jinja_text):
    """verify_attachment() against an in-memory jinja string."""
    if not Path(cfg_path).exists():
        return False, f"config file not found: {cfg_path} (never attached?)"
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".jinja", delete=False,
                                         encoding="utf-8", newline="") as fh:
            fh.write(jinja_text)
            tmp = fh.name
        return verify_attachment(cfg_path, tmp)
    finally:
        if tmp:
            Path(tmp).unlink(missing_ok=True)


def _jinja_cache_get(cache, fam_key, token):
    """Fetch a family's jinja once per run_verify/cache; returns (text|None, err|None)."""
    if cache is not None and fam_key in cache:
        return cache[fam_key]
    res = _download_jinja_text(FAMILIES[fam_key], token=token)
    if cache is not None:
        cache[fam_key] = res
    return res


def _verify_status_from_detail(detail):
    """Map a verify detail string to one JSON status word.

    The words are: "missing" (config file not found), "corrupt" (config
    unreadable/unparseable/malformed) and "tampered" (template content
    mismatch or wrong field count). Anything else maps to "tampered".
    """
    d = detail or ""
    if d.startswith("config file not found"):
        return "missing"
    if ("unreadable" in d or "unparseable" in d or "malformed" in d
            or "comparison failed" in d):
        return "corrupt"
    return "tampered"


def verify_one_wrapper(entry, token=None, cache=None, record=None):
    """Read-back verify ONE caplift registry entry. Returns True when OK.

    Prints '[verify] OK ...' or a loud '[verify] WARNING ...' with the
    manual-paste steps. NEVER writes to LM Studio's config: the only write
    is caching the re-downloaded jinja into CAPLIFT_DIR so the manual-paste
    fallback has a file to point at. The cache dict (family key -> download
    result) is shared across wrappers so each family's jinja downloads once
    per run. When `record` is a list, one dict is appended per call with
    the per-wrapper result for the --json envelope (model_key, wrapper,
    status, ok, detail); the text output is unchanged either way.
    """
    wrapper_key = entry.get("wrapperModelId", "")
    model_key = entry.get("modelKey", "?")
    if not wrapper_key:
        if record is not None:
            record.append({"model_key": model_key, "wrapper": "",
                           "status": "missing", "ok": False,
                           "detail": "registry entry has no wrapperModelId"})
        print(f"[verify] WARNING: {model_key}: registry entry has no wrapperModelId")
        return False
    cfg_path = _config_path_for(CFG_ROOT, wrapper_key)
    # Family detection: single match -> that family; ambiguous/none -> try
    # every family's jinja and accept an exact match against any of them.
    probe = {"displayName": wrapper_key, "path": entry.get("targetDir", ""),
             "publisher": entry.get("baseModelId", "")}
    fam_keys = [k for k, f in FAMILIES.items() if matches_family(probe, f)]
    if not fam_keys:
        fam_keys = list(FAMILIES)
    best = None  # (ok, detail, jinja_text|None, fam_key|None)
    for k in fam_keys:
        text, err = _jinja_cache_get(cache, k, token)
        if text is None:
            continue
        ok, detail = _check_attached_against(cfg_path, text)
        if ok:
            best = (True, detail, text, k)
            break
        best = best or (ok, detail, text, k)
    if best is None:
        # No jinja could be downloaded: check field presence only.
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            fields = data.get("load", {}).get("fields", [])
            n = len([f for f in fields if f.get("key") == "llm.load.promptTemplate"])
        except (OSError, json.JSONDecodeError, AttributeError) as e:
            if record is not None:
                record.append({"model_key": model_key, "wrapper": wrapper_key,
                               "status": "corrupt", "ok": False,
                               "detail": f"config unreadable ({e})"})
            print(f"[verify] WARNING: {model_key}: config unreadable ({e})")
            print("[verify]        manual fallback: re-run the installer, or set Prompt")
            print("[verify]        Template to Manual Jinja and paste the raw jinja from:")
            for f in FAMILIES.values():
                print(f"[verify]        https://huggingface.co/{f['hf_repo']}/resolve/main/chat_template.jinja")
            return False
        if n == 1:
            if record is not None:
                record.append({"model_key": model_key, "wrapper": wrapper_key,
                               "status": "offline", "ok": True,
                               "detail": "promptTemplate attached; content not compared (jinja offline)"})
            print(f"[verify] WARNING: {model_key}: promptTemplate attached, but the jinja")
            print("[verify]        could not be re-downloaded; content NOT compared.")
            print("[verify]        manual fallback if inference looks wrong: set Prompt")
            print("[verify]        Template to Manual Jinja and paste the raw file.")
            return True  # attached; comparison impossible -> not a failure
        if record is not None:
            record.append({"model_key": model_key, "wrapper": wrapper_key,
                           "status": "offline", "ok": False,
                           "detail": f"{n} promptTemplate field(s) (expected 1); jinja could not be re-downloaded"})
        print(f"[verify] WARNING: {model_key}: {n} promptTemplate field(s) "
              f"(expected 1); jinja could not be re-downloaded")
        print("[verify]        manual fallback: re-run the installer, or set Prompt")
        print("[verify]        Template to Manual Jinja and paste the raw jinja from:")
        for f in FAMILIES.values():
            print(f"[verify]        https://huggingface.co/{f['hf_repo']}/resolve/main/chat_template.jinja")
        return False
    ok, detail, text, fam_key = best
    if ok:
        if record is not None:
            record.append({"model_key": model_key, "wrapper": wrapper_key,
                           "status": "ok", "ok": True, "detail": detail})
        print(f"[verify] OK: {model_key}: {detail} (wrapper {wrapper_key}, "
              f"family {fam_key})")
        return True
    # Loud WARNING + manual-paste steps; cache the jinja for the paste.
    jdst = None
    if text is not None and fam_key:
        try:
            CAPLIFT_DIR.mkdir(parents=True, exist_ok=True)
            jdst = CAPLIFT_DIR / f"chat_template-{FAMILIES[fam_key]['pack_subdir']}.jinja"
            jdst.write_text(text, encoding="utf-8")
        except OSError:
            jdst = None
    if record is not None:
        record.append({"model_key": model_key, "wrapper": wrapper_key,
                       "status": _verify_status_from_detail(detail),
                       "ok": False, "detail": detail})
    print(f"[verify] WARNING: {model_key}: {detail} (wrapper {wrapper_key})")
    print("[verify]        manual fallback: in LM Studio open the wrapper's settings,")
    print("[verify]        set Prompt Template to Manual Jinja and paste the raw file:")
    if jdst:
        print(f"[verify]        {jdst}")
        print("[verify]        (use the file directly - do not copy from a web viewer,")
        print("[verify]         it HTML-escapes think tags)")
    else:
        for f in FAMILIES.values():
            print(f"[verify]        https://huggingface.co/{f['hf_repo']}/resolve/main/chat_template.jinja")
    return False


def fix_one_wrapper(entry, token=None, cache=None, record=None):
    """Repair ONE failed wrapper: re-attach the template, then re-verify.

    Uses the idempotent attach_template() (replaces any existing
    llm.load.promptTemplate field, keeps every other field) and the same
    family detection as verify_one_wrapper. Returns True when the wrapper
    verifies after the repair. Never raises: an unfixable wrapper is
    reported as still-broken, not a crash. When `record` is a list, one
    dict is appended per call with the repair outcome for the --json
    envelope (model_key, wrapper, ok, detail); text output is unchanged.
    """
    wrapper_key = entry.get("wrapperModelId", "")
    model_key = entry.get("modelKey", "?")
    if not wrapper_key:
        if record is not None:
            record.append({"model_key": model_key, "wrapper": "", "ok": False,
                           "detail": "registry entry has no wrapperModelId"})
        print(f"[verify] WARNING: {model_key}: registry entry has no wrapperModelId")
        return False
    probe = {"displayName": wrapper_key, "path": entry.get("targetDir", ""),
             "publisher": entry.get("baseModelId", "")}
    fam_keys = [k for k, f in FAMILIES.items() if matches_family(probe, f)]
    if not fam_keys:
        fam_keys = list(FAMILIES)
    cfg_path = _config_path_for(CFG_ROOT, wrapper_key)
    # Try each candidate family: attach its jinja, then re-verify against
    # it. Stop at the first family that verifies (exact content match).
    any_dl = False
    for k in fam_keys:
        text, err = _jinja_cache_get(cache, k, token)
        if text is None:
            continue
        any_dl = True
        try:
            CAPLIFT_DIR.mkdir(parents=True, exist_ok=True)
            jdst = CAPLIFT_DIR / f"chat_template-{FAMILIES[k]['pack_subdir']}.jinja"
            jdst.write_text(text, encoding="utf-8")
            attach_template(CFG_ROOT, wrapper_key, jdst)
        except Exception as e:  # noqa: BLE001 - repair must never crash the run
            if record is not None:
                record.append({"model_key": model_key, "wrapper": wrapper_key,
                               "ok": False, "detail": f"repair failed ({e})"})
            print(f"[fix] WARNING: {model_key}: repair failed ({e}); manual "
                  f"fallback: paste the jinja into the wrapper's Prompt Template")
            return False
        ok, detail = _check_attached_against(cfg_path, text)
        if ok:
            if record is not None:
                record.append({"model_key": model_key, "wrapper": wrapper_key,
                               "ok": True,
                               "detail": f"re-attached and re-verified (family {k})"})
            print(f"[fix] OK: {model_key}: re-attached and re-verified "
                  f"(family {k})")
            return True
    if not any_dl:
        if record is not None:
            record.append({"model_key": model_key, "wrapper": wrapper_key,
                           "ok": False,
                           "detail": "no jinja could be re-downloaded"})
        print(f"[fix] WARNING: {model_key}: still broken - no jinja could be "
              f"re-downloaded; retry when online, or paste the jinja manually "
              f"into the wrapper's Prompt Template")
    else:
        if record is not None:
            record.append({"model_key": model_key, "wrapper": wrapper_key,
                           "ok": False,
                           "detail": "still broken after re-attach"})
        print(f"[fix] WARNING: {model_key}: still broken after re-attach (no "
              f"candidate family verified); manual fallback: paste the jinja "
              f"into the wrapper's Prompt Template")
    return False


def run_verify(model_key=None, env_file=None, fix=False, json_mode=False):
    """Verify-only mode: check existing wrappers' configs, install nothing.

    With fix=True, wrappers that fail verification are re-attached (repair
    mode) and re-verified; a fixed/still-broken summary is printed.
    Returns 0 when every checked wrapper verified, 1 otherwise.

    json_mode=True prints exactly one JSON document on stdout (every other
    line goes to stderr) and keeps the same return code. The envelope
    shape is documented at json_emit(). Default False keeps the text
    output byte-identical.
    """
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    real_stdout = sys.stdout
    if json_mode:
        sys.stdout = sys.stderr  # JSON mode: every prose line goes to stderr
    payload = {"entries": [], "fix_entries": [], "error": None}
    try:
        rc = _verify_pass(model_key, env_file, fix, payload)
    except SystemExit as e:  # only reachable in JSON mode (env-file errors)
        if not json_mode:
            raise
        payload["error"] = {"message": e.code if isinstance(e.code, str)
                            else "verify could not start"}
        rc = 1
    finally:
        sys.stdout = real_stdout
    if json_mode:
        entries = payload["entries"]
        if fix:
            # One final record per wrapper: pass-1 survivors stay as they
            # are; every pass-1 failure is replaced by its repair outcome
            # (fix records arrive in the same order as the failed wrappers).
            final = []
            fi = 0
            for e in entries:
                if e.get("ok"):
                    final.append({"model_key": e.get("model_key"),
                                  "wrapper": e.get("wrapper"), "ok": True,
                                  "repaired": False, "detail": e.get("detail")})
                else:
                    fr = payload["fix_entries"][fi] if fi < len(payload["fix_entries"]) else None
                    fi += 1
                    final.append({"model_key": (fr or e).get("model_key"),
                                  "wrapper": (fr or e).get("wrapper"),
                                  "ok": bool(fr.get("ok")) if fr else False,
                                  "repaired": True,
                                  "detail": fr.get("detail") if fr
                                  else "no repair record"})
            fixed = sum(1 for fr in payload["fix_entries"] if fr.get("ok"))
            still = len(payload["fix_entries"]) - fixed
            data = {"checked": len(final), "fixed": fixed,
                    "still_broken": still, "entries": final}
        else:
            counts = {"ok": 0, "tampered": 0, "missing": 0,
                      "offline": 0, "corrupt": 0}
            for e in entries:
                s = e.get("status", "tampered")
                counts[s] = counts.get(s, 0) + 1
            data = {"checked": len(entries), "counts": counts,
                    "entries": entries}
        json_emit("fix" if fix else "verify", rc == 0, data, payload["error"])
    return rc


def _verify_pass(model_key, env_file, fix, payload):
    """The verify/fix pass itself. Returns the exit code (0 or 1).

    `payload` (a dict) collects the --json data: payload["entries"] gets
    one record per wrapper and payload["error"] an error message when the
    run cannot complete. Text mode never reads payload, so its output is
    unchanged. See run_verify() for the contract.
    """
    try:
        reg = json.loads(CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        payload["error"] = {"message": f"caplift registry not found/unreadable: {CAPLIFT_REGISTRY}"}
        print(f"[verify] WARNING: caplift registry not found/unreadable: {CAPLIFT_REGISTRY}")
        print("[verify]        nothing to verify (no wrappers tracked?). Run the installer first.")
        return 1
    entries = reg.get("wrappedModels", [])
    if model_key:
        entries = [w for w in entries if w.get("modelKey") == model_key]
        if not entries:
            payload["error"] = {"message": f"--model-key {model_key} not in the caplift registry"}
            print(f"[verify] WARNING: --model-key {model_key} not in the caplift registry")
            return 1
    if not entries:
        print("[verify] no wrapped models in the caplift registry; nothing to verify.")
        return 0
    token = None
    if env_file or os.environ.get("HF_TOKEN"):
        import argparse as _ap
        token = load_token(_ap.Namespace(env_file=env_file))
    mode = ("config read-back + repair (re-attach failed wrappers)"
            if fix else "config read-back, no installs")
    print(f"[verify] checking {len(entries)} wrapped model(s) ({mode})")
    cache = {}
    rec = payload["entries"]  # structured results for the --json envelope
    # Pass 1: verify every wrapper (verify-only semantics, read-only).
    oks = [verify_one_wrapper(w, token=token, cache=cache, record=rec)
           for w in entries]
    n_ok = sum(1 for o in oks if o)
    if not fix:
        print(f"\n[verify] {n_ok}/{len(oks)} wrapper(s) verified")
        return 0 if n_ok == len(oks) else 1
    # Pass 2 (repair): re-attach the template to every wrapper that failed
    # pass 1, then re-verify it (cache is warm: no extra downloads).
    failed = [w for w, o in zip(entries, oks) if not o]
    n_fixed = 0
    frec = payload["fix_entries"]  # repair outcomes, same order as `failed`
    for w in failed:
        if fix_one_wrapper(w, token=token, cache=cache, record=frec):
            n_fixed += 1
    still = len(failed) - n_fixed
    print(f"\n[verify] {n_ok + n_fixed}/{len(oks)} wrapper(s) verified "
          f"after repair")
    print(f"[fix] summary: {n_fixed} fixed, {still} still broken")
    return 0 if still == 0 else 1


def _prompttemplate_present(cfg_path):
    """True when the config file parses and still has a promptTemplate field."""
    try:
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        fields = data.get("load", {}).get("fields", [])
    except (OSError, json.JSONDecodeError, AttributeError):
        return False
    if not isinstance(fields, list):
        return False
    return any(isinstance(f, dict) and f.get("key") == "llm.load.promptTemplate"
               for f in fields)


def _registry_remove(model_keys):
    """Drop registry entries whose modelKey is in model_keys.

    Returns (removed_count, error|None). Never raises; preserves every
    other top-level registry key. A missing registry counts as removed=0
    with no error (nothing tracked = nothing to clean).
    """
    try:
        reg = json.loads(CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0, None
    except (OSError, json.JSONDecodeError) as e:
        return 0, f"registry unreadable ({e})"
    if not isinstance(reg, dict):
        return 0, "registry is not a JSON object"
    entries = reg.get("wrappedModels", [])
    if not isinstance(entries, list):
        return 0, "registry wrappedModels is not a list"
    keys = set(model_keys)
    kept = [w for w in entries if w.get("modelKey") not in keys]
    removed = len(entries) - len(kept)
    if removed:
        reg["wrappedModels"] = kept
        try:
            write_config_atomic(CAPLIFT_REGISTRY,
                                json.dumps(reg, indent=2, ensure_ascii=False))
        except OSError as e:
            return 0, f"could not rewrite registry ({e})"
    return removed, None


def run_uninstall(model_key=None, assume_yes=False):
    """Uninstall mode: remove the attached templates, install nothing.

    Detaches the llm.load.promptTemplate field the installer added from
    each wrapper's LM Studio config (detach_template(): other fields kept)
    and cleans the uninstalled wrappers' entries from the caplift registry.
    With model_key=None every tracked wrapper is uninstalled (asks for
    confirmation on a TTY unless assume_yes; proceeds non-interactively so
    scripts work). Idempotent: uninstalling an already-uninstalled wrapper
    is a safe no-op. Missing/corrupt configs and missing registry entries
    never crash the run. Returns 0 on success, 1 on failure.
    """
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        reg = json.loads(CAPLIFT_REGISTRY.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"[uninstall] no caplift registry at {CAPLIFT_REGISTRY}; "
              "nothing tracked, nothing to uninstall.")
        return 0
    except (OSError, json.JSONDecodeError):
        print(f"[uninstall] WARNING: caplift registry unreadable/corrupt: "
              f"{CAPLIFT_REGISTRY}")
        print("[uninstall]        cannot enumerate wrappers to uninstall; "
              "fix the registry and re-run.")
        return 1
    if not isinstance(reg, dict):
        print("[uninstall] WARNING: caplift registry is not a JSON object; "
              "cannot enumerate wrappers to uninstall.")
        return 1
    entries = reg.get("wrappedModels", [])
    if not isinstance(entries, list):
        print("[uninstall] WARNING: caplift registry wrappedModels is not a "
              "list; cannot enumerate wrappers to uninstall.")
        return 1
    if model_key:
        entries = [w for w in entries if w.get("modelKey") == model_key]
        if not entries:
            print(f"[uninstall] nothing tracked for --model-key {model_key} "
                  "(already uninstalled or never wrapped); nothing to do.")
            return 0
    if not entries:
        print("[uninstall] no wrapped models in the caplift registry; "
              "nothing to uninstall.")
        return 0
    if not assume_yes and model_key is None and sys.stdin and sys.stdin.isatty():
        print(f"\nAbout to uninstall {len(entries)} wrapper(s):")
        for w in entries:
            print(f"  - {w.get('modelKey', '?')} "
                  f"(wrapper {w.get('wrapperModelId', '?')})")
        try:
            answer = input("proceed? [y/N]: ").strip().lower()
        except (EOFError, OSError):
            answer = "n"
        if answer != "y":
            print("[uninstall] cancelled; nothing done.")
            return 0
    n_removed = n_clean = n_failed = 0
    done_keys = []
    for w in entries:
        mk = w.get("modelKey", "?")
        wk = w.get("wrapperModelId", "")
        done_keys.append(mk)
        try:
            if not wk:
                print(f"[uninstall] WARNING: {mk}: registry entry has no "
                      "wrapperModelId; nothing to detach "
                      "(registry entry will still be removed)")
                n_clean += 1
                continue
            cfg_path = _config_path_for(CFG_ROOT, wk)
            removed = detach_template(CFG_ROOT, wk)
            if _prompttemplate_present(cfg_path):
                print(f"[uninstall] WARNING: {mk}: llm.load.promptTemplate "
                      f"still present in {cfg_path} after detach (write "
                      "failed?)")
                n_failed += 1
                continue
            if removed:
                print(f"[uninstall] OK: {mk}: removed "
                      "llm.load.promptTemplate from "
                      f"{cfg_path} (other fields untouched)")
                n_removed += 1
            elif cfg_path.exists():
                print(f"[uninstall] OK: {mk}: no template attached "
                      f"({cfg_path} has no llm.load.promptTemplate field); "
                      "nothing to remove")
                n_clean += 1
            else:
                print(f"[uninstall] OK: {mk}: no template attached "
                      f"({cfg_path} missing); nothing to remove")
                n_clean += 1
        except Exception as e:  # noqa: BLE001 - uninstall must never crash
            print(f"[uninstall] WARNING: {mk}: uninstall failed ({e})")
            n_failed += 1
    removed, err = _registry_remove(done_keys)
    if err:
        print(f"[uninstall] WARNING: {err}; registry entries were NOT "
              "removed (re-run after fixing the registry)")
        n_failed += 1
    else:
        print(f"[uninstall] registry: removed {removed} entr(ies) for the "
              "uninstalled wrapper(s)")
    print(f"\n[uninstall] summary: {n_removed} detached, {n_clean} already "
          f"clean, {n_failed} failed")
    return 0 if n_failed == 0 else 1


def _print_dry_run_plan(fam, target, tracked, jurl, jdst, no_wrap,
                        no_attach, update_packs, force_wrap):
    """Print the exact plan a real install would follow for this family.

    Round 52: --dry-run is a plan-resolution mode, not a fixed banner.
    Every fact printed here comes from the same resolvers the real run
    uses (_missing_pack_files for the pack downloads, the shared jurl/jdst
    for the template file, the caplift listings for the wrap decision,
    lookup_wrapper_key + _config_path_for for the attach target), so the
    plan cannot drift from the execution. This function prints only: no
    downloads, no writes, no subprocess calls. Every line carries the
    '[dry-run]' marker so tooling can tell plan lines from run lines.
    """
    print("\n[dry-run] plan - preview only; nothing is downloaded or written:")
    step = 0

    # 1. Pack downloads: the same missing-file rule ensure_packs() uses.
    step += 1
    missing = _missing_pack_files(fam, update_packs)
    dst = _pack_dir(fam)
    if missing:
        print(f"[dry-run] {step}. download {len(missing)} pack file(s) "
              f"into {dst}:")
        for f in missing:
            print(f"[dry-run]      {f}  <-  {_pack_url(fam, f)}")
    else:
        print(f"[dry-run] {step}. packs: nothing missing in {dst}; "
              "no downloads")

    # 2. Jinja template download + cache write (same URL/path as the run).
    step += 1
    print(f"[dry-run] {step}. write {jdst}  <-  {jurl}")

    # 3. Wrap decision: the registry lookup and the tracked list are the
    #    same sources the real wrap step consults.
    step += 1
    wrapper_key = None
    already = False
    if target is not None:
        wrapper_key = lookup_wrapper_key(target["modelKey"])
        already = any(w.get("modelKey") == target["modelKey"]
                      for w in tracked)
    if no_wrap:
        print(f"[dry-run] {step}. wrap: skipped (--no-wrap)")
    elif target is None:
        print(f"[dry-run] {step}. wrap: a real run would stop here - no "
              f"matching model found for {fam['label']} (exit 1); pass "
              "--model-key or --no-wrap")
    elif already:
        print(f"[dry-run] {step}. wrap: skipped - already wrapped"
              + (f" as {wrapper_key}" if wrapper_key else "")
              + "; a real run leaves it untouched")
    else:
        cmd = f"caplift wrap {target['modelKey']} --base-model-id {fam['hub']}"
        if force_wrap:
            cmd += " --force"
        print(f"[dry-run] {step}. wrap: would run: {cmd}, then verify "
              "the wrapper")

    # 4. Attach: the config path comes from the same resolution
    #    attach_template() applies (_config_path_for mirrors it).
    step += 1
    if no_wrap:
        print(f"[dry-run] {step}. attach: skipped (--no-wrap: nothing "
              "wrapped to attach to)")
    elif no_attach:
        print(f"[dry-run] {step}. attach: skipped (--no-attach)")
    elif target is None:
        print(f"[dry-run] {step}. attach: not reached (the wrap step "
              "fails first)")
    elif wrapper_key:
        cfg = _config_path_for(CFG_ROOT, wrapper_key)
        print(f"[dry-run] {step}. attach: would write the jinja template "
              f"into {cfg}")
        print(f"[dry-run]      (wrapper {wrapper_key} for model "
              f"{target['modelKey']})")
    elif already:
        print(f"[dry-run] {step}. attach: a real run would warn - no "
              f"wrapper for {target['modelKey']} in the caplift registry "
              "(manual paste fallback)")
    else:
        print(f"[dry-run] {step}. attach: the wrapper key is resolved "
              "from the caplift registry after wrap; the template would "
              f"then be attached to the wrapper for {target['modelKey']}")

    print("[dry-run] end of plan - no files were written, nothing was "
          "downloaded.")


def run_install(family=None, model_key=None, dry_run=False, no_wrap=False,
                no_attach=False, update_packs=False, force_wrap=False,
                env_file=None, batch=None, all_families=False, verbose=True,
                json_mode=False):
    """Run the full install. Returns 0 on success, non-zero on failure/quit.

    Shared by the CLI (main) and the TUI (tui.py). When `family`/`model_key`
    are None the corresponding menu is shown (only possible interactively).
    `verbose=False` suppresses the banner (the TUI draws its own).
    `batch` (comma-separated model keys) or `all_families=True` delegate to
    run_batch(): multiple packs installed in one run with progress tracking.
    `json_mode=True` is passed through to run_batch() for the batch paths;
    a plain (non-batch) install has no JSON mode and fails loudly instead.
    """
    ap = argparse.ArgumentParser(description="Install ponzles CapLift packs + wrap a GGUF")
    ap.add_argument("--family", choices=list(FAMILIES), help="skip the family menu")
    ap.add_argument("--model-key", help="skip the model menu (caplift modelKey)")
    ap.add_argument("--batch", metavar="KEYS",
                    help="batch install: comma-separated caplift model keys, "
                         "installed one after another in a single run with "
                         "per-item progress and an ok/failed summary "
                         "(family auto-resolved per key; pin with --family)")
    ap.add_argument("--all-families", action="store_true",
                    help="install every candidate model of every known family "
                         "in one run (batch mode)")
    ap.add_argument("--dry-run", action="store_true", help="preview only; no writes")
    ap.add_argument("--no-wrap", action="store_true", help="install packs + jinja, do not wrap")
    ap.add_argument("--no-attach", action="store_true",
                    help="do not attach the jinja template to the wrapper's LM Studio config")
    ap.add_argument("--update-packs", action="store_true", help="replace existing hub pack files")
    ap.add_argument("--force-wrap", action="store_true", help="re-wrap even if already wrapped")
    ap.add_argument("--env-file", default=None, help="file with HF_TOKEN=... for private repo downloads")
    args = ap.parse_args([])
    args.family = family
    args.model_key = model_key
    args.dry_run = dry_run
    args.no_wrap = no_wrap
    args.no_attach = no_attach
    args.update_packs = update_packs
    args.force_wrap = force_wrap
    args.env_file = env_file

    # Batch mode: hand the whole run to run_batch() (progress + summary).
    if batch is not None or all_families:
        if model_key:
            msg = "--model-key cannot be combined with --batch/--all-families"
            if json_mode:
                json_emit("batch", False,
                          {"total": 0, "ok": 0, "failed": 0, "items": []},
                          {"message": msg})
                return 1
            print(f"ERROR: {msg}")
            return 1
        return run_batch(model_keys=batch, family=family, dry_run=dry_run,
                         no_wrap=no_wrap, no_attach=no_attach,
                         update_packs=update_packs, force_wrap=force_wrap,
                         env_file=env_file, all_families=all_families,
                         json_mode=json_mode)

    if json_mode:
        # --json covers the verify/fix/check-updates/batch modes; a plain
        # install has no JSON envelope. main() rejects this combination
        # earlier; the guard keeps direct callers from failing silently.
        print("ERROR: --json needs --verify, --fix, --check-updates, --batch "
              "or --all-families (plain install has no JSON mode)",
              file=sys.stderr)
        return 2

    # Fix stdout/stderr encoding so non-ASCII model paths / caplift output
    # (CJK, etc.) never crash on a redirected pipe under a legacy code page.
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    if verbose:
        print("=" * 60)
        print(" ponzles chat-template packs - CapLift installer")
        print("=" * 60)

    if not LMS_DIR.exists():
        print(f"ERROR: LM Studio directory not found: {LMS_DIR}")
        return 1
    lms = find_lms()
    if not lms:
        print("ERROR: lms.exe not found (LM Studio CLI). Install LM Studio first.")
        return 1
    print(f"[lms] {lms}")
    token = load_token(args)

    if args.family:
        if args.family not in FAMILIES:
            print(f"ERROR: unknown family {args.family!r}; valid: {', '.join(FAMILIES)}")
            return 1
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
                print("ERROR: no input for family menu; use --family 1 or --family 2")
                return 1
            if c.lower() == "q":
                print("nothing done.")
                return 0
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
                # Guard against cross-family pairing: a tracked model from the
                # other family must not be wrapped with this family's pack.
                if not matches_family({"displayName": t.get("wrapperModelId", ""),
                                       "path": t.get("targetDir", ""),
                                       "publisher": t.get("baseModelId", "")}, fam):
                    other = "2" if fam is FAMILIES["1"] else "1"
                    print(f"ERROR: model {args.model_key} does not belong to family "
                          f"{fam['label']}; re-run with --family {other}")
                    return 1
                target = {"modelKey": t.get("modelKey", ""), "displayName": t.get("wrapperModelId", "?"),
                          "publisher": "(already wrapped)", "path": t.get("targetDir", "")}
            else:
                if args.dry_run and caplift is None:
                    print("[note] caplift not installed; cannot verify --model-key "
                          "(install it or run without --dry-run)")
                    return 1
                print(f"ERROR: --model-key {args.model_key} not among family candidates")
                return 1
    elif cands:
        print(f"\nFound {len(cands)} matching model(s):")
        shown = list(cands)
        for i, m in enumerate(shown, 1):
            print(f"  {i}) {m.get('displayName')} - {m.get('publisher')} ({m.get('paramsString')})")
            print(f"     {m.get('path')}")
        # Offer already-wrapped family models too, so re-runs can hit the
        # "already wrapped - skipping" path instead of a dead end.
        wrapped_fam = [w for w in tracked
                       if matches_family({"displayName": w.get("wrapperModelId", ""),
                                          "path": w.get("targetDir", ""),
                                          "publisher": w.get("baseModelId", "")}, fam)]
        for w in wrapped_fam:
            shown.append({"modelKey": w.get("modelKey", ""), "displayName": w.get("wrapperModelId", "?"),
                          "publisher": "(already wrapped)", "path": w.get("targetDir", "")})
            print(f"  {len(shown)}) {w.get('wrapperModelId', '?')} (already wrapped - {w.get('modelKey', '?')})")
        while True:
            try:
                c = input("\nWrap which model [number, q to quit]: ").strip()
            except (EOFError, OSError):
                print("\n[menu] no input available (non-interactive); use --model-key or --dry-run.")
                return 1
            if c.lower() == "q":
                print("nothing done.")
                return 0
            if c.isdigit() and 1 <= int(c) <= len(shown):
                target = shown[int(c) - 1]
                break

    print(f"\n[source] {fam['hub']}  ({fam['hf_repo']})")
    if target:
        print(f"[target] {target.get('displayName')} ({target.get('modelKey')})")

    # The jinja download URL and cache path are resolved once and shared
    # by the real run and the dry-run plan, so a preview cannot drift
    # from the execution (round 52).
    jurl = f"https://huggingface.co/{fam['hf_repo']}/resolve/main/chat_template.jinja"
    jdst = CAPLIFT_DIR / f"chat_template-{fam['pack_subdir']}.jinja"

    if args.dry_run:
        # Plan-resolution mode: print the exact ordered plan (downloads,
        # writes, wrap, attach, skips) resolved by the same code the real
        # run uses, then stop. Nothing is downloaded or written.
        _print_dry_run_plan(fam, target, tracked, jurl, jdst,
                            no_wrap=args.no_wrap,
                            no_attach=args.no_attach,
                            update_packs=args.update_packs,
                            force_wrap=args.force_wrap)
        return 0

    ensure_packs(fam, token, update=args.update_packs)

    CAPLIFT_DIR.mkdir(parents=True, exist_ok=True)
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

    if args.no_wrap:
        print("\n[no-wrap] packs + jinja installed; wrap skipped.")
        return 0
    if not target:
        # No model matched the family (and --no-wrap was NOT passed): this is
        # a no-op the user did not ask for. Fail loudly instead of reporting
        # a success-looking completion with nothing wrapped.
        print(f"\n[wrap] ERROR: no matching model found for {fam['label']}.")
        print("[wrap]       Download a compatible GGUF in LM Studio, or pass --model-key.")
        return 1

    already = [w for w in caplift_json(caplift, lms).get("wrappedModels", [])
               if w.get("modelKey") == target["modelKey"]]
    if already and not args.force_wrap:
        print(f"\n[wrap] already wrapped as {already[0]['wrapperModelId']} - leaving it untouched.")
        print("[wrap] (use --force-wrap to rebuild it)")
        # Re-runs still (re)attach the template: it is idempotent and repairs
        # the manual-paste trap for users who skipped it the first time.
        attach_ok = run_attach(target["modelKey"], jdst, jurl, args.no_attach)
        print_done_banner(jdst, attach_ok, args.no_attach)
        return 0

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
        print("ERROR: caplift wrap timed out"); return 1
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
                        print("ERROR: caplift wrap timed out"); return 1
                    print(r.stdout)
                else:
                    print("[wrap] leaving it untouched; re-run with --force-wrap to rebuild.")
                    return 2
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
                    print("ERROR: caplift wrap timed out"); return 1
                print(r.stdout)
            else:
                print("[wrap] not retrying with --force (it would replace existing files).")
        if r.returncode != 0:
            print("ERROR: wrap failed (see output above)")
            return 1
    verify_wrapper(target["modelKey"])

    # Attach the downloaded jinja template to the wrapper we just created/verified.
    attach_ok = run_attach(target["modelKey"], jdst, jurl, args.no_attach)
    print_done_banner(jdst, attach_ok, args.no_attach)
    return 0


def parse_batch_keys(spec):
    """Split a --batch value into a clean, order-preserving key list.

    Accepts comma- and/or whitespace-separated model keys; empty items and
    duplicates are dropped (first occurrence wins). Returns a list of keys.
    """
    keys = []
    for part in re.split(r"[,\s]+", spec or ""):
        k = part.strip()
        if k and k not in keys:
            keys.append(k)
    return keys


def batch_family_for_key(model_key, models, tracked):
    """Resolve which template family a batch model key belongs to.

    Checks the family candidate lists first (unwrapped GGUFs), then the
    already-wrapped registry (caplift --available hides wrapped models).
    Returns the family key ('1'/'2'), or None when the key matches no family.
    """
    for fk, fam in FAMILIES.items():
        if any(m.get("modelKey") == model_key for m in family_candidates(models, fam)):
            return fk
    for w in tracked:
        if w.get("modelKey") != model_key:
            continue
        blob = {"displayName": w.get("wrapperModelId", ""),
                "path": w.get("targetDir", ""),
                "publisher": w.get("baseModelId", "")}
        for fk, fam in FAMILIES.items():
            if matches_family(blob, fam):
                return fk
    return None


def run_batch(model_keys=None, family=None, dry_run=False, no_wrap=False,
              no_attach=False, update_packs=False, force_wrap=False,
              env_file=None, all_families=False, json_mode=False):
    """Install multiple template packs in one run, with per-item progress.

    `model_keys` is a list of caplift model keys (or a comma-separated
    string); each is installed via run_install() in sequence and tagged with
    its family (auto-resolved from the model lists, or pinned with `family`).
    With `all_families=True` every candidate model of every family is
    installed instead. A failing item never aborts the run; the final
    summary reports how many items succeeded vs failed. Returns 0 when every
    item succeeded (an empty plan is a no-op success), 1 otherwise.

    json_mode=True prints exactly one JSON document on stdout (every other
    line goes to stderr) and keeps the same return code. The envelope
    shape is documented at json_emit(). Default False keeps the text
    output byte-identical.
    """
    if isinstance(model_keys, str):
        model_keys = parse_batch_keys(model_keys)
    model_keys = list(model_keys or [])
    # Fix stdout/stderr encoding once for the whole batch (same guard as
    # run_install: non-ASCII paths must never crash a redirected pipe).
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    real_stdout = sys.stdout
    if json_mode:
        sys.stdout = sys.stderr  # JSON mode: every prose line goes to stderr
    payload = {"items": [], "error": None}
    try:
        rc = _batch_pass(model_keys, family, dry_run, no_wrap, no_attach,
                         update_packs, force_wrap, env_file, all_families,
                         payload)
    except SystemExit as e:  # a run_install item died (env-file, download)
        if not json_mode:
            raise
        payload["error"] = {"message": e.code if isinstance(e.code, str)
                            else "batch could not start"}
        rc = 1
    finally:
        sys.stdout = real_stdout
    if json_mode:
        items = payload["items"]
        nok = sum(1 for it in items if it.get("ok"))
        data = {"total": len(items), "ok": nok, "failed": len(items) - nok,
                "items": items}
        json_emit("batch", rc == 0, data, payload["error"])
    return rc


def _batch_pass(model_keys, family, dry_run, no_wrap, no_attach,
                update_packs, force_wrap, env_file, all_families, payload):
    """The batch pass itself. Returns the exit code (0 or 1).

    `payload` (a dict) collects the --json data: payload["items"] gets one
    record per planned item and payload["error"] a message when the run
    cannot start. Text mode never reads payload, so its output is
    unchanged. See run_batch() for the contract.
    """
    if all_families and family:
        payload["error"] = {"message": "--all-families cannot be combined with --family (it installs every family)"}
        print("ERROR: --all-families cannot be combined with --family "
              "(it installs every family)")
        return 1

    print("=" * 60)
    print(" ponzles chat-template packs - CapLift installer (batch mode)")
    print("=" * 60)

    if not LMS_DIR.exists():
        payload["error"] = {"message": f"LM Studio directory not found: {LMS_DIR}"}
        print(f"ERROR: LM Studio directory not found: {LMS_DIR}")
        return 1
    lms = find_lms()
    if not lms:
        payload["error"] = {"message": "lms.exe not found (LM Studio CLI). Install LM Studio first."}
        print("ERROR: lms.exe not found (LM Studio CLI). Install LM Studio first.")
        return 1

    if family and family not in FAMILIES:
        payload["error"] = {"message": f"unknown family {family!r}; valid: {', '.join(FAMILIES)}"}
        print(f"ERROR: unknown family {family!r}; valid: {', '.join(FAMILIES)}")
        return 1

    # One listing pass up front: needed for family resolution and for
    # --all-families. dry-run without caplift installed cannot list models;
    # batch mode needs the lists, so fail loudly instead of guessing.
    if dry_run and not CAPLIFT_EXE.exists():
        payload["error"] = {"message": "caplift not installed; batch mode needs model listings to resolve families"}
        print("[note] caplift not installed; batch mode needs model listings "
              "to resolve families - install caplift or run a single --family "
              "--dry-run instead")
        return 1
    try:
        caplift = ensure_caplift()
        models = caplift_json(caplift, lms, "--available").get("availableModels", [])
        tracked = caplift_json(caplift, lms).get("wrappedModels", [])
    except SystemExit as e:
        payload["error"] = {"message": str(e)}
        print(f"ERROR: {e}")
        return 1

    if all_families:
        plan = []
        for fk, fam in FAMILIES.items():
            for m in family_candidates(models, fam):
                plan.append((fk, m.get("modelKey", "")))
    else:
        if not model_keys:
            payload["error"] = {"message": "--batch needs model keys (comma-separated), or use --all-families"}
            print("ERROR: --batch needs model keys (comma-separated), or use "
                  "--all-families")
            return 1
        plan = []
        for k in model_keys:
            fk = family or batch_family_for_key(k, models, tracked)
            if not fk:
                payload["error"] = {"message": f"--batch key {k!r} matches no known family (pass --family to pin one)"}
                print(f"ERROR: --batch key {k!r} matches no known family "
                      f"(pass --family to pin one)")
                return 1
            plan.append((fk, k))

    if not plan:
        print("Batch mode: nothing to install (no matching models found).")
        return 0

    total = len(plan)
    ok = failed = 0
    failures = []
    items = payload["items"]
    for i, (fk, key) in enumerate(plan, 1):
        fam = FAMILIES[fk]
        print(f"\n[batch {i}/{total}] {fam['label']} - {key}")
        rc = run_install(family=fk, model_key=key, dry_run=dry_run,
                         no_wrap=no_wrap, no_attach=no_attach,
                         update_packs=update_packs, force_wrap=force_wrap,
                         env_file=env_file, verbose=False)
        items.append({"model_key": key, "family": fk, "ok": rc == 0,
                      "exit_code": rc})
        if rc == 0:
            ok += 1
            print(f"[batch {i}/{total}] OK: {key}")
        else:
            failed += 1
            failures.append(key)
            print(f"[batch {i}/{total}] FAILED (exit {rc}): {key}")

    print("\n" + "=" * 60)
    print(f"[batch] summary: {ok} ok, {failed} failed (of {total})")
    if failures:
        print("[batch] failed items: " + ", ".join(failures))
    print("=" * 60)
    return 0 if failed == 0 else 1


def main():
    ap = argparse.ArgumentParser(description="Install ponzles CapLift packs + wrap a GGUF")
    ap.add_argument("--family", choices=list(FAMILIES), help="skip the family menu")
    ap.add_argument("--model-key", help="skip the model menu (caplift modelKey)")
    ap.add_argument("--batch", metavar="KEYS",
                    help="batch install: comma-separated caplift model keys, "
                         "installed one after another in a single run with "
                         "per-item progress and an ok/failed summary "
                         "(family auto-resolved per key; pin with --family)")
    ap.add_argument("--all-families", action="store_true",
                    help="install every candidate model of every known family "
                         "in one run (batch mode)")
    ap.add_argument("--dry-run", action="store_true", help="preview only; no writes")
    ap.add_argument("--no-wrap", action="store_true", help="install packs + jinja, do not wrap")
    ap.add_argument("--no-attach", action="store_true",
                    help="do not attach the jinja template to the wrapper's LM Studio config")
    ap.add_argument("--update-packs", action="store_true", help="replace existing hub pack files")
    ap.add_argument("--force-wrap", action="store_true", help="re-wrap even if already wrapped")
    ap.add_argument("--env-file", default=None, help="file with HF_TOKEN=... for private repo downloads")
    ap.add_argument("--verify", action="store_true",
                    help="verify-only: read back existing wrappers' LM Studio configs "
                         "and confirm the attached template matches a fresh jinja download "
                         "(installs nothing)")
    ap.add_argument("--fix", action="store_true",
                    help="with --verify: repair mode - re-attach the template to every "
                         "wrapper that failed verification, then re-verify; prints a "
                         "fixed/still-broken summary")
    ap.add_argument("--uninstall", action="store_true",
                    help="uninstall/rollback: remove the llm.load.promptTemplate field "
                         "the installer added from wrapper configs and clean the "
                         "caplift registry (installs nothing). With --model-key, "
                         "uninstalls only that wrapper; without it, every tracked "
                         "wrapper (asks for confirmation on a TTY)")
    ap.add_argument("--yes", action="store_true",
                    help="with --uninstall: skip the confirmation prompt (for scripts)")
    ap.add_argument("--check-updates", action="store_true",
                    help="read-only version check: compare every locally "
                         "installed pack against the upstream HuggingFace "
                         "pack (manifest.json revision, with a content-hash "
                         "fallback) and the installer itself against the "
                         "latest GitHub release tag, then print up-to-date "
                         "or update-available with the update path. Installs "
                         "and writes nothing. Exit 0 when all installed "
                         "packs are up-to-date and no installer update is "
                         "available, 1 when an update is available or a pack "
                         "check could not complete (offline)")
    ap.add_argument("--update", action="store_true",
                    help="apply mode: run the same pack revision check as "
                         "--check-updates, then for every installed family "
                         "with an update available re-download the changed "
                         "pack files, re-download the jinja template, "
                         "re-verify/re-attach the family's wrappers and "
                         "verify. Up-to-date families are never touched; "
                         "families whose check could not complete (offline) "
                         "are left untouched and reported. With --dry-run "
                         "prints the full plan (pack URLs, attach targets, "
                         "verify steps) and writes nothing. Exit 0 when "
                         "every family is up-to-date or updated, 1 when an "
                         "update could not be applied or a check failed")
    ap.add_argument("--doctor", action="store_true",
                    help="read-only health check: grouped pass/warn/fail "
                         "checklist over the registry, hub cache, wrapper "
                         "attaches, config validity, pack revisions and the "
                         "installer version. Writes nothing; an update "
                         "being available is a warning. Exit 0 when no "
                         "check failed (warnings allowed), 1 on any fail")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable output for scripts: with --verify, "
                         "--fix, --check-updates, --doctor, --batch or "
                         "--all-families, print exactly one JSON document on "
                         "stdout (all other text goes to stderr). Exit codes "
                         "do not change. Not valid with --uninstall or --tui")
    ap.add_argument("--tui", action="store_true", help="launch the interactive TUI (tui.py)")
    args = ap.parse_args()
    if args.json:
        # --json composes with the machine-readable modes only. Every other
        # combination fails loudly here, before any run starts.
        if args.uninstall:
            raise SystemExit("ERROR: --json cannot be combined with --uninstall")
        if args.tui:
            raise SystemExit("ERROR: --json cannot be combined with --tui")
        if not (args.verify or args.fix or args.check_updates
                or args.doctor or args.update or args.batch is not None
                or args.all_families):
            raise SystemExit("ERROR: --json needs one of --verify, --fix, "
                             "--check-updates, --doctor, --update, --batch "
                             "or --all-families")
        if args.model_key and (args.batch is not None or args.all_families):
            raise SystemExit("ERROR: --model-key cannot be combined with "
                             "--batch/--all-families")
    if args.doctor:
        # --doctor is a standalone read-only mode. Combining it with a
        # mode that writes or runs a different flow fails loudly here,
        # before any check starts: ERROR on stderr, EMPTY stdout, and
        # exit 2 (the usage-error code argparse and the other guards
        # use for bad flag combos).
        for flag in ("--uninstall", "--tui", "--verify", "--fix",
                     "--check-updates", "--update", "--batch",
                     "--all-families", "--dry-run"):
            if getattr(args, flag.lstrip("-").replace("-", "_")):
                print(f"ERROR: --doctor cannot be combined with {flag}",
                      file=sys.stderr)
                raise SystemExit(2)
        raise SystemExit(run_doctor(env_file=args.env_file,
                                    json_mode=args.json))
    if args.update:
        # --update is a standalone apply mode: it runs its own revision
        # check and apply pass. Every other mode/install flag fails
        # loudly here, before any run starts: ERROR on stderr, EMPTY
        # stdout, exit 2 (same guard contract as --doctor). --dry-run,
        # --json, --env-file and --family compose with it.
        for flag in ("--uninstall", "--tui", "--verify", "--fix",
                     "--check-updates", "--batch", "--all-families",
                     "--model-key", "--no-wrap", "--no-attach",
                     "--update-packs", "--force-wrap"):
            if getattr(args, flag.lstrip("-").replace("-", "_")):
                print(f"ERROR: --update cannot be combined with {flag}",
                      file=sys.stderr)
                raise SystemExit(2)
        raise SystemExit(run_update(env_file=args.env_file,
                                    dry_run=args.dry_run,
                                    family=args.family,
                                    json_mode=args.json))
    if args.uninstall:
        raise SystemExit(run_uninstall(model_key=args.model_key, assume_yes=args.yes))
    if args.verify or args.fix:
        raise SystemExit(run_verify(model_key=args.model_key, env_file=args.env_file,
                                    fix=args.fix, json_mode=args.json))
    if args.check_updates:
        raise SystemExit(run_check_updates(env_file=args.env_file,
                                           json_mode=args.json))
    if args.tui:
        raise SystemExit(run_tui())
    raise SystemExit(run_install(
        family=args.family, model_key=args.model_key, dry_run=args.dry_run,
        no_wrap=args.no_wrap, no_attach=args.no_attach,
        update_packs=args.update_packs, force_wrap=args.force_wrap,
        env_file=args.env_file, batch=args.batch,
        all_families=args.all_families, json_mode=args.json))


def run_tui():
    """Launch the TUI. Falls back to the CLI menus if tui.py is unavailable."""
    try:
        import tui
    except ImportError:
        print("[tui] tui.py not found; falling back to the interactive CLI menus.")
        return run_install()
    return tui.main()


if __name__ == "__main__":
    main()