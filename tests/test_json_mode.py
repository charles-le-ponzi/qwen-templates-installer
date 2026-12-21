"""Tests for the --json output mode (round 41).

The contract under test, one envelope per mode:

    {"ok": <bool>, "mode": "<verify|fix|check-updates|batch>",
     "data": <mode payload>, "error": null or {"message": "..."}}

  - stdout carries ONLY that one JSON document (json.loads on the whole
    stream must succeed; one line; no ANSI escapes). All prose goes to
    stderr.
  - "ok" mirrors the exit code: rc 0 -> true, rc 1 -> false (tampered
    verify, offline fix, update-available, failing batch item, ...).
  - Invalid flag combos (--json with --uninstall/--tui, no mode,
    --model-key+--batch) fail loudly with EMPTY stdout.
  - Text mode without --json is unchanged (human text on stdout).

Hermetic like the rest of the suite: every module-level path is sandboxed
into tmp_path, the jinja download and http_get seams are faked (no
network), and the batch environment is stubbed (no caplift, no LM
Studio). Nothing touches the real LM Studio config.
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

# Default fake jinja source (LF endings; non-ASCII covers the UTF-8
# round trip through json.dumps(ensure_ascii=False)).
JINJA_TEXT = "{#- t, 测试 -#}\nhello {{ name }}\n"

AVAILABLE_MODELS = [
    {"modelKey": "local/q35", "architecture": "qwen35"},
    {"modelKey": "local/q4", "architecture": "qwen4exp"},
]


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


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Sandbox every module-level path the verify/fix modes touch.

    Provides a registry path, a config root and a caplift dir under
    tmp_path; fakes the jinja download seam (no network); and clears
    HF_TOKEN from the environment so no token lookup happens.
    """
    reg_path = tmp_path / "registry.json"
    cfg_root = tmp_path / "cfg"
    caplift_dir = tmp_path / "caplift-dir"
    cfg_root.mkdir()
    caplift_dir.mkdir()
    monkeypatch.setattr(cs, "CAPLIFT_REGISTRY", reg_path)
    monkeypatch.setattr(cs, "CFG_ROOT", cfg_root)
    monkeypatch.setattr(cs, "CAPLIFT_DIR", caplift_dir)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    state = SimpleNamespace(jinja=(JINJA_TEXT, None))

    def fake_download(fam, token=None):
        return state.jinja

    monkeypatch.setattr(cs, "_download_jinja_text", fake_download)
    return SimpleNamespace(reg_path=reg_path, cfg_root=cfg_root,
                           caplift_dir=caplift_dir, state=state)


def write_registry(sandbox, entries):
    sandbox.reg_path.write_text(
        json.dumps({"wrappedModels": entries}), encoding="utf-8")


def attach(sandbox, wrapper_key, template=JINJA_TEXT):
    """Attach a template to a wrapper config inside the sandbox."""
    j = sandbox.caplift_dir / "tpl.jinja"
    j.write_text(template, encoding="utf-8")
    return cs.attach_template(sandbox.cfg_root, wrapper_key, j)


def tamper(cfg_file):
    """Clobber the attached template so verification fails."""
    cfg_file = Path(cfg_file)
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    for f in data["load"]["fields"]:
        if f.get("key") == "llm.load.promptTemplate":
            f["value"]["jinjaPromptTemplate"]["template"] = "clobbered"
    cfg_file.write_text(json.dumps(data), encoding="utf-8")


def cfg_file(sandbox, wrapper_key):
    owner, name = wrapper_key.split("/", 1)
    return sandbox.cfg_root / owner / (name + ".json")


# --------------------------------------------------------------------------
# json_emit unit: the envelope shape itself
# --------------------------------------------------------------------------

def test_json_emit_shape():
    """json_emit prints exactly {ok, mode, data, error} on one line."""
    rc, out, err = capture(cs.json_emit, "verify", 1,
                           {"checked": 0}, {"message": "boom"})
    assert (rc, err) == (None, "")
    doc = parse_envelope(out)
    # ok is coerced to bool (1 -> True); the payload passes through.
    assert doc == {"ok": True, "mode": "verify",
                   "data": {"checked": 0},
                   "error": {"message": "boom"}}
    # Defaults: data {} when None, error null, ok coerced to bool.
    rc, out, err = capture(cs.json_emit, "batch", 0)
    doc = parse_envelope(out)
    assert doc == {"ok": False, "mode": "batch", "data": {}, "error": None}


# --------------------------------------------------------------------------
# verify --json
# --------------------------------------------------------------------------

def test_verify_json_success_envelope(sandbox):
    """All wrappers verify: rc 0, ok true, per-status counts, prose on
    stderr only."""
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-3",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    attach(sandbox, "local/wrap-3")

    rc, out, err = capture(cs.run_verify, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "verify"
    assert doc["error"] is None
    assert doc["data"]["checked"] == 1
    assert doc["data"]["counts"] == {"ok": 1, "tampered": 0, "missing": 0,
                                     "offline": 0, "corrupt": 0}
    assert doc["data"]["entries"][0]["status"] == "ok"
    assert doc["data"]["entries"][0]["model_key"] == "local/good-1"
    # Every prose line went to stderr; stdout stayed pure JSON.
    assert "[verify] OK" in err
    assert "[verify] OK" not in out


def test_verify_json_tampered_rc1(sandbox):
    """A clobbered template: rc 1, ok false, status tampered."""
    write_registry(sandbox, [
        {"modelKey": "local/tampered-1", "wrapperModelId": "local/wrap-1",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    cfg = attach(sandbox, "local/wrap-1")
    tamper(cfg)

    rc, out, err = capture(cs.run_verify, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is (rc == 0) is False
    assert doc["mode"] == "verify" and doc["error"] is None
    assert doc["data"]["counts"]["tampered"] == 1
    entry = doc["data"]["entries"][0]
    assert entry["status"] == "tampered" and entry["ok"] is False
    assert "WARNING" in err


def test_verify_json_missing_config(sandbox):
    """No config file at all: status missing, rc 1."""
    write_registry(sandbox, [
        {"modelKey": "local/missing-1", "wrapperModelId": "local/wrap-2",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])

    rc, out, err = capture(cs.run_verify, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False
    assert doc["data"]["counts"]["missing"] == 1
    assert doc["data"]["entries"][0]["status"] == "missing"


def test_verify_json_empty_registry(sandbox):
    """0 results: same shape, rc 0, [] collections, zero counts."""
    write_registry(sandbox, [])

    rc, out, err = capture(cs.run_verify, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "verify"
    assert doc["data"]["checked"] == 0
    assert doc["data"]["entries"] == []
    assert all(v == 0 for v in doc["data"]["counts"].values())


def test_verify_json_registry_missing_error(sandbox):
    """Unreadable registry: error envelope, rc 1, ok false."""
    # sandbox.reg_path was never written -> OSError on read.
    rc, out, err = capture(cs.run_verify, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "verify"
    assert doc["error"] and "registry" in doc["error"]["message"]


def test_verify_json_model_key_not_in_registry(sandbox):
    """--model-key that matches nothing: error envelope, rc 1."""
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-3",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])

    rc, out, err = capture(cs.run_verify, model_key="local/nope",
                           json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False
    assert doc["error"] and "local/nope" in doc["error"]["message"]


def test_verify_json_env_file_missing_envelope(sandbox, tmp_path):
    """A missing --env-file must still produce the envelope (rc 1,
    ok false) in JSON mode -- and still raise SystemExit in text mode."""
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-3",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    missing = str(tmp_path / "no_such.env")

    rc, out, err = capture(cs.run_verify, env_file=missing, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "verify"
    assert doc["error"] and "env-file" in doc["error"]["message"]

    # Text mode keeps its loud-failure behaviour (SystemExit, no swallow).
    with pytest.raises(SystemExit):
        capture(cs.run_verify, env_file=missing)


# --------------------------------------------------------------------------
# fix --json
# --------------------------------------------------------------------------

def test_fix_json_success_envelope(sandbox):
    """--fix repairs a tampered wrapper: rc 0, mode fix, repaired flag."""
    write_registry(sandbox, [
        {"modelKey": "local/tampered-1", "wrapperModelId": "local/wrap-1",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    cfg = attach(sandbox, "local/wrap-1")
    tamper(cfg)

    rc, out, err = capture(cs.run_verify, fix=True, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "fix"
    assert doc["data"]["checked"] == 1
    assert doc["data"]["fixed"] == 1 and doc["data"]["still_broken"] == 0
    entry = doc["data"]["entries"][0]
    assert entry["ok"] is True and entry["repaired"] is True
    assert "[fix] summary: 1 fixed, 0 still broken" in err
    # The repair actually landed on disk.
    data = json.loads(Path(cfg).read_text(encoding="utf-8"))
    tpl = [f for f in data["load"]["fields"]
           if f.get("key") == "llm.load.promptTemplate"][0]
    assert tpl["value"]["jinjaPromptTemplate"]["template"] == JINJA_TEXT


def test_fix_json_offline_still_broken_rc1(sandbox):
    """Nothing repairable offline: rc 1, ok false, still_broken counted."""
    write_registry(sandbox, [
        {"modelKey": "local/off-1", "wrapperModelId": "local/wrap-9",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    sandbox.state.jinja = (None, "offline")  # download seam fails

    rc, out, err = capture(cs.run_verify, fix=True, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "fix"
    assert doc["data"]["fixed"] == 0 and doc["data"]["still_broken"] == 1
    assert doc["data"]["entries"][0]["ok"] is False


def test_fix_json_env_file_missing_envelope(sandbox, tmp_path):
    """--fix with a missing env-file: envelope, not a bare SystemExit."""
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-3",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    rc, out, err = capture(cs.run_verify, fix=True,
                           env_file=str(tmp_path / "gone.env"),
                           json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "fix"
    assert doc["error"] and "env-file" in doc["error"]["message"]


# --------------------------------------------------------------------------
# check-updates --json (sandboxed hub + faked http_get; no network)
# --------------------------------------------------------------------------

@pytest.fixture
def hub_sandbox(tmp_path, monkeypatch):
    """Sandbox HUB_MODELS and fake http_get for the version check."""
    hub = tmp_path / "hub" / "models"
    hub.mkdir(parents=True)
    monkeypatch.setattr(cs, "HUB_MODELS", hub)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    state = SimpleNamespace(upstream_revision=2, offline=False, calls=[])

    def fake_http_get(url, token=None, as_bytes=True):
        state.calls.append(url)
        if state.offline:
            raise urllib.error.URLError("simulated offline")
        if url.endswith("manifest.json"):
            body = json.dumps({"type": "hub",
                               "revision": state.upstream_revision})
            return body.encode("utf-8")
        raise AssertionError("unexpected fetch: " + url)

    monkeypatch.setattr(cs, "http_get", fake_http_get)
    return SimpleNamespace(hub=hub, state=state)


def install_fake_pack(hub, subdir, revision):
    d = hub / "ponzles" / subdir
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(
        json.dumps({"type": "hub", "revision": revision}), encoding="utf-8")
    (d / "model.yaml").write_text("model: fake\n", encoding="utf-8")
    return d


def test_check_updates_json_update_available(hub_sandbox):
    """Local rev 1 vs upstream rev 2: rc 1, ok false, verdict recorded."""
    install_fake_pack(hub_sandbox.hub, "qwen4-35b-a3b", revision=1)
    hub_sandbox.state.upstream_revision = 2

    rc, out, err = capture(cs.run_check_updates, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "check-updates"
    assert doc["error"] is None
    assert doc["data"]["checked"] == 1
    assert doc["data"]["update_available"] == 1
    fam = doc["data"]["families"][0]
    assert fam["verdict"] == "update-available"
    assert fam["local_revision"] == 1 and fam["upstream_revision"] == 2
    assert "UPDATE AVAILABLE" in err


def test_check_updates_json_up_to_date(hub_sandbox):
    """Matching revisions: rc 0, ok true."""
    install_fake_pack(hub_sandbox.hub, "qwen3.8-27b", revision=2)
    hub_sandbox.state.upstream_revision = 2

    rc, out, err = capture(cs.run_check_updates, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "check-updates"
    assert doc["data"]["up_to_date"] == 1
    assert doc["data"]["families"][0]["verdict"] == "up-to-date"


def test_check_updates_json_no_packs(hub_sandbox):
    """0 results: same shape, families [], rc 0."""
    rc, out, err = capture(cs.run_check_updates, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True
    assert doc["data"]["families"] == [] and doc["data"]["checked"] == 0


def test_check_updates_json_offline_unknown_rc1(hub_sandbox):
    """Unreachable upstream: verdict unknown per family, rc 1 kept."""
    install_fake_pack(hub_sandbox.hub, "qwen4-35b-a3b", revision=1)
    hub_sandbox.state.offline = True

    rc, out, err = capture(cs.run_check_updates, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False
    assert doc["data"]["families"][0]["verdict"] == "unknown"
    assert doc["data"]["unknown"] == 1


def test_check_updates_json_env_file_missing_envelope(hub_sandbox, tmp_path):
    """Missing --env-file: error envelope, rc 1 (already the designed
    behaviour; pinned here so all modes stay consistent)."""
    rc, out, err = capture(cs.run_check_updates,
                           env_file=str(tmp_path / "gone.env"),
                           json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "check-updates"
    assert doc["error"] and "env-file" in doc["error"]["message"]


# --------------------------------------------------------------------------
# batch --json (stubbed caplift/run_install environment; no network)
# --------------------------------------------------------------------------

@pytest.fixture
def batch_sandbox(tmp_path, monkeypatch):
    """Stub the batch environment: fake LM Studio dir, fake caplift
    listings, and a scripted run_install."""
    lms_dir = tmp_path / "lmstudio"
    lms_dir.mkdir()
    fake_exe = tmp_path / "caplift.exe"
    fake_exe.write_bytes(b"x")
    monkeypatch.setattr(cs, "LMS_DIR", lms_dir)
    monkeypatch.setattr(cs, "CAPLIFT_EXE", fake_exe)
    monkeypatch.setattr(cs, "find_lms", lambda: "fake-lms")
    monkeypatch.setattr(cs, "ensure_caplift", lambda: str(fake_exe))
    monkeypatch.setattr(cs, "caplift_json",
                        lambda caplift, lms, *extra:
                        {"availableModels": AVAILABLE_MODELS}
                        if "--available" in extra else {"wrappedModels": []})
    monkeypatch.delenv("HF_TOKEN", raising=False)
    return SimpleNamespace(lms_dir=lms_dir)


def test_batch_json_mixed_results_rc1(batch_sandbox):
    """One failing item: the batch keeps going; rc 1, ok false, per-item
    records with exit codes."""
    def fake_install(**kw):
        return 0 if kw.get("model_key") != "local/q4" else 1

    orig = cs.run_install
    cs.run_install = fake_install
    try:
        rc, out, err = capture(cs.run_batch, model_keys="local/q35,local/q4",
                               dry_run=True, json_mode=True)
    finally:
        cs.run_install = orig
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "batch"
    assert doc["data"]["total"] == 2
    assert doc["data"]["ok"] == 1 and doc["data"]["failed"] == 1
    assert doc["data"]["items"][0] == {"model_key": "local/q35",
                                       "family": "1", "ok": True,
                                       "exit_code": 0}
    assert doc["data"]["items"][1]["ok"] is False
    assert doc["data"]["items"][1]["exit_code"] == 1
    assert "[batch 2/2] FAILED" in err


def test_batch_json_all_success_rc0(batch_sandbox):
    """Every item succeeds: rc 0, ok true."""
    orig = cs.run_install
    cs.run_install = lambda **kw: 0
    try:
        rc, out, err = capture(cs.run_batch, model_keys=["local/q35"],
                               dry_run=True, json_mode=True)
    finally:
        cs.run_install = orig
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "batch"
    assert doc["data"]["total"] == 1 and doc["data"]["failed"] == 0


def test_batch_json_all_families_empty_plan(batch_sandbox):
    """--all-families with no matching models: rc 0, items []."""
    orig = cs.caplift_json
    cs.caplift_json = lambda caplift, lms, *extra: \
        {"availableModels": [], "wrappedModels": []}
    try:
        rc, out, err = capture(cs.run_batch, all_families=True,
                               dry_run=True, json_mode=True)
    finally:
        cs.caplift_json = orig
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True
    assert doc["data"]["total"] == 0 and doc["data"]["items"] == []


def test_batch_json_early_error_unknown_family(batch_sandbox):
    """Unknown pinned family: error envelope, empty items, rc 1."""
    rc, out, err = capture(cs.run_batch, model_keys="local/q35",
                           family="9", dry_run=True, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "batch"
    assert doc["error"] and "unknown family" in doc["error"]["message"]
    assert doc["data"]["items"] == []


def test_batch_json_item_systemexit_envelope(batch_sandbox):
    """A run_install item dying with SystemExit (env-file error, failed
    download) must still yield the envelope in JSON mode -- and must
    still propagate in text mode."""
    def dying_install(**kw):
        raise SystemExit("ERROR: --env-file not found: x")

    orig = cs.run_install
    cs.run_install = dying_install
    try:
        rc, out, err = capture(cs.run_batch, model_keys=["local/q35"],
                               dry_run=True, json_mode=True)
        doc = parse_envelope(out)
        assert rc == 1 and doc["ok"] is False and doc["mode"] == "batch"
        assert doc["error"] and "env-file" in doc["error"]["message"]
        # Text mode: SystemExit propagates unchanged (loud failure).
        with pytest.raises(SystemExit):
            capture(cs.run_batch, model_keys=["local/q35"], dry_run=True)
    finally:
        cs.run_install = orig


def test_install_json_model_key_batch_combo(batch_sandbox):
    """run_install direct caller: --model-key + --batch with json_mode
    emits the batch error envelope and returns 1."""
    rc, out, err = capture(cs.run_install, model_key="local/y",
                           batch="local/x", json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is False and doc["mode"] == "batch"
    assert doc["error"] and "cannot be combined" in doc["error"]["message"]
    assert doc["data"]["items"] == []


def test_install_plain_json_guard_no_stdout(batch_sandbox):
    """A plain (non-batch) install with json_mode fails loudly on stderr
    with EMPTY stdout (rc 2); main() rejects the combo even earlier."""
    rc, out, err = capture(cs.run_install, family="2",
                           model_key="local/y", json_mode=True)
    assert rc == 2
    assert out == "", "plain install --json must not write stdout"
    assert "ERROR" in err


# --------------------------------------------------------------------------
# text mode is unchanged
# --------------------------------------------------------------------------

def test_text_mode_stdout_is_human_not_json(sandbox):
    """Without json_mode the same sandbox prints human text on stdout."""
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-3",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    attach(sandbox, "local/wrap-3")

    rc, out, err = capture(cs.run_verify)
    assert rc == 0
    assert "[verify] 1/1 wrapper(s) verified" in out
    with pytest.raises(json.JSONDecodeError):
        json.loads(out)


# --------------------------------------------------------------------------
# CLI surface: --help documents --json; invalid combos fail loudly with
# empty stdout. These subprocess calls die in argument validation before
# any run starts, so they touch nothing (no config, no network).
# --------------------------------------------------------------------------

def test_help_documents_json():
    r = subprocess.run([sys.executable, str(SCRIPT), "--help"],
                       capture_output=True, text=True, timeout=60,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "--json" in r.stdout


@pytest.mark.parametrize("argv,needle", [
    (["--json", "--uninstall"], "cannot be combined with --uninstall"),
    (["--json", "--tui"], "cannot be combined with --tui"),
    (["--json"], "--json needs one of"),
    (["--json", "--batch", "local/x", "--model-key", "local/y"],
     "cannot be combined with --batch/--all-families"),
])
def test_invalid_combos_fail_loudly_empty_stdout(argv, needle):
    r = subprocess.run([sys.executable, str(SCRIPT), *argv],
                       capture_output=True, text=True, timeout=120,
                       encoding="utf-8", errors="replace")
    assert r.returncode != 0, "must fail loudly: %s" % (argv,)
    assert needle in r.stderr, (argv, r.stderr[-300:])
    assert r.stdout == "", "%s wrote to stdout: %r" % (argv, r.stdout[-200:])