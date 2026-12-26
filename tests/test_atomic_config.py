"""Tests for atomic config writes with backup-then-restore (round 57).

Hermetic: every config path lives under pytest's tmp_path; os.replace /
os.fsync are monkeypatched to simulate crashes; no network, no caplift, no
LM Studio, no writes outside the temp dir.
"""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import caplift_setup as cs  # noqa: E402


def _bak(path):
    return Path(str(path) + ".bak")


def _tmp_files(directory):
    return sorted(directory.glob("*.tmp"))


# --- atomic write replaces cleanly -----------------------------------------

def test_atomic_write_replaces_cleanly(tmp_path):
    """Fresh write, then a rewrite: new content lands, .bak holds the old."""
    p = tmp_path / "cfg" / "local" / "m.json"  # parent dirs do not exist yet
    cs.write_config_atomic(p, '{"a": 1}')
    assert p.exists(), "write_config_atomic must create missing parent dirs"
    assert p.read_text(encoding="utf-8") == '{"a": 1}'
    assert not _bak(p).exists(), "first write (no prior file) must not make a .bak"
    assert _tmp_files(tmp_path / "cfg" / "local") == []

    cs.write_config_atomic(p, '{"a": 2}')
    assert p.read_text(encoding="utf-8") == '{"a": 2}'
    assert _bak(p).read_text(encoding="utf-8") == '{"a": 1}', \
        ".bak must snapshot the pre-write config"
    assert _tmp_files(tmp_path / "cfg" / "local") == [], "stray .tmp left behind"


def test_atomic_write_without_backup(tmp_path):
    """backup=False never creates a .bak, even on rewrites."""
    p = tmp_path / "nobak.json"
    cs.write_config_atomic(p, '{"x": 1}', backup=False)
    cs.write_config_atomic(p, '{"x": 2}', backup=False)
    assert p.read_text(encoding="utf-8") == '{"x": 2}'
    assert not _bak(p).exists(), "backup=False must not create a .bak"


def test_atomic_write_is_byte_identical_to_legacy(tmp_path):
    """Same bytes the old Path.write_text() path produced (newline rules)."""
    text = json.dumps({"preset": "", "operation": {"fields": []},
                       "load": {"fields": []}}, indent=2, ensure_ascii=False)
    old = tmp_path / "old.json"
    old.write_text(text, encoding="utf-8")
    new = tmp_path / "new.json"
    cs.write_config_atomic(new, text)
    assert new.read_bytes() == old.read_bytes(), \
        "atomic write must be byte-identical to the legacy write_text path"


# --- crash mid-write leaves old config intact ------------------------------

def test_crash_at_commit_leaves_old_config_intact(tmp_path, monkeypatch):
    """os.replace failing (Windows-style lock) must not corrupt the config."""
    p = tmp_path / "m.json"
    cs.write_config_atomic(p, '{"a": 1}')
    cs.write_config_atomic(p, '{"a": 2}')  # .bak now holds '{"a": 1}'
    before = p.read_bytes()

    def boom(src, dst):
        raise PermissionError("[WinError 5] Access is denied (simulated)")

    monkeypatch.setattr(cs.os, "replace", boom)
    with pytest.raises(PermissionError):
        cs.write_config_atomic(p, '{"a": 3}')

    assert p.read_bytes() == before, \
        f"failed write corrupted the config: {p.read_bytes()!r}"
    assert _bak(p).read_bytes() == before, \
        ".bak must stay as the last-known-good snapshot"
    assert _tmp_files(tmp_path) == [], "failed write left a stray .tmp file"


def test_crash_before_commit_leaves_old_config_intact(tmp_path, monkeypatch):
    """fsync failing mid-write: the target is never touched at all."""
    p = tmp_path / "m.json"
    cs.write_config_atomic(p, '{"a": 1}')
    before = p.read_bytes()

    def boom(fd):
        raise OSError("[Errno 5] Input/output error (simulated)")

    monkeypatch.setattr(cs.os, "fsync", boom)
    with pytest.raises(OSError):
        cs.write_config_atomic(p, '{"a": 2}')

    assert p.read_bytes() == before, \
        f"pre-commit crash corrupted the config: {p.read_bytes()!r}"
    assert _tmp_files(tmp_path) == [], "pre-commit crash left a stray .tmp file"


def test_non_sharing_errors_are_not_retried(tmp_path, monkeypatch):
    """A real OSError (not a Windows sharing violation) raises immediately."""
    p = tmp_path / "m.json"
    cs.write_config_atomic(p, '{"a": 1}')
    attempts = {"n": 0}

    def hard_fail(src, dst):
        attempts["n"] += 1
        raise OSError("[Errno 28] No space left on device")

    monkeypatch.setattr(cs.os, "replace", hard_fail)
    with pytest.raises(OSError):
        cs.write_config_atomic(p, '{"a": 2}')
    assert attempts["n"] == 1, "non-PermissionError must not be retried"
    assert p.read_text(encoding="utf-8") == '{"a": 1}'


# --- .bak restore path ------------------------------------------------------

def test_bak_restore_then_heal(tmp_path, monkeypatch):
    """After a failed rewrite the .bak restores the config; a later write heals."""
    p = tmp_path / "m.json"
    cs.write_config_atomic(p, '{"v": 1}')
    cs.write_config_atomic(p, '{"v": 2}')  # .bak holds '{"v": 1}'
    before = p.read_bytes()

    def boom(src, dst):
        raise PermissionError("[WinError 5] Access is denied (simulated)")

    monkeypatch.setattr(cs.os, "replace", boom)
    with pytest.raises(PermissionError):
        cs.write_config_atomic(p, '{"v": 3}')
    monkeypatch.undo()

    assert p.read_bytes() == before, "restore did not bring back the old config"
    assert _bak(p).read_bytes() == before, \
        "restore must NOT re-rotate the .bak (it stays last-known-good)"
    # The heal: a successful write after the failure rotates normally.
    cs.write_config_atomic(p, '{"v": 4}')
    assert p.read_text(encoding="utf-8") == '{"v": 4}'
    assert _bak(p).read_text(encoding="utf-8") == '{"v": 2}', \
        "healed write must snapshot its own pre-write state"


@pytest.mark.skipif(os.name != "nt",
                    reason="the retry only applies to Windows sharing locks")
def test_transient_windows_lock_is_retried(tmp_path, monkeypatch):
    """Two transient PermissionErrors, then success: the write lands."""
    p = tmp_path / "m.json"
    cs.write_config_atomic(p, '{"a": 1}')
    real = os.replace
    attempts = {"n": 0}

    def transient(src, dst):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise PermissionError("[WinError 5] Access is denied")
        real(src, dst)

    monkeypatch.setattr(cs.os, "replace", transient)
    cs.write_config_atomic(p, '{"a": 2}')
    assert attempts["n"] == 3, f"expected 3 attempts, got {attempts['n']}"
    assert p.read_text(encoding="utf-8") == '{"a": 2}'


# --- existing attach behavior unchanged -------------------------------------

JINJA_CRLF = "{#- t -#}\r\nhello\r\n"


def test_attach_behavior_unchanged(tmp_path):
    """attach_template keeps its exact contract through the atomic path."""
    cfg_root = tmp_path / "cfg"
    jinja = tmp_path / "tpl.jinja"
    jinja.write_text(JINJA_CRLF, encoding="utf-8")  # CRLF source

    out = cs.attach_template(cfg_root, "local/swiftfly-qwen4-35b-a3b", jinja)
    p = Path(out)
    assert p.exists(), f"config not written at {out}"
    data = json.loads(p.read_text(encoding="utf-8"))
    fields = data.get("load", {}).get("fields", [])
    pt = [f for f in fields if f.get("key") == "llm.load.promptTemplate"]
    assert len(pt) == 1, f"expected 1 promptTemplate field, got {len(pt)}"
    tpl = pt[0]["value"]["jinjaPromptTemplate"]["template"]
    assert "\r\n" not in tpl, "template must be stored with LF newlines"
    assert "hello" in tpl

    # idempotent: a second call must not duplicate the field
    first_bytes = p.read_bytes()
    cs.attach_template(cfg_root, "local/swiftfly-qwen4-35b-a3b", jinja)
    data2 = json.loads(p.read_text(encoding="utf-8"))
    pt2 = [f for f in data2.get("load", {}).get("fields", [])
           if f.get("key") == "llm.load.promptTemplate"]
    assert len(pt2) == 1, f"second call duplicated the field: {len(pt2)}"
    # the rewrite snapshot holds the first attached config
    assert _bak(p).read_bytes() == first_bytes

    # unrelated fields survive the atomic rewrite
    data = json.loads(p.read_text(encoding="utf-8"))
    data["load"]["fields"].append({"key": "llm.load.sentinel", "value": 1})
    p.write_text(json.dumps(data), encoding="utf-8")
    cs.attach_template(cfg_root, "local/swiftfly-qwen4-35b-a3b", jinja)
    keys = [f.get("key") for f in
            json.loads(p.read_text(encoding="utf-8"))["load"]["fields"]]
    assert "llm.load.sentinel" in keys, f"attach dropped unrelated fields: {keys}"

    # detach through the atomic path: field removed, others kept
    assert cs.detach_template(cfg_root, "local/swiftfly-qwen4-35b-a3b") is True
    keys = [f.get("key") for f in
            json.loads(p.read_text(encoding="utf-8"))["load"]["fields"]]
    assert "llm.load.promptTemplate" not in keys, "detach left the field"
    assert "llm.load.sentinel" in keys, "detach dropped unrelated fields"
    # idempotent detach: nothing to remove -> False
    assert cs.detach_template(cfg_root, "local/swiftfly-qwen4-35b-a3b") is False


def test_failed_attach_keeps_config_verifiable(tmp_path, monkeypatch):
    """A crash mid re-attach leaves the config byte-identical and verifying."""
    cfg_root = tmp_path / "cfg"
    jinja = tmp_path / "tpl.jinja"
    jinja.write_text(JINJA_CRLF, encoding="utf-8")
    out = cs.attach_template(cfg_root, "local/wrap-1", jinja)
    p = Path(out)
    before = p.read_bytes()

    def boom(src, dst):
        raise PermissionError("[WinError 5] Access is denied (simulated)")

    monkeypatch.setattr(cs.os, "replace", boom)
    with pytest.raises(PermissionError):
        cs.attach_template(cfg_root, "local/wrap-1", jinja)
    monkeypatch.undo()

    assert p.read_bytes() == before, "failed re-attach corrupted the config"
    ok, detail = cs.verify_attachment(p, jinja)
    assert ok, f"config no longer verifies after failed re-attach: {detail}"


def test_registry_rewrite_is_atomic(tmp_path, monkeypatch):
    """The uninstall registry rewrite is atomic and crash-safe too."""
    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps({"wrappedModels": [
        {"modelKey": "local/gone-1", "wrapperModelId": "local/w-1"}]}),
        encoding="utf-8")
    monkeypatch.setattr(cs, "CAPLIFT_REGISTRY", reg)

    removed, err = cs._registry_remove(["local/gone-1"])
    assert removed == 1 and err is None, f"{removed}, {err}"
    assert json.loads(reg.read_text(encoding="utf-8"))["wrappedModels"] == []
    assert _bak(reg).exists(), "registry rewrite made no .bak"

    # failed rewrite: registry intact, error reported, no crash
    reg.write_text(json.dumps({"wrappedModels": [
        {"modelKey": "local/gone-2", "wrapperModelId": "local/w-2"}]}),
        encoding="utf-8")
    before = reg.read_bytes()

    def boom(src, dst):
        raise PermissionError("[WinError 5] Access is denied (simulated)")

    monkeypatch.setattr(cs.os, "replace", boom)
    removed, err = cs._registry_remove(["local/gone-2"])
    assert removed == 0 and err and "could not rewrite registry" in err, err
    assert reg.read_bytes() == before, "failed registry rewrite corrupted it"
    assert _tmp_files(tmp_path) == [], "failed registry rewrite left a .tmp"