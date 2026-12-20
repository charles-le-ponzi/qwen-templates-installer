"""Clean-machine install verification (round 37).

These tests simulate a fresh machine end to end. Every piece of state
lives in a temp dir: the LM Studio directory, the caplift registry, the
caplift dir, and the hub pack cache. The network is faked at the
http_get() seam, and the caplift binary is replaced by a small fake
that implements `list` and `wrap` against the sandbox registry.

The tests prove the full install path works from zero:
pack download -> wrap -> attach template -> verify passes.
They also prove --verify and --verify --fix work on the result,
that a re-run is safe, that uninstall cleans up, and that a CRLF
upstream template is normalized to LF in the config.

One test is marked xfail on purpose: it pins a product bug found by
this simulation (see its reason string). The bug is reported, not
fixed here, because caplift_setup.py is out of scope for this round.

No network. No writes outside the temp dir. No real LM Studio.
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import caplift_setup as cs  # noqa: E402

# --------------------------------------------------------------------------
# Fake machine data
# --------------------------------------------------------------------------

# Default jinja source: LF line endings, with non-ASCII text so the
# UTF-8 round trip (ensure_ascii=False) is covered too.
JINJA_TEXT = (
    "{#- fake pack template, 测试 -#}\n"
    "{%- if tools -%}\n"
    "<|im_start|>system\n"
    "You are a helpful assistant. 思考 uses tools.\n"
    "{%- endif -%}\n"
    "\n"
    "{%- for message in messages -%}\n"
    "<|im_start|>{{ message.role }}\n"
    "{{ message.content }}\n"
    "{%- endfor -%}\n"
)
JINJA_BYTES = JINJA_TEXT.encode("utf-8")
# A CRLF variant: some upstreams serve CRLF; the installer must store LF.
JINJA_BYTES_CRLF = JINJA_TEXT.replace("\n", "\r\n").encode("utf-8")

PACK_CONTENTS = {
    "model.yaml": b"# fake pack model.yaml\nname: fake-pack\n",
    "manifest.json": json.dumps({"revision": 1, "pack": "fake"}).encode("utf-8"),
    "README.md": b"# fake pack readme\n",
    "thumbnail.png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
}

# Two candidate GGUFs, one per family. The fake caplift lists them.
AVAILABLE_MODELS = [
    {"modelKey": "local/test-qwen4-35b-a3b",
     "displayName": "Test Qwen4 35B A3B",
     "architecture": "qwen4exp",
     "publisher": "tester",
     "path": "C:/models/test-qwen4-35b-a3b.gguf",
     "paramsString": "35B"},
    {"modelKey": "local/test-qwen3.8-27b",
     "displayName": "Test Qwen3.8 27B",
     "architecture": "qwen35",
     "publisher": "tester",
     "path": "C:/models/test-qwen3.8-27b.gguf",
     "paramsString": "27B"},
]

# The fake caplift binary. It reads three env vars set by the fixture:
#   CAPLIFT_FAKE_REGISTRY     - path of the sandbox registry JSON
#   CAPLIFT_FAKE_AVAILABLE    - path of the available-models JSON
#   CAPLIFT_FAKE_WRAPPER_ROOT - dir where wrapper model dirs are made
FAKE_CAPLIFT_PY = r'''
import json
import os
import shutil
import sys
from pathlib import Path

REG = Path(os.environ["CAPLIFT_FAKE_REGISTRY"])
AVAIL = Path(os.environ["CAPLIFT_FAKE_AVAILABLE"])
WRAP_ROOT = Path(os.environ["CAPLIFT_FAKE_WRAPPER_ROOT"])


def read_reg():
    try:
        return json.loads(REG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "wrappedModels": []}


def write_reg(reg):
    REG.parent.mkdir(parents=True, exist_ok=True)
    REG.write_text(json.dumps(reg, indent=2), encoding="utf-8")


def do_list(args):
    reg = read_reg()
    if "--available" in args:
        wrapped = {w.get("modelKey") for w in reg.get("wrappedModels", [])}
        models = [m for m in json.loads(AVAIL.read_text(encoding="utf-8"))
                  if m.get("modelKey") not in wrapped]
        print(json.dumps({"availableModels": models}))
    else:
        print(json.dumps({"wrappedModels": reg.get("wrappedModels", [])}))
    return 0


def do_wrap(args):
    key = args[1]
    hub = ""
    if "--base-model-id" in args:
        hub = args[args.index("--base-model-id") + 1]
    force = "--force" in args
    reg = read_reg()
    existing = [w for w in reg.get("wrappedModels", [])
                if w.get("modelKey") == key]
    if existing and not force:
        print("wrapper already exists: " + key, file=sys.stderr)
        return 1
    name = key.split("/")[-1] + "-wrapped"
    wrapper_key = "local/" + name
    wdir = WRAP_ROOT / name
    if force and wdir.exists():
        shutil.rmtree(wdir)
    wdir.mkdir(parents=True, exist_ok=True)
    # One customFields block, no ponzles/ base keys: verify_wrapper passes.
    (wdir / "model.yaml").write_text(
        "name: %s\nbase:\n  - key: raw-gguf\ncustomFields:\n"
        "  - key: effort\n    type: select\n" % name,
        encoding="utf-8")
    entry = {"modelKey": key, "wrapperModelId": wrapper_key,
             "targetDir": str(wdir), "baseModelId": hub,
             "createdAtUnixSeconds": 0, "updatedAtUnixSeconds": 0}
    reg["wrappedModels"] = [w for w in reg.get("wrappedModels", [])
                            if w.get("modelKey") != key] + [entry]
    write_reg(reg)
    print("wrapped %s -> %s" % (key, wrapper_key))
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        print("no command", file=sys.stderr)
        return 2
    if args[0] == "list":
        return do_list(args)
    if args[0] == "wrap":
        return do_wrap(args)
    print("unknown command: " + args[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
'''


def _write_fake_caplift(tmp_path):
    """Write the fake caplift script + a platform launcher for it.

    Returns the launcher path. On Windows the launcher is a .cmd file
    (subprocess can run it directly); on POSIX it is an executable
    shell script.
    """
    script = tmp_path / "fake_caplift.py"
    script.write_text(FAKE_CAPLIFT_PY, encoding="utf-8")
    if os.name == "nt":
        exe = tmp_path / "lmstudio-caplift.cmd"
        exe.write_text('@echo off\r\n"%s" "%s" %%*\r\n'
                       % (sys.executable, script), encoding="ascii")
    else:
        exe = tmp_path / "lmstudio-caplift.sh"
        exe.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n'
                       % (sys.executable, script), encoding="ascii")
        exe.chmod(0o755)
    return exe


def _make_fake_http_get(files, calls):
    """A stand-in for cs.http_get that serves canned bytes.

    Any URL not in `files` raises, so an unexpected download fails the
    test instead of silently hitting the network.
    """
    def fake(url, token=None, as_bytes=True):
        calls.append(url)
        if url not in files:
            raise AssertionError("unexpected download: " + url)
        data = files[url]
        return data if as_bytes else data.decode("utf-8")
    return fake


def _build_files(jinja_bytes):
    """Canned download table: every pack file + jinja for both families."""
    files = {}
    for fam in cs.FAMILIES.values():
        base = "https://huggingface.co/%s/resolve/main" % fam["hf_repo"]
        for name, data in PACK_CONTENTS.items():
            files["%s/lm-studio/%s/%s" % (base, fam["pack_subdir"], name)] = data
        files["%s/chat_template.jinja" % base] = jinja_bytes
    return files


# --------------------------------------------------------------------------
# Fixture factory: one fake machine per call
# --------------------------------------------------------------------------

@pytest.fixture
def make_machine(tmp_path, monkeypatch):
    """Return a factory that builds one fresh fake machine.

    make_machine() sandboxes the LM Studio dir, the caplift registry,
    the caplift dir, and the hub cache in tmp_path; fakes http_get
    (serving JINJA_BYTES unless another jinja_bytes is given); and
    swaps in the fake caplift binary. Call it once per test.
    """
    def _make(jinja_bytes=None):
        jb = JINJA_BYTES if jinja_bytes is None else jinja_bytes
        lms_dir = tmp_path / "lmstudio"
        hub_models = lms_dir / "hub" / "models"
        caplift_dir = tmp_path / "caplift-dir"
        cfg_root = (lms_dir / ".internal"
                    / "user-concrete-model-default-config")
        (lms_dir / "bin").mkdir(parents=True)
        # find_lms() only checks that this file exists; it never runs it.
        (lms_dir / "bin" / "lms.exe").write_bytes(b"")
        hub_models.mkdir(parents=True)
        caplift_dir.mkdir()

        exe = _write_fake_caplift(tmp_path)
        avail_file = tmp_path / "available.json"
        avail_file.write_text(json.dumps(AVAILABLE_MODELS), encoding="utf-8")
        reg_path = hub_models / ".lmstudio-caplift.json"

        calls = []
        monkeypatch.setattr(cs, "http_get",
                            _make_fake_http_get(_build_files(jb), calls))

        # Sandbox every module-level path the installer uses.
        monkeypatch.setattr(cs, "LMS_DIR", lms_dir)
        monkeypatch.setattr(cs, "HUB_MODELS", hub_models)
        monkeypatch.setattr(cs, "CAPLIFT_DIR", caplift_dir)
        monkeypatch.setattr(cs, "CAPLIFT_EXE", exe)
        monkeypatch.setattr(cs, "CAPLIFT_REGISTRY", reg_path)
        monkeypatch.setattr(cs, "CFG_ROOT", cfg_root)
        # No token from the real environment.
        monkeypatch.delenv("HF_TOKEN", raising=False)
        # Tell the fake caplift where the sandbox state lives.
        monkeypatch.setenv("CAPLIFT_FAKE_REGISTRY", str(reg_path))
        monkeypatch.setenv("CAPLIFT_FAKE_AVAILABLE", str(avail_file))
        monkeypatch.setenv("CAPLIFT_FAKE_WRAPPER_ROOT",
                           str(hub_models / "local"))

        return SimpleNamespace(
            lms_dir=lms_dir, hub_models=hub_models,
            caplift_dir=caplift_dir, cfg_root=cfg_root,
            reg_path=reg_path, exe=exe, calls=calls, jinja_bytes=jb,
        )
    return _make


def _registry_entry(machine, model_key):
    reg = json.loads(machine.reg_path.read_text(encoding="utf-8"))
    for w in reg.get("wrappedModels", []):
        if w.get("modelKey") == model_key:
            return w
    raise AssertionError("no registry entry for %s" % model_key)


def _cfg_file(machine, wrapper_key):
    owner, name = wrapper_key.split("/", 1)
    return machine.cfg_root / owner / (name + ".json")


def _template_in_config(cfg_file):
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    fields = data.get("load", {}).get("fields", [])
    pts = [f for f in fields if f.get("key") == "llm.load.promptTemplate"]
    assert len(pts) == 1, "expected 1 promptTemplate field, found %d" % len(pts)
    return pts[0]["value"]["jinjaPromptTemplate"]["template"]


def _tamper_template(cfg_file):
    """Clobber the attached template and add an unrelated field."""
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    data["load"]["fields"].append({"key": "llm.load.sentinel", "value": 1})
    for f in data["load"]["fields"]:
        if f.get("key") == "llm.load.promptTemplate":
            f["value"]["jinjaPromptTemplate"]["template"] = "clobbered"
    cfg_file.write_text(json.dumps(data), encoding="utf-8")


# --------------------------------------------------------------------------
# Tests: the full install path from zero
# --------------------------------------------------------------------------

@pytest.mark.parametrize("fam_key,model_key,subdir", [
    ("2", "local/test-qwen4-35b-a3b", "qwen4-35b-a3b"),
    ("1", "local/test-qwen3.8-27b", "qwen3.8-27b"),
])
def test_full_install_from_zero(make_machine, capsys,
                                fam_key, model_key, subdir):
    """From an empty machine, one run installs packs, wraps, and attaches."""
    machine = make_machine()
    rc = cs.run_install(family=fam_key, model_key=model_key, verbose=False)
    out = capsys.readouterr().out
    assert rc == 0, "install failed (rc %s):\n%s" % (rc, out)

    # 1. Pack files downloaded into the hub cache.
    pack_dir = machine.hub_models / "ponzles" / subdir
    for name in cs.PACK_FILES:
        assert (pack_dir / name).exists(), "missing pack file: " + name
    assert ((pack_dir / "manifest.json").read_bytes()
            == PACK_CONTENTS["manifest.json"])

    # 2. Jinja template cached in the caplift dir.
    jinja_file = machine.caplift_dir / ("chat_template-%s.jinja" % subdir)
    assert jinja_file.exists(), "jinja not cached"
    assert jinja_file.read_bytes() == machine.jinja_bytes

    # 3. The fake caplift recorded the wrap in the sandbox registry.
    entry = _registry_entry(machine, model_key)
    wrapper_key = entry["wrapperModelId"]
    assert wrapper_key.startswith("local/")
    myaml = Path(entry["targetDir"]) / "model.yaml"
    assert myaml.exists(), "wrapper model.yaml missing"
    assert "customFields:" in myaml.read_text(encoding="utf-8")

    # 4. The template was attached and verified on read-back.
    assert "[attach] OK" in out, out
    cfg = _cfg_file(machine, wrapper_key)
    assert cfg.exists(), "config not written"
    ok, detail = cs.verify_attachment(cfg, jinja_file)
    assert ok, detail
    assert _template_in_config(cfg) == JINJA_TEXT

    # 5. Every download went to the fake table (no real network).
    assert machine.calls, "no downloads recorded"
    for url in machine.calls:
        assert url.startswith("https://huggingface.co/"), url


def test_crlf_upstream_is_normalized_to_lf(make_machine, capsys):
    """A CRLF upstream template is stored as LF in the config."""
    machine = make_machine(jinja_bytes=JINJA_BYTES_CRLF)
    key = "local/test-qwen4-35b-a3b"
    rc = cs.run_install(family="2", model_key=key, verbose=False)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "[attach] OK" in out, out
    entry = _registry_entry(machine, key)
    cfg = _cfg_file(machine, entry["wrapperModelId"])
    # The cache keeps the raw upstream bytes; the config stores LF.
    assert (machine.caplift_dir / "chat_template-qwen4-35b-a3b.jinja"
            ).read_bytes() == JINJA_BYTES_CRLF
    assert _template_in_config(cfg) == JINJA_TEXT
    # Verify still passes against the CRLF upstream.
    assert cs.run_verify() == 0


def test_no_wrap_installs_packs_and_jinja_only(make_machine, capsys):
    """--no-wrap stops after packs + jinja; nothing is wrapped or attached."""
    machine = make_machine()
    rc = cs.run_install(family="2", model_key="local/test-qwen4-35b-a3b",
                        no_wrap=True, verbose=False)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "[no-wrap]" in out, out
    pack_dir = machine.hub_models / "ponzles" / "qwen4-35b-a3b"
    assert all((pack_dir / f).exists() for f in cs.PACK_FILES)
    assert (machine.caplift_dir / "chat_template-qwen4-35b-a3b.jinja").exists()
    # No registry, no wrapper dir, no config.
    assert not machine.reg_path.exists()
    assert not (machine.hub_models / "local").exists()
    assert not machine.cfg_root.exists()


# --------------------------------------------------------------------------
# Tests: verify / fix on the installed result
# --------------------------------------------------------------------------

def test_verify_passes_after_clean_install(make_machine, capsys):
    """run_verify() on a fresh install: exit 0, config untouched."""
    machine = make_machine()
    key = "local/test-qwen4-35b-a3b"
    assert cs.run_install(family="2", model_key=key, verbose=False) == 0
    capsys.readouterr()
    entry = _registry_entry(machine, key)
    cfg = _cfg_file(machine, entry["wrapperModelId"])
    before = cfg.read_bytes()

    rc = cs.run_verify()
    out = capsys.readouterr().out
    assert rc == 0, "verify failed (rc %s):\n%s" % (rc, out)
    assert "[verify] OK" in out, out
    assert "1/1" in out, out
    assert cfg.read_bytes() == before, "run_verify wrote to the config"


def test_verify_fix_repairs_tampered_config(make_machine, capsys):
    """A clobbered template fails verify; --fix re-attaches and passes."""
    machine = make_machine()
    key = "local/test-qwen4-35b-a3b"
    assert cs.run_install(family="2", model_key=key, verbose=False) == 0
    capsys.readouterr()
    entry = _registry_entry(machine, key)
    cfg = _cfg_file(machine, entry["wrapperModelId"])

    _tamper_template(cfg)

    rc = cs.run_verify()
    out = capsys.readouterr().out
    assert rc == 1, "tampered config must fail verify (rc %s):\n%s" % (rc, out)
    assert "WARNING" in out and "mismatch" in out, out

    rc = cs.run_verify(fix=True)
    out = capsys.readouterr().out
    assert rc == 0, "fix failed (rc %s):\n%s" % (rc, out)
    assert "[fix] summary: 1 fixed, 0 still broken" in out, out

    # Repaired: template back, unrelated field kept.
    assert _template_in_config(cfg) == JINJA_TEXT
    keys = [f.get("key") for f in
            json.loads(cfg.read_text(encoding="utf-8"))["load"]["fields"]]
    assert "llm.load.sentinel" in keys, "repair dropped unrelated fields"
    assert cs.run_verify() == 0


@pytest.mark.skipif(os.name != "nt",
                    reason="the newline bug only triggers on Windows")
@pytest.mark.xfail(
    reason="PRODUCT BUG (round 37, reported not fixed): with a CRLF "
           "upstream jinja, fix_one_wrapper() caches the template with "
           "write_text() (newline=None), which turns CRLF into CR-CRLF "
           "on Windows; attach_template() then reads CR-CRLF back as a "
           "doubled LF, so the re-attach never verifies and --fix reports "
           "'still broken'. The real upstream jinja is CRLF, so --fix is "
           "broken in production on Windows. Fix: write with newline='' "
           "or write_bytes() in fix_one_wrapper/verify_one_wrapper.",
    strict=False)
def test_crlf_upstream_fix_path(make_machine, capsys):
    """--fix must also work when the upstream jinja uses CRLF."""
    machine = make_machine(jinja_bytes=JINJA_BYTES_CRLF)
    key = "local/test-qwen4-35b-a3b"
    assert cs.run_install(family="2", model_key=key, verbose=False) == 0
    capsys.readouterr()
    entry = _registry_entry(machine, key)
    cfg = _cfg_file(machine, entry["wrapperModelId"])

    _tamper_template(cfg)
    assert cs.run_verify() == 1  # tampered: verify fails

    rc = cs.run_verify(fix=True)
    out = capsys.readouterr().out
    assert rc == 0, "fix failed on CRLF upstream (rc %s):\n%s" % (rc, out)
    assert _template_in_config(cfg) == JINJA_TEXT


# --------------------------------------------------------------------------
# Tests: re-run safety and uninstall
# --------------------------------------------------------------------------

def test_rerun_install_is_idempotent(make_machine, capsys):
    """A second run keeps the wrapper and re-attaches safely."""
    machine = make_machine()
    key = "local/test-qwen4-35b-a3b"
    assert cs.run_install(family="2", model_key=key, verbose=False) == 0
    capsys.readouterr()
    entry = _registry_entry(machine, key)
    cfg = _cfg_file(machine, entry["wrapperModelId"])
    before = cfg.read_bytes()

    rc = cs.run_install(family="2", model_key=key, verbose=False)
    out = capsys.readouterr().out
    assert rc == 0, "re-run failed (rc %s):\n%s" % (rc, out)
    assert "already wrapped" in out, out
    # The re-run re-attaches (idempotent): same template, still valid.
    assert cfg.read_bytes() == before, "re-run changed the config"
    assert _template_in_config(cfg) == JINJA_TEXT
    # Only one registry entry for the model.
    reg = json.loads(machine.reg_path.read_text(encoding="utf-8"))
    n = sum(1 for w in reg["wrappedModels"] if w.get("modelKey") == key)
    assert n == 1, "re-run duplicated the registry entry"


def test_uninstall_after_install(make_machine, capsys):
    """Uninstall removes the template and cleans the registry."""
    machine = make_machine()
    key = "local/test-qwen4-35b-a3b"
    assert cs.run_install(family="2", model_key=key, verbose=False) == 0
    capsys.readouterr()
    entry = _registry_entry(machine, key)
    cfg = _cfg_file(machine, entry["wrapperModelId"])
    assert _template_in_config(cfg) == JINJA_TEXT

    rc = cs.run_uninstall(assume_yes=True)
    out = capsys.readouterr().out
    assert rc == 0, "uninstall failed (rc %s):\n%s" % (rc, out)
    # Template gone, registry cleaned.
    data = json.loads(cfg.read_text(encoding="utf-8"))
    fields = data.get("load", {}).get("fields", [])
    assert not any(f.get("key") == "llm.load.promptTemplate" for f in fields)
    reg = json.loads(machine.reg_path.read_text(encoding="utf-8"))
    assert reg.get("wrappedModels", []) == []
    # Nothing left to verify.
    rc = cs.run_verify()
    out = capsys.readouterr().out
    assert rc == 0 and "no wrapped models" in out, (rc, out)