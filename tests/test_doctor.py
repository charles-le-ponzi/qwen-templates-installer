"""Tests for the --doctor health-check mode (round 53).

The contract under test:

  - run_doctor() runs a grouped pass/warn/fail checklist over six areas:
    registry, hub-cache, wrapper-attach, config-validity, pack-revisions
    and installer-ver. Each check carries a name, one-line detail and a
    fix suggestion where actionable.
  - Exit codes: 0 when no check failed (warnings allowed), 1 on any
    fail. An available update is a WARN, never a fail.
  - Read-only: the sandbox is byte-identical after every run; a broken
    probe degrades to a fail/warn record, never a crash.
  - --json: one envelope {ok, mode, data, error} on stdout (one line,
    pure JSON), prose on stderr, exit codes preserved. data carries
    checks, counts and total; the counts match the rendered summary.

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

JINJA_TEXT = "{#- t, 测试 -#}\nhello {{ name }}\n"

FAM2_SUBDIR = "qwen4-35b-a3b"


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


def install_pack(hub, subdir=FAM2_SUBDIR, revision=1):
    """Write a complete fake pack dir; return the pack path."""
    pd = hub / "ponzles" / subdir
    pd.mkdir(parents=True, exist_ok=True)
    for f in cs.PACK_FILES:
        body = (json.dumps({"type": "hub", "revision": revision})
                if f == "manifest.json" else "model: fake\n")
        (pd / f).write_text(body, encoding="utf-8")
    return pd


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Sandbox every module-level path doctor touches; fake the network.

    state.upstream_revision / state.offline / state.installer_tag script
    the fake http_get. state.offline makes every fetch raise URLError.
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

    state = SimpleNamespace(upstream_revision=1, offline=False,
                            installer_tag=None, manifest_bytes=None)

    def fake_http_get(url, token=None, as_bytes=True):
        if state.offline:
            raise urllib.error.URLError("simulated offline")
        if url.endswith("/manifest.json"):
            body = state.manifest_bytes or json.dumps(
                {"type": "hub", "revision": state.upstream_revision}
            ).encode("utf-8")
            return body if as_bytes else body.decode("utf-8")
        if url == cs.SELF_UPDATE_API:
            tag = state.installer_tag or ("v" + cs.INSTALLER_VERSION)
            body = json.dumps({"tag_name": tag}).encode("utf-8")
            return body if as_bytes else body.decode("utf-8")
        raise AssertionError("unexpected fetch: " + url)

    monkeypatch.setattr(cs, "http_get", fake_http_get)
    return SimpleNamespace(root=tmp_path, hub=hub, cfg_root=cfg_root,
                           caplift_dir=caplift_dir, reg_path=reg_path,
                           state=state)


def write_registry(sandbox, entries):
    sandbox.reg_path.write_text(
        json.dumps({"wrappedModels": entries}), encoding="utf-8")


def attach_wrapper(sandbox, wrapper_key="local/wrap-1",
                   template=JINJA_TEXT, subdir=FAM2_SUBDIR):
    """Cache the jinja and attach it, like a real install run would."""
    j = sandbox.caplift_dir / ("chat_template-%s.jinja" % subdir)
    j.write_text(template, encoding="utf-8")
    return cs.attach_template(sandbox.cfg_root, wrapper_key, j)


def healthy_install(sandbox):
    """One family pack + one registry entry + attached template."""
    install_pack(sandbox.hub)
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-1",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    attach_wrapper(sandbox)


def tamper(sandbox, wrapper_key="local/wrap-1"):
    """Clobber the attached template so the attach check fails."""
    p = sandbox.cfg_root / "local" / (wrapper_key.split("/", 1)[1] + ".json")
    data = json.loads(p.read_text(encoding="utf-8"))
    for f in data["load"]["fields"]:
        if f.get("key") == "llm.load.promptTemplate":
            f["value"]["jinjaPromptTemplate"]["template"] = "clobbered"
    p.write_text(json.dumps(data), encoding="utf-8")


def statuses(out):
    """Map check name -> status from the rendered [doctor] lines.

    Rendered lines look like: '[doctor]   [PASS] name: detail'. The
    [doctor] prefix is skipped; only the status marker lines count (fix
    lines and group headers carry no marker).
    """
    result = {}
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("[doctor]"):
            continue
        line = line[len("[doctor]"):].strip()
        for mark, status in (("PASS", "pass"), ("WARN", "warn"),
                             ("FAIL", "fail")):
            if line.startswith("[%s]" % mark):
                rest = line.split("]", 1)[1].strip()
                name, _, _detail = rest.partition(":")
                result[name.strip()] = status
                break
    return result


# --------------------------------------------------------------------------
# healthy install: all pass, rc 0
# --------------------------------------------------------------------------

def test_doctor_healthy_all_pass_rc0(sandbox):
    """Complete install: every check passes and rc is 0."""
    healthy_install(sandbox)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    st = statuses(out)
    assert st["registry"] == "pass"
    assert st["packs-" + FAM2_SUBDIR] == "pass"
    assert st["local/good-1"] == "pass"  # config-validity AND wrapper-attach
    assert st[FAM2_SUBDIR] == "pass"     # pack-revisions
    assert st["installer"] == "pass"
    assert "6 pass, 0 warn, 0 fail" in out
    assert "RESULT: OK - install is healthy" in out
    # every check line carries the group marker and the [doctor] prefix
    assert "[doctor] registry:" in out
    assert "[doctor] hub-cache:" in out
    assert "[doctor] pack-revisions:" in out
    assert "[doctor] installer-ver:" in out


def test_doctor_healthy_json_counts_match_rendered(sandbox):
    """--json counts match the rendered summary line exactly."""
    healthy_install(sandbox)
    rc, out, err = capture(cs.run_doctor, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True and doc["mode"] == "doctor"
    assert doc["error"] is None
    data = doc["data"]
    assert data["counts"] == {"pass": 6, "warn": 0, "fail": 0}
    assert data["total"] == len(data["checks"]) == 6
    assert "6 pass, 0 warn, 0 fail" in err
    # prose went to stderr, not stdout
    assert "[doctor]" not in out
    assert "[doctor]" in err


# --------------------------------------------------------------------------
# fail cases: rc 1
# --------------------------------------------------------------------------

def test_doctor_tampered_attach_fails_rc1(sandbox):
    """Clobbered template: wrapper-attach FAILS, rc 1, fix line printed."""
    healthy_install(sandbox)
    tamper(sandbox)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "[FAIL] local/good-1" in out
    assert "mismatch" in out
    assert "fix:" in out
    assert "RESULT: FAIL" in out


def test_doctor_missing_registry_fails_rc1(sandbox):
    """No registry at all: registry FAILS, rc 1, other checks still run."""
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "[FAIL] registry: registry not found" in out
    # hub-cache degrades to a warn (nothing installed, nothing resolved)
    assert "[WARN] packs:" in out
    assert "RESULT: FAIL" in out


def test_doctor_corrupt_registry_fails_rc1(sandbox):
    """Registry that is not JSON: registry FAILS, rc 1, no crash."""
    sandbox.reg_path.write_text("{not json", encoding="utf-8")
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "[FAIL] registry:" in out


def test_doctor_registry_not_object_fails_rc1(sandbox):
    """Registry JSON that is not a registry object: FAIL, rc 1."""
    sandbox.reg_path.write_text(json.dumps(["wrappedModels"]),
                                encoding="utf-8")
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "[FAIL] registry:" in out


def test_doctor_missing_pack_file_fails_rc1(sandbox):
    """A pack file deleted from the hub cache: hub-cache FAILS, rc 1."""
    install_pack(sandbox.hub)
    (sandbox.hub / "ponzles" / FAM2_SUBDIR / "model.yaml").unlink()
    write_registry(sandbox, [])
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "[FAIL] packs-" + FAM2_SUBDIR in out
    assert "missing pack file(s): model.yaml" in out
    assert "--family 2" in out  # the fix line names the family


def test_doctor_missing_config_fails_rc1(sandbox):
    """Registry entry whose config file was never written: both the
    config-validity and the wrapper-attach check FAIL, rc 1."""
    healthy_install(sandbox)
    (sandbox.cfg_root / "local" / "wrap-1.json").unlink()
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "config not found" in out
    assert "RESULT: FAIL" in out


def test_doctor_corrupt_config_fails_rc1(sandbox):
    """Unparseable config JSON: config-validity FAILS, rc 1, no crash."""
    healthy_install(sandbox)
    p = sandbox.cfg_root / "local" / "wrap-1.json"
    p.write_text("{broken", encoding="utf-8")
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "config unreadable/corrupt" in out


def test_doctor_entry_without_wrapper_id_fails_rc1(sandbox):
    """Registry entry with no wrapperModelId: both wrapper checks FAIL."""
    healthy_install(sandbox)
    write_registry(sandbox, [
        {"modelKey": "local/bad-1", "wrapperModelId": "",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "no wrapperModelId" in out


# --------------------------------------------------------------------------
# warn-only cases: rc 0 (warnings never flip the exit code)
# --------------------------------------------------------------------------

def test_doctor_offline_warn_only_rc0(sandbox):
    """Network unreachable: pack-revisions and installer-ver WARN, rc 0."""
    healthy_install(sandbox)
    sandbox.state.offline = True
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    assert "could not compare with upstream" in out
    assert "could not check" in out
    assert "RESULT: OK with warnings" in out
    assert "0 fail" in out


def test_doctor_pack_update_available_is_warn_rc0(sandbox):
    """Newer upstream revision: WARN with the update path, rc stays 0."""
    healthy_install(sandbox)
    sandbox.state.upstream_revision = 2  # local pack is revision 1
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    assert "[WARN] " + FAM2_SUBDIR in out
    assert "update available" in out
    assert "--update-packs" in out
    assert "RESULT: OK with warnings" in out


def test_doctor_installer_update_is_warn_rc0(sandbox):
    """Newer installer release: WARN, rc stays 0 (only fails block)."""
    healthy_install(sandbox)
    sandbox.state.installer_tag = "v99.0.0"
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    assert "[WARN] installer" in out
    assert "update available" in out
    assert "RESULT: OK with warnings" in out


def test_doctor_no_cached_jinja_warns_rc0(sandbox):
    """Attached template but no cached jinja on disk: WARN (content not
    compared), rc 0."""
    install_pack(sandbox.hub)
    write_registry(sandbox, [
        {"modelKey": "local/good-1", "wrapperModelId": "local/wrap-1",
         "targetDir": "", "baseModelId": "ponzles/qwen4-35b-a3b"}])
    # attach WITHOUT leaving a cached jinja behind
    j = sandbox.root / "tpl.jinja"
    j.write_text(JINJA_TEXT, encoding="utf-8")
    cs.attach_template(sandbox.cfg_root, "local/wrap-1", j)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    assert "content NOT compared" in out
    assert "[WARN] local/good-1" in out


def test_doctor_no_packs_installed_warns_rc0(sandbox):
    """Empty registry and empty hub: hub-cache WARNs, rc 0."""
    write_registry(sandbox, [])
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    assert "[WARN] packs:" in out
    assert "no family packs installed" in out


def test_doctor_registry_empty_but_valid_passes(sandbox):
    """Valid registry with zero entries: registry PASSES, rc 0."""
    write_registry(sandbox, [])
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0
    assert "[PASS] registry:" in out and "0 wrapper(s) tracked" in out


# --------------------------------------------------------------------------
# broken probes degrade to records, never crash
# --------------------------------------------------------------------------

def test_doctor_broken_revision_probe_is_fail_not_crash(sandbox, monkeypatch):
    """A probe that raises becomes a fail record; the run completes."""
    healthy_install(sandbox)

    def boom(_pack_dir):
        raise RuntimeError("probe exploded")

    monkeypatch.setattr(cs, "_read_local_pack", boom)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "revision probe failed" in out
    assert "probe exploded" in out


def test_doctor_broken_installer_probe_is_warn_not_crash(sandbox,
                                                          monkeypatch):
    """The installer probe raising becomes a WARN; rc stays 0."""
    healthy_install(sandbox)

    def boom():
        raise RuntimeError("release feed exploded")

    monkeypatch.setattr(cs, "_fetch_installer_release", boom)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0, out[-600:]
    assert "version probe failed" in out


def test_doctor_attach_probe_exception_is_fail_not_crash(sandbox,
                                                          monkeypatch):
    """verify_attachment() raising becomes a wrapper-attach FAIL record."""
    healthy_install(sandbox)

    def boom(cfg_path, jinja_path):
        raise RuntimeError("read-back exploded")

    monkeypatch.setattr(cs, "verify_attachment", boom)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert "attach probe failed" in out


# --------------------------------------------------------------------------
# --json envelope
# --------------------------------------------------------------------------

def test_doctor_json_fail_envelope(sandbox):
    """A failing check: ok false, fail count, pure JSON on one line."""
    healthy_install(sandbox)
    tamper(sandbox)
    rc, out, err = capture(cs.run_doctor, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 1 and doc["ok"] is (rc == 0) is False
    assert doc["mode"] == "doctor"
    assert doc["data"]["counts"]["fail"] == 1
    failed = [c for c in doc["data"]["checks"] if c["status"] == "fail"]
    assert failed and failed[0]["check"] == "local/good-1"
    assert failed[0].get("fix")
    assert "RESULT: FAIL" in err


def test_doctor_json_warn_counts(sandbox):
    """Offline run: counts carry the warns; rc 0 and ok true."""
    healthy_install(sandbox)
    sandbox.state.offline = True
    rc, out, err = capture(cs.run_doctor, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0 and doc["ok"] is True
    assert doc["data"]["counts"] == {"pass": 4, "warn": 2, "fail": 0}
    warned = {c["check"] for c in doc["data"]["checks"]
              if c["status"] == "warn"}
    assert warned == {FAM2_SUBDIR, "installer"}


def test_doctor_json_check_records_shape(sandbox):
    """Every record: group, check, status, detail; fix only when present."""
    healthy_install(sandbox)
    rc, out, err = capture(cs.run_doctor, json_mode=True)
    doc = parse_envelope(out)
    for c in doc["data"]["checks"]:
        assert {"group", "check", "status", "detail"} <= set(c)
        assert c["status"] in ("pass", "warn", "fail")
        assert isinstance(c["detail"], str) and c["detail"]
        if "fix" in c:
            assert isinstance(c["fix"], str) and c["fix"]
    groups = {c["group"] for c in doc["data"]["checks"]}
    assert groups == {"registry", "hub-cache", "config-validity",
                      "wrapper-attach", "pack-revisions", "installer-ver"}


def test_doctor_text_mode_stdout_is_human_not_json(sandbox):
    """Without json_mode the same sandbox prints human text on stdout."""
    healthy_install(sandbox)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0
    with pytest.raises(json.JSONDecodeError):
        json.loads(out)


# --------------------------------------------------------------------------
# read-only: the sandbox is byte-identical after every run
# --------------------------------------------------------------------------

def test_doctor_read_only_healthy(sandbox):
    """Healthy run: every byte of the sandbox unchanged afterwards."""
    healthy_install(sandbox)
    before = snapshot(sandbox.root)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 0
    assert snapshot(sandbox.root) == before, "doctor wrote files"


def test_doctor_read_only_fail_and_json_runs(sandbox):
    """Failing, JSON and offline runs are all read-only too."""
    healthy_install(sandbox)
    tamper(sandbox)
    before = snapshot(sandbox.root)
    rc, out, err = capture(cs.run_doctor)
    assert rc == 1
    assert snapshot(sandbox.root) == before
    # repair the attach, then an offline JSON run: still read-only
    attach_wrapper(sandbox)
    sandbox.state.offline = True
    before = snapshot(sandbox.root)
    rc, out, err = capture(cs.run_doctor, json_mode=True)
    doc = parse_envelope(out)
    assert rc == 0
    assert snapshot(sandbox.root) == before


# --------------------------------------------------------------------------
# CLI surface: --help documents --doctor; invalid combos fail loudly with
# empty stdout. These subprocess calls die in argument validation before
# any run starts, so they touch nothing (no config, no network).
# --------------------------------------------------------------------------

def test_help_documents_doctor():
    r = subprocess.run([sys.executable, str(SCRIPT), "--help"],
                       capture_output=True, text=True, timeout=60,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "--doctor" in r.stdout


@pytest.mark.parametrize("argv", [
    ["--doctor", "--uninstall"],
    ["--doctor", "--tui"],
    ["--doctor", "--verify"],
    ["--doctor", "--fix"],
    ["--doctor", "--check-updates"],
    ["--doctor", "--dry-run"],
    ["--doctor", "--batch", "local/x"],
    ["--doctor", "--all-families"],
])
def test_doctor_invalid_combos_fail_loudly(argv):
    r = subprocess.run([sys.executable, str(SCRIPT), *argv],
                       capture_output=True, text=True, timeout=120,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 2, "usage error must exit 2: %s" % (argv,)
    assert r.stdout == "", "%s wrote to stdout: %r" % (argv, r.stdout[-200:])
    assert "ERROR: --doctor cannot be combined" in r.stderr, r.stderr[-300:]


def test_json_needs_one_of_lists_doctor():
    r = subprocess.run([sys.executable, str(SCRIPT), "--json"],
                       capture_output=True, text=True, timeout=60,
                       encoding="utf-8", errors="replace")
    assert r.returncode != 0 and r.stdout == ""
    assert "--doctor" in r.stderr