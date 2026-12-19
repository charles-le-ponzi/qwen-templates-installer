"""Tests for the install progress indicator (tui.py, round 034).

Hermetic: caplift_setup.run_install is replaced by a fake that emits the
same marker lines as the real installer. No network, no caplift, no LM
Studio, no real TUI frames on stdout.
"""

import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import tui  # noqa: E402


def _fresh_theme():
    tui.init_theme("sakura", no_color=True)


def test_install_progress_statuses():
    """The state machine lands every step on its own status."""
    _fresh_theme()
    # Happy path in the real run order (verify precedes attach).
    p = tui.InstallProgress()
    for ln in ("[pack] model.yaml -> hub", "[jinja] -> caplift/x.jinja",
               "[wrap] running: caplift wrap local/q4",
               "[verify] OK", "[attach] OK: verified -> cfg"):
        p.observe(ln)
    p.finish(0)
    assert p.status == {"packs": "ok", "wrap": "ok", "attach": "ok",
                        "verify": "ok"}, p.status
    # Wrap failure: rc 1 fails the running step only.
    p2 = tui.InstallProgress()
    for ln in ("[pack] a -> x", "[wrap] running: x",
               "ERROR: wrap failed (see output above)"):
        p2.observe(ln)
    p2.finish(1)
    assert p2.status["wrap"] == "failed" and p2.status["packs"] == "ok"
    # Attach WARNING stays visible even when the install exits 0.
    p3 = tui.InstallProgress()
    for ln in ("[pack] a -> x", "[wrap] running: x", "[verify] OK",
               "[attach] WARNING: no wrapper found"):
        p3.observe(ln)
    p3.finish(0)
    assert p3.status["attach"] == "failed"
    # Options and dry-run render as skipped, never failed.
    p4 = tui.InstallProgress()
    p4.observe("[pack] a -> x")
    p4.observe("[no-wrap] packs + jinja installed; wrap skipped.")
    p4.finish(0)
    assert p4.status["wrap"] == "skipped" and p4.status["packs"] == "ok"
    p5 = tui.InstallProgress()
    p5.observe("[dry-run] would: download missing packs")
    p5.finish(0)
    assert all(v == "skipped" for v in p5.status.values())


def test_summary_lines():
    """The verdict comes first; failure detail is kept for the frame."""
    p = tui.InstallProgress()
    s = tui.install_summary_lines(p, 1, ["ERROR: wrap failed"])
    assert s[0] == "Install failed - exit code 1."
    assert any("ERROR" in x for x in s)
    assert tui.install_summary_lines(p, 0, [])[0] == "Install done - exit code 0."


def test_run_install_tracked_hermetic(monkeypatch):
    """A tracked install renders every step in-frame and leaks nothing."""
    _fresh_theme()
    frames, cur, all_lines = [], [], []

    def fake_out(line=""):
        cur.append(line)

    def fake_clear():
        if cur:
            frames.append(list(cur))
            all_lines.extend(cur)
            cur.clear()

    def fake_install(**kw):
        print("[lms] fake-lms")
        print("[pack] model.yaml -> hub")
        print("[wrap] running: caplift wrap local/q4")
        print("[verify] OK")
        print("[attach] OK: verified -> cfg")
        return 0

    monkeypatch.setattr(tui, "out", fake_out)
    monkeypatch.setattr(tui, "clear", fake_clear)
    import caplift_setup as cs
    monkeypatch.setattr(cs, "run_install", fake_install)
    leak = io.StringIO()
    with contextlib.redirect_stdout(leak):
        rc, prog, outl, err = tui.run_install_tracked(family="2",
                                                      model_key="local/q4")
    assert rc == 0 and err is None
    assert prog.status == {"packs": "ok", "wrap": "ok", "attach": "ok",
                           "verify": "ok"}
    assert leak.getvalue() == "", "raw output leaked to the main buffer"
    fake_clear()  # flush the last frame
    joined = "\n".join(all_lines)
    for label in ("pack download", "wrap", "attach", "verify"):
        assert label in joined, "step %r never rendered in-frame" % label
    assert "[lms] fake-lms" not in joined, "raw line drawn in-frame"
    glyphs = {g for g, _ in tui._STEP_MARKS.values()}
    assert any(any(g in ln for g in glyphs) for ln in all_lines)


def test_tracked_install_failure_no_crash(monkeypatch):
    """SystemExit becomes a failed step + in-frame error, never a crash."""
    _fresh_theme()

    def fake_exit(**kw):
        print("[pack] model.yaml -> hub")
        raise SystemExit("ERROR downloading manifest.json: HTTP 404")

    import caplift_setup as cs
    monkeypatch.setattr(cs, "run_install", fake_exit)
    rc, prog, outl, err = tui.run_install_tracked(family="2", model_key="x")
    assert rc == 1
    assert err and "HTTP 404" in err
    assert prog.status["packs"] == "failed"
    summary = tui.install_summary_lines(prog, rc, outl, err)
    assert "HTTP 404" in "\n".join(summary)


def test_retry_prompt_stays_visible(monkeypatch):
    """The wrap-retry input() prompt is drawn on the real stream (the tee
    would swallow it), the answer is read, and the shim is restored."""
    _fresh_theme()
    import builtins
    import caplift_setup as cs
    real_input = builtins.input

    def fake_prompt(**kw):
        print("[wrap] running: x")
        ans = input("retry with --force? [y/N]: ")
        return 1 if ans != "y" else 0

    monkeypatch.setattr(cs, "run_install", fake_prompt)
    fake_stdout = io.StringIO()
    monkeypatch.setattr(sys, "__stdout__", fake_stdout, raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("n\n"), raising=False)
    rc, prog, outl, err = tui.run_install_tracked(family="2", model_key="x")
    assert "retry with --force?" in fake_stdout.getvalue(), fake_stdout.getvalue()
    assert builtins.input is real_input, "input shim leaked past the install"
    assert rc == 1 and prog.status["wrap"] == "failed"


def test_progress_screen_closes(monkeypatch):
    """The final screen draws the summary in-frame and closes on q."""
    _fresh_theme()
    frames, cur = [], []
    monkeypatch.setattr(tui, "out", lambda line="": cur.append(line))

    def fake_clear():
        if cur:
            frames.append(list(cur))
            cur.clear()

    monkeypatch.setattr(tui, "clear", fake_clear)
    keys = iter(["q"])
    monkeypatch.setattr(tui, "read_key", lambda: next(keys))
    p = tui.InstallProgress()
    p.finish(0)
    tui.install_progress_screen(p, 0, [], arrows=True)
    fake_clear()  # flush: the drawn frame sits in cur until the next clear()
    assert frames, "final screen drew nothing"
    joined = "\n".join(frames[-1])
    assert "Install done - exit code 0." in joined