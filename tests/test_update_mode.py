"""Tests for the --update apply mode (round 63).

The contract under test:

  - --update applies what --check-updates reports: the SAME resolution
    path (_update_resolve_family -> _read_local_pack, _fetch_upstream_
    manifest, compare_pack_versions), then for every family whose
    verdict is 'update-available' it re-downloads the pack files
    (ensure_packs update=True), re-downloads the jinja template and
    re-verifies/re-attaches the family's tracked wrappers
    (verify_one_wrapper / fix_one_wrapper - the --verify --fix repair
    path), then re-verifies.
  - Up-to-date families are NEVER touched (pack AND wrapper config).
  - --dry-run prints the full plan FIRST (every pack re-download URL,
    the jinja cache write, each wrapper's registry-resolved attach
    target, the verify step) and writes nothing - no downloads beyond
    the check's manifest fetches.
  - Offline: the check could not complete -> families left untouched,
    rc 1, nothing written.
  - A download failure in one family is reported FAILED (rc 1) and the
    other families stay untouched; a partway failure restores the
    family's pack bytes (no new manifest over stale files).
  - --json: one envelope {ok, mode, data, error} on stdout (one line),
    prose on stderr, counts matching the verdicts, rc preserved.

Hermetic like the rest of the suite: every module-level path is
sandboxed into tmp_path, http_get is faked (no network), HF_TOKEN is
removed, and all seams are restored by monkeypatch.
"""

import contextlib
import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import caplift_setup as cs  # noqa: E402

SCRIPT = ROOT / "caplift_setup.py"

# The one stable envelope shape: exactly these four top-level keys.
KEYS = {"ok", "mode", "data", "error"}

# Upstream vs. installed template content (non-ASCII covers the UTF-8
# round trip; LF endings like LM Studio stores).
NEW_JINJA = "{#- t -#}\nNEW 测试 v2\n"
OLD_JINJA = "{#- t -#}\nold template\n"

# Upstream revisions: fam1 stays up-to-date (local 2 == upstream 2),
# fam2 is update-available (local 1 -> upstream 2). Deterministic
# verdicts without any clock or network.
UPSTREAM_REV = {"1": 2, "2": 2}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def parse_envelope(out):
    """The whole stdout must be exactly one JSON document."""
    doc = json.loads(out)
    assert set(doc) == KEYS, "envelope keys %s != %s" % (set(doc), KEYS)
    assert isinstance(doc["ok"], bool)
    assert isinstance(doc["mode"], str) and doc["mode"]
    assert doc["error"] is None or (isinstance(doc["error"], dict)
                                    and "message" in doc["error"])
    assert "\x1b" not in out, "ANSI escapes in JSON stdout"
    assert out.count("\n") == 1, "stdout must be a single-line document"
    return doc


def capture(fn, *args, **kwargs):
    """Run fn capturing stdout/stderr separately; return (rc, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*args, **kwargs)
    return rc, out.getvalue(), err.getvalue()


def snapshot(root):
    """Every file under root as rel-path -> bytes (read-only proof)."""
    return {str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def write_pack(sb, fam_key, revision):
    """Write a complete fake installed pack for one family."""
    fam = cs.FAMILIES[fam_key]
    d = sb.hub / "ponzles" / fam["pack_subdir"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(
        json.dumps({"type": "hub", "revision": revision}),
        encoding="utf-8")
    (d / "model.yaml").write_text("model: fake v1\n", encoding="utf-8")
    (d / "README.md").write_text("old\n", encoding="utf-8")
    (d / "thumbnail.png").write_bytes(b"\x89PNG-old")
    return d


def pack_dir(sb, fam_key):
    fam = cs.FAMILIES[fam_key]
    return sb.hub / "ponzles" / fam["pack_subdir"]


def cfg_template(sb, wrapper_key):
    """The template currently attached in a wrapper's config."""
    p = sb.cfg_root / "local" / (wrapper_key.split("/", 1)[1] + ".json")
    data = json.loads(p.read_text(encoding="utf-8"))
    for f in data["load"]["fields"]:
        if f.get("key") == "llm.load.promptTemplate":
            return f["value"]["jinjaPromptTemplate"]["template"]
    return None


# --------------------------------------------------------------------------
# Sandbox: temp-dir hub + registry + configs, fake http_get, no network
# --------------------------------------------------------------------------

@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Sandbox every module-level path --update touches; fake the network.

    state.offline makes every fetch raise URLError. state.fail_family
    makes that family's non-manifest pack downloads 404 (its manifest
    fetch still succeeds, so the verdict stays update-available and the
    apply fails at the pack download).
    """
    hub = tmp_path / "hub" / "models"
    cfg_root = tmp_path / "cfg"
    caplift_dir = tmp_path / "caplift-dir"
    hub.mkdir(parents=True)
    cfg_root.mkdir()
    caplift_dir.mkdir()
    reg_path = hub / ".lmstudio-caplift.json"
    monkeypatch.setattr(cs, "HUB_MODELS", hub)
    monkeypatch.setattr(cs, "CAPLIFT_REGISTRY", reg_path)
    monkeypatch.setattr(cs, "CFG_ROOT", cfg_root)
    monkeypatch.setattr(cs, "CAPLIFT_DIR", caplift_dir)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    state = SimpleNamespace(offline=False, fail_family=None)
    calls = []

    # Upstream bytes served by the fake network, per family.
    files = {}
    for fk, fam in cs.FAMILIES.items():
        base = ("https://huggingface.co/%s/resolve/main"
                % fam["hf_repo"])
        for name in cs.PACK_FILES:
            if name == "manifest.json":
                body = json.dumps({"type": "hub",
                                   "revision": UPSTREAM_REV[fk]})
            elif name == "model.yaml":
                body = "model: fake v2\n"
            else:
                body = "x\n"
            files["%s/lm-studio/%s/%s" % (base, fam["pack_subdir"],
                                          name)] = body.encode("utf-8")
        files["%s/chat_template.jinja" % base] = NEW_JINJA.encode("utf-8")

    def fake_http_get(url, token=None, as_bytes=True):
        calls.append(url)
        if state.offline:
            raise urllib.error.URLError("simulated offline")
        for fk, fam in cs.FAMILIES.items():
            if (state.fail_family == fk and fam["hf_repo"] in url
                    and not url.endswith("manifest.json")):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if url not in files:
            raise AssertionError("unexpected fetch: " + url)
        data = files[url]
        return data if as_bytes else data.decode("utf-8")

    monkeypatch.setattr(cs, "http_get", fake_http_get)
    return SimpleNamespace(root=tmp_path, hub=hub, cfg_root=cfg_root,
                           caplift_dir=caplift_dir, reg_path=reg_path,
                           state=state, calls=calls)


@pytest.fixture
def scenario(sandbox):
    """The standard update scenario.

    fam1 up-to-date (local rev 2 == upstream 2), fam2 update-available
    (local rev 1 -> upstream 2). One wrapper per family, both attached
    with the OLD jinja, both cached in the caplift dir.
    """
    sb = sandbox
    fam1, fam2 = cs.FAMILIES["1"], cs.FAMILIES["2"]
    write_pack(sb, "1", 2)
    write_pack(sb, "2", 1)
    sb.reg_path.write_text(json.dumps({"wrappedModels": [
        {"modelKey": "local/q35-base", "wrapperModelId": "local/wrap-35",
         "targetDir": "", "baseModelId": fam1["hub"]},
        {"modelKey": "local/q4-base", "wrapperModelId": "local/wrap-4",
         "targetDir": "", "baseModelId": fam2["hub"]}]}),
        encoding="utf-8")
    for fk, fam, wk in (("1", fam1, "local/wrap-35"),
                        ("2", fam2, "local/wrap-4")):
        j = sb.caplift_dir / ("chat_template-%s.jinja" % fam["pack_subdir"])
        j.write_text(OLD_JINJA, encoding="utf-8")
        cs.attach_template(sb.cfg_root, wk, j)
    return sb


def run_update(sb, **kw):
    """run_update() with stdout/stderr captured separately."""
    return capture(cs.run_update, **kw)


# --------------------------------------------------------------------------
# dry-run: the plan comes first and writes nothing
# --------------------------------------------------------------------------

def test_dry_run_plan_read_only_and_complete(scenario):
    """--dry-run prints the full plan and writes nothing.

    The plan names every pack re-download file + exact URL for the
    update-available family (the same resolvers ensure_packs uses with
    update=True), the pack dir, the jinja re-download, each wrapper's
    registry-resolved attach target, and the verify step. The sandbox
    is byte-identical after the run; the only network calls are the
    manifest fetches the check itself needs.
    """
    sb = scenario
    fam1, fam2 = cs.FAMILIES["1"], cs.FAMILIES["2"]
    before = snapshot(sb.root)
    sb.calls.clear()
    rc, out, err = run_update(sb, dry_run=True)
    assert rc == 0, "dry-run rc %d: %s" % (rc, out[-500:])
    assert snapshot(sb.root) == before, "dry-run wrote files (must be read-only)"
    # Only manifest fetches (the check the plan decides from); no pack
    # or jinja downloads in a dry run.
    dl = [u for u in sb.calls if not u.endswith("manifest.json")]
    assert dl == [], "dry-run downloaded beyond the check: %s" % dl
    # Plan header + per-family verdicts.
    assert "[update] plan - %s" % fam2["pack_subdir"] in out, out[-500:]
    assert "update-available" in out and "up-to-date" in out, out[-500:]
    # Every pack re-download file + exact URL named for the update family.
    for f in cs.PACK_FILES:
        assert f in out, "plan missing pack file %s: %s" % (f, out[-500:])
        assert cs._pack_url(fam2, f) in out, \
            "plan missing download URL for %s: %s" % (f, out[-500:])
    assert str(cs._pack_dir(fam2)) in out, out[-500:]
    # The jinja re-download is named (URL + cache write path).
    assert "chat_template.jinja" in out, out[-500:]
    assert str(sb.caplift_dir / ("chat_template-%s.jinja"
                                 % fam2["pack_subdir"])) in out, out[-500:]
    # The attach target is named by its registry-resolved config path.
    assert str(sb.cfg_root / "local" / "wrap-4.json") in out, \
        "plan missing attach target: %s" % out[-500:]
    assert "local/wrap-4" in out, out[-500:]
    # The verify step is named.
    assert "verify" in out.lower(), out[-500:]
    # The up-to-date family is stated as left untouched.
    assert fam1["pack_subdir"] in out and "untouched" in out, out[-500:]
    # The dry-run marker closes the run.
    assert "nothing was downloaded or written" in out, out[-500:]


# --------------------------------------------------------------------------
# apply: re-download + re-attach + verify for the update family
# --------------------------------------------------------------------------

def test_apply_re_downloads_and_re_attaches(scenario):
    """The update-available family is re-downloaded, re-attached, verified.

    fam2's pack bytes are replaced with the upstream bytes, its jinja
    cache is refreshed, and its wrapper config carries the FRESH
    template afterwards. The real run did fetch fam2's pack files.
    """
    sb = scenario
    fam2 = cs.FAMILIES["2"]
    pd2 = pack_dir(sb, "2")
    sb.calls.clear()
    rc, out, err = run_update(sb)
    assert rc == 0, "apply rc %d: %s" % (rc, out[-600:])
    # fam2 pack replaced with the upstream bytes.
    assert json.loads((pd2 / "manifest.json").read_text("utf-8")) \
        ["revision"] == 2, "fam2 manifest not re-downloaded"
    assert (pd2 / "model.yaml").read_text("utf-8") == "model: fake v2\n"
    assert (pd2 / "thumbnail.png").read_bytes() == b"x\n"
    # fam2 wrapper re-attached with the FRESH jinja and verifies.
    assert cfg_template(sb, "local/wrap-4") == NEW_JINJA, \
        "fam2 wrapper not re-attached with the fresh jinja"
    # Jinja cache refreshed.
    j2 = sb.caplift_dir / ("chat_template-%s.jinja" % fam2["pack_subdir"])
    assert j2.read_text("utf-8") == NEW_JINJA, "jinja cache not refreshed"
    # Summary counts.
    assert "1 updated, 1 up-to-date, 0 failed" in out, out[-400:]
    # The real run DID download the fam2 pack files + jinja.
    assert any(u.endswith("model.yaml") and fam2["hf_repo"] in u
               for u in sb.calls), "no pack re-download in apply: %s" % sb.calls
    assert any(u.endswith("chat_template.jinja") and fam2["hf_repo"] in u
               for u in sb.calls), "no jinja re-download in apply"


def test_up_to_date_family_byte_identical(scenario):
    """The up-to-date family is never touched: pack AND wrapper config.

    A byte-level snapshot of fam1's pack dir and of fam1's wrapper
    config is identical before and after the apply run (only fam2's
    files change).
    """
    sb = scenario
    fam1 = cs.FAMILIES["1"]
    pd1 = pack_dir(sb, "1")
    before_pack = snapshot(pd1)
    cfg1 = sb.cfg_root / "local" / "wrap-35.json"
    before_cfg = cfg1.read_bytes()
    rc, out, err = run_update(sb)
    assert rc == 0, "apply rc %d: %s" % (rc, out[-400:])
    assert snapshot(pd1) == before_pack, "up-to-date family's pack changed"
    assert cfg1.read_bytes() == before_cfg, "up-to-date wrapper config changed"
    assert cfg_template(sb, "local/wrap-35") == OLD_JINJA, \
        "up-to-date family's wrapper was modified"
    assert fam1["pack_subdir"] in out and "untouched" in out, out[-400:]


# --------------------------------------------------------------------------
# offline: rc 1, nothing touched
# --------------------------------------------------------------------------

def test_offline_rc1_nothing_touched(scenario):
    """Offline: the check could not complete -> untouched, rc 1, no writes."""
    sb = scenario
    sb.state.offline = True
    before = snapshot(sb.root)
    rc, out, err = run_update(sb)
    assert rc == 1, "offline rc %d: %s" % (rc, out[-400:])
    assert snapshot(sb.root) == before, "offline run wrote files"
    assert "left untouched" in out and "WARNING" in out, out[-400:]
    # Both families reported as checks that could not complete.
    assert out.count("check could not complete") == 2, out[-400:]
    assert "0 updated, 0 up-to-date, 2 failed" in out, out[-400:]


# --------------------------------------------------------------------------
# failure isolation + partway-failure restore
# --------------------------------------------------------------------------

def test_failure_isolation_and_pack_restore(scenario):
    """One family's download failure: FAILED, rc 1, others untouched.

    fam2's pack download 404s AFTER its manifest landed (the fake
    404s non-manifest files). The family is reported FAILED, the run
    exits 1, fam1 (out of scope) stays untouched, and fam2's pack is
    restored byte-for-byte - no new manifest over stale pack files.
    """
    sb = scenario
    fam1 = cs.FAMILIES["1"]
    pd2 = pack_dir(sb, "2")
    before_pd1 = snapshot(pack_dir(sb, "1"))
    sb.state.fail_family = "2"
    rc, out, err = run_update(sb, family="2")
    assert rc == 1, "isolation rc %d: %s" % (rc, out[-400:])
    assert "FAILED to update" in out, out[-400:]
    # fam1 (out of scope) untouched.
    assert snapshot(pack_dir(sb, "1")) == before_pd1
    assert json.loads((pack_dir(sb, "1") / "manifest.json")
                      .read_text("utf-8"))["revision"] == 2
    # fam2 restored: the manifest that landed mid-download is rolled
    # back so the family is NOT falsely up-to-date afterwards.
    assert json.loads((pd2 / "manifest.json").read_text("utf-8")) \
        ["revision"] == 1, "failed update left a new manifest (stale files)"
    assert (pd2 / "model.yaml").read_text("utf-8") == "model: fake v1\n"
    assert (pd2 / "thumbnail.png").read_bytes() == b"\x89PNG-old"
    # The wrapper was never re-attached (the apply failed before step 3).
    assert cfg_template(sb, "local/wrap-4") == OLD_JINJA


def test_unknown_family_pin(scenario):
    """An unknown --family pin fails loudly with rc 1, touching nothing."""
    sb = scenario
    before = snapshot(sb.root)
    rc, out, err = run_update(sb, family="3")
    assert rc == 1
    assert "unknown family" in out, out[-400:]
    assert snapshot(sb.root) == before


# --------------------------------------------------------------------------
# --json envelope
# --------------------------------------------------------------------------

def test_json_envelope_counts(scenario):
    """--json after the apply: one envelope, counts match the verdicts."""
    sb = scenario
    rc, out, err = run_update(sb)
    assert rc == 0
    rc, out, err = run_update(sb, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "update"
    assert doc["error"] is None
    assert doc["data"]["counts"]["up_to_date"] == 2, doc["data"]["counts"]
    assert doc["data"]["counts"]["updated"] == 0
    assert doc["data"]["counts"]["failed"] == 0
    assert doc["data"]["dry_run"] is False
    assert len(doc["data"]["families"]) == 2
    # Every prose line went to stderr; stdout stayed pure JSON.
    assert "[update]" not in out and "[update]" in err


def test_json_offline_envelope(scenario):
    """--json offline: ok false, rc 1, both families counted as failed."""
    sb = scenario
    sb.state.offline = True
    before = snapshot(sb.root)
    rc, out, err = run_update(sb, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "update"
    assert doc["data"]["counts"]["failed"] == 2
    assert snapshot(sb.root) == before, "offline JSON run wrote files"


# --------------------------------------------------------------------------
# CLI surface
# --------------------------------------------------------------------------

def test_cli_help_documents_update():
    """--update is documented in the installer's --help."""
    r = subprocess.run([sys.executable, str(SCRIPT), "--help"],
                       capture_output=True, text=True, timeout=60,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "--update" in r.stdout, r.stdout[-200:]