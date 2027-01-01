"""Tests for restore-on-failed-attach in do_attach (round 66).

Hermetic: every config path lives under pytest's tmp_path; the seams
(lookup_wrapper_key, CFG_ROOT, attach_template, shutil.copy2) are faked
with monkeypatch; no network, no caplift, no LM Studio, no writes outside
the temp dir.

Scenario shape:
  1. A real attach_template call seeds the wrapper config.
  2. A second real attach_template call rotates a .bak snapshot that holds
     the pre-attach config bytes (write_config_atomic behavior).
  3. do_attach then runs with a fake attach_template that lands a
     field-less config (LM Studio clobbered it), so verify_attachment
     fails and do_attach must restore the config from the .bak.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import caplift_setup as cs  # noqa: E402


def _bak(path):
    return Path(str(path) + ".bak")


def _clobbering_attach(real_attach):
    """Fake attach: run the real attach, then strip the template field."""
    def fake(cfg_root, model_key, jinja_path):
        p = real_attach(cfg_root, model_key, jinja_path)
        data = json.loads(Path(p).read_text(encoding="utf-8"))
        data["load"]["fields"] = []  # simulate LM Studio clobbering
        Path(p).write_text(json.dumps(data), encoding="utf-8")
        return p
    return fake


def _fieldless_attach(cfg_root, model_key, jinja_path):
    """Fake attach that never touches copy2: writes a field-less config."""
    if "/" in model_key:
        owner, name = model_key.split("/", 1)
    else:
        owner, name = "local", model_key
    p = Path(cfg_root) / owner / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"preset": "", "operation": {"fields": []},
                             "load": {"fields": []}}), encoding="utf-8")
    return str(p)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Temp CFG_ROOT + wrapper lookup; real attach_template for seeding."""
    jinja = tmp_path / "tpl.jinja"
    jinja.write_text("{#- t -#}\r\nhello\r\n", encoding="utf-8")
    monkeypatch.setattr(cs, "lookup_wrapper_key", lambda mk: "local/wrap-1")
    monkeypatch.setattr(cs, "CFG_ROOT", tmp_path / "cfg")
    return {"root": tmp_path, "jinja": jinja,
            "cfg": tmp_path / "cfg" / "local" / "wrap-1.json"}


def _seed_with_bak(sandbox):
    """Two real attaches with DIFFERENT templates.

    After this: .bak holds the first attach's config bytes (the
    pre-attach snapshot) and the config holds the second attach's
    (different) bytes, so a restore is byte-observable.
    """
    cfg_root = sandbox["root"] / "cfg"
    cs.attach_template(cfg_root, "local/wrap-1", sandbox["jinja"])
    jinja_b = sandbox["root"] / "tpl_b.jinja"
    jinja_b.write_text("{#- b -#}\r\nsecond template\r\n", encoding="utf-8")
    cs.attach_template(cfg_root, "local/wrap-1", jinja_b)
    pre_bytes = _bak(sandbox["cfg"]).read_bytes()  # first attach's bytes
    assert _bak(sandbox["cfg"]).exists(), "precondition: .bak must exist"
    assert sandbox["cfg"].read_bytes() != pre_bytes, \
        "precondition: .bak and config must differ for a visible restore"
    return pre_bytes


# --- (a) verify fails + .bak exists -> config restored ----------------------

def test_failed_verify_restores_from_bak(sandbox, monkeypatch, capsys):
    """Clobbered re-attach: config bytes go back to the pre-attach content.

    The clobbering fake runs the real attach_template once, which rotates
    the .bak to the config state right before the failed attach; the
    restore must copy those bytes back WITHOUT re-rotating the .bak.
    """
    _seed_with_bak(sandbox)
    cfg = sandbox["cfg"]
    pre_bytes = cfg.read_bytes()  # config state right before the failed attach
    real_attach = cs.attach_template
    monkeypatch.setattr(cs, "attach_template",
                        _clobbering_attach(real_attach))
    res = cs.do_attach("local/target", sandbox["jinja"])
    assert res is False, "failed verify must return False"
    txt = capsys.readouterr().out
    assert cfg.read_bytes() == pre_bytes, \
        "config not restored to pre-attach bytes after failed verify"
    assert _bak(cfg).read_bytes() == pre_bytes, \
        ".bak was re-rotated during restore (must stay last-known-good)"
    assert "restored" in txt, f"restore line not printed: {txt}"
    assert "WARNING" in txt and "manual fallback" in txt, txt
    assert "[attach] OK" not in txt, "OK printed despite failed verification"


def test_restored_config_fails_verification_again(sandbox, monkeypatch):
    """The restored (pre-attach) config no longer verifies: no false OK."""
    _seed_with_bak(sandbox)
    real_attach = cs.attach_template
    monkeypatch.setattr(cs, "attach_template",
                        _clobbering_attach(real_attach))
    cs.do_attach("local/target", sandbox["jinja"])
    ok, _detail = cs.verify_attachment(str(sandbox["cfg"]), sandbox["jinja"])
    assert ok is False, "restored config unexpectedly verifies"


# --- (b) verify fails + no .bak -> config stays as written ------------------

def test_failed_verify_without_bak_leaves_config(sandbox, monkeypatch, capsys):
    """First-ever attach clobbered: no .bak exists, config stays as written."""
    cs.attach_template(sandbox["root"] / "cfg", "local/wrap-1", sandbox["jinja"])
    cfg = sandbox["cfg"]
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["load"]["fields"] = []
    cfg.write_text(json.dumps(data), encoding="utf-8")
    assert not _bak(cfg).exists(), "precondition: first attach has no .bak"
    written = cfg.read_bytes()
    monkeypatch.setattr(cs, "attach_template", _fieldless_attach)
    res = cs.do_attach("local/target", sandbox["jinja"])
    assert res is False, "failed verify must return False"
    txt = capsys.readouterr().out
    assert cfg.read_bytes() == written, \
        "config changed despite no .bak to restore from"
    assert "restored" not in txt, \
        f"restore line printed with no .bak: {txt}"
    assert "WARNING" in txt and "manual fallback" in txt, txt
    assert "[attach] OK" not in txt, txt


# --- (c) verify succeeds -> no restore, returns True ------------------------

def test_successful_attach_no_restore(sandbox, monkeypatch, capsys):
    """Happy path: True, OK printed, no restore line, .bak not re-copied."""
    _seed_with_bak(sandbox)  # .bak = template A bytes, config = template B
    cfg = sandbox["cfg"]
    cfg_before = cfg.read_bytes()  # template B bytes
    res = cs.do_attach("local/target", sandbox["jinja"])  # attaches template A
    assert res is True, "successful attach must return True"
    txt = capsys.readouterr().out
    assert "[attach] OK" in txt, txt
    assert "WARNING" not in txt, txt
    assert "restored" not in txt, \
        f"restore line printed on the success path: {txt}"
    # The attached template is template A ("hello"), not the restored .bak.
    data = json.loads(cfg.read_text(encoding="utf-8"))
    pt = [f for f in data["load"]["fields"]
          if f.get("key") == "llm.load.promptTemplate"]
    assert len(pt) == 1, "template field missing after successful attach"
    assert "hello" in pt[0]["value"]["jinjaPromptTemplate"]["template"], \
        "success path attached the wrong template"
    # Normal rotation only: .bak now holds the pre-do_attach config (template
    # B), and the config holds the newly attached template A. A stray restore
    # would have made the config equal to the .bak bytes.
    assert _bak(cfg).read_bytes() == cfg_before, \
        ".bak was not rotated to the pre-do_attach config"
    assert cfg.read_bytes() != _bak(cfg).read_bytes(), \
        "config equals .bak: a restore ran on the success path"


# --- (d) verify_attachment raises + .bak exists -> restored, never raises --

def test_verify_raises_with_bak_restores(sandbox, monkeypatch):
    """verify_attachment raising: do_attach restores the .bak, returns False."""
    pre_bytes = _seed_with_bak(sandbox)
    monkeypatch.setattr(cs, "attach_template", _fieldless_attach)

    def raiser(cfg_path, jinja_path):
        raise RuntimeError("simulated verify crash")

    monkeypatch.setattr(cs, "verify_attachment", raiser)
    res = cs.do_attach("local/target", sandbox["jinja"])  # must not raise
    assert res is False, "raising verify must return False"
    assert sandbox["cfg"].read_bytes() == pre_bytes, \
        "config not restored after verify_attachment raised"


def test_verify_raises_without_bak_no_restore(sandbox, monkeypatch):
    """verify_attachment raising with no .bak: nothing restored, still False."""
    cs.attach_template(sandbox["root"] / "cfg", "local/wrap-1", sandbox["jinja"])
    cfg = sandbox["cfg"]
    written = cfg.read_bytes()
    assert not _bak(cfg).exists(), "precondition: no .bak"

    def raiser(cfg_path, jinja_path):
        raise RuntimeError("simulated verify crash")

    monkeypatch.setattr(cs, "verify_attachment", raiser)
    res = cs.do_attach("local/target", sandbox["jinja"])  # must not raise
    assert res is False
    assert cfg.read_bytes() == written, "config changed with no .bak present"


# --- attach_template raising: never raises out, out=None so no restore -----

def test_attach_raises_never_escapes(sandbox, monkeypatch, capsys):
    """attach_template raising: do_attach returns False and never raises.

    The attach write never landed, so out is None and no restore is
    attempted; the config stays exactly as it was.
    """
    _seed_with_bak(sandbox)
    cfg = sandbox["cfg"]
    before = cfg.read_bytes()
    pre_bytes = _bak(cfg).read_bytes()  # untouched .bak snapshot

    def raiser(cfg_root, model_key, jinja_path):
        raise RuntimeError("simulated attach crash")

    monkeypatch.setattr(cs, "attach_template", raiser)
    res = cs.do_attach("local/target", sandbox["jinja"])  # must not raise
    assert res is False, "raising attach must return False"
    txt = capsys.readouterr().out
    assert "WARNING" in txt and "manual fallback" in txt, txt
    assert "restored" not in txt, \
        f"restore attempted with no config path (out is None): {txt}"
    assert cfg.read_bytes() == before, \
        "config changed even though the attach write never landed"
    assert _bak(cfg).read_bytes() == pre_bytes, \
        ".bak changed when no restore was attempted"


# --- (e) restore itself fails -> WARNING printed, never raises, False -------

def test_restore_failure_prints_warning_and_returns_false(
        sandbox, monkeypatch, capsys):
    """copy2 raising during restore: warning line, False, no exception."""
    _seed_with_bak(sandbox)
    monkeypatch.setattr(cs, "attach_template", _fieldless_attach)

    def boom(src, dst):
        raise OSError("[Errno 5] Input/output error (simulated)")

    monkeypatch.setattr(cs.shutil, "copy2", boom)
    res = cs.do_attach("local/target", sandbox["jinja"])  # must not raise
    assert res is False, "failed restore must still return False"
    txt = capsys.readouterr().out
    assert "restore" in txt and "WARNING" in txt, \
        f"restore-failure warning not printed: {txt}"
    assert "manual fallback" in txt, txt
    assert "[attach] OK" not in txt, txt


def test_restore_failure_does_not_swallow_other_failures(
        sandbox, monkeypatch):
    """The restore OSError must not propagate out of do_attach."""
    _seed_with_bak(sandbox)
    monkeypatch.setattr(cs, "attach_template", _fieldless_attach)

    def boom(src, dst):
        raise OSError("[Errno 5] Input/output error (simulated)")

    monkeypatch.setattr(cs.shutil, "copy2", boom)
    try:
        res = cs.do_attach("local/target", sandbox["jinja"])
    except OSError:
        pytest.fail("do_attach must never raise on restore failure")
    assert res is False