"""Hermetic tests for the nightly drift-check helper.

No test in this module may use the network or the real ``gh`` executable.
"""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / "tests" / "fixtures" / "nightly_drift.py"
spec = importlib.util.spec_from_file_location("nightly_drift", HELPER)
nd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nd)


def test_open_issue_action_uses_stable_marker_and_failure_set():
    action, body = nd.tracker_action(
        ["pytest", "template:2:ponzles/Qwen4-35B-A3B-Advanced-Chat-Template"],
        None,
    )

    assert action == "open"
    assert nd.TRACKER_MARKER in body
    assert "- pytest" in body
    assert ("- template:2:ponzles/Qwen4-35B-A3B-Advanced-Chat-Template"
            in body)
    assert "nightly-drift-tracker" in body


def test_same_open_failure_set_has_no_tracker_action():
    existing = {"number": 41, "body": nd.issue_body(["pytest"])}
    action, body = nd.tracker_action(["pytest"], existing)

    assert (action, body) == ("nothing", None)


def test_same_legacy_open_failure_set_has_no_tracker_action():
    existing = {
        "number": 41,
        "body": "nightly-drift-tracker\nDrifted items:\n- pytest\n",
    }
    assert nd.tracker_action(["pytest"], existing) == ("nothing", None)


def test_changed_open_failure_set_comments_with_the_new_body():
    existing = {"number": 41, "body": nd.issue_body(["pytest"])}
    action, body = nd.tracker_action(["pytest", "evaluator"], existing)

    assert action == "comment"
    assert "- pytest" in body
    assert "- evaluator" in body
    assert nd.TRACKER_MARKER in body


def test_green_run_closes_an_existing_tracker_and_does_nothing_without_one():
    existing = {"number": 41, "body": "nightly-drift-tracker"}

    expected = (
        "close",
        "Resolved by a green nightly CapLift drift check.",
    )
    assert nd.tracker_action([], existing) == expected
    assert nd.tracker_action([], None) == ("nothing", None)


def test_http_adapters_reject_oversized_responses(monkeypatch):
    import urllib.request

    class OversizedResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            assert limit == nd.MAX_RESPONSE_BYTES + 1
            return b"x" * (nd.MAX_RESPONSE_BYTES + 1)

    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: OversizedResponse())
    for fetch in (nd.http_json, nd.http_bytes):
        with pytest.raises(ValueError, match="response too large"):
            fetch("https://example.test/untrusted")


def test_family_resolution_checks_manifest_and_chat_template_urls():
    family = {
        "label": "Test family",
        "hf_repo": "ponzles/test",
        "pack_subdir": "test-pack",
    }
    release = {"assets": [{"name": "manifest.json",
                           "browser_download_url": "https://example.test/manifest.json"}]}
    calls = []

    def release_fetch():
        calls.append("release")
        return release

    def bytes_fetch(url):
        calls.append(url)
        if url.endswith("/manifest.json"):
            return b'{"revision": 1}'
        return b"template bytes"

    assert nd.family_drift("1", family, release_fetch, bytes_fetch) == []
    assert calls == [
        "release",
        "https://example.test/manifest.json",
        "https://huggingface.co/ponzles/test/resolve/main/chat_template.jinja",
    ]


def test_family_resolution_turns_errors_and_bad_json_into_distinct_items():
    family = {
        "label": "Test family",
        "hf_repo": "ponzles/test",
        "pack_subdir": "test-pack",
    }
    release = {"assets": [{"name": "manifest.json",
                           "browser_download_url": "https://example.test/manifest.json"}]}
    cases = [
        (TimeoutError("timed out"), None, "timeout"),
        (release, b"not json", "JSONDecodeError"),
        ({"assets": []}, None, "manifest.json"),
    ]

    for bad_release, manifest_response, expected in cases:
        def release_fetch(value=bad_release):
            if isinstance(value, Exception):
                raise value
            return value

        def bytes_fetch(url):
            if url.endswith("/manifest.json"):
                if isinstance(bad_release, bytes):
                    return bad_release
                if manifest_response is not None:
                    return manifest_response
                return b"template bytes"
            raise TimeoutError("template timed out")

        items = nd.family_drift("2", family, release_fetch, bytes_fetch)
        identifiers = [item for item, _ in items]
        details = "\n".join(detail for _, detail in items)
        assert "pack:2:ponzles/test" in identifiers
        assert "template:2:ponzles/test" in identifiers
        assert expected.lower() in details.lower()


def test_collect_drift_checks_every_real_family_and_both_suites_on_green():
    release_calls = []
    template_urls = []
    commands = []
    release = {"assets": [{"name": "manifest.json",
                           "browser_download_url": "https://example.test/manifest.json"}]}

    def release_fetch():
        release_calls.append("release")
        return release

    def bytes_fetch(url):
        if url.endswith("/manifest.json"):
            return b'{"revision": 1}'
        template_urls.append(url)
        return b"template"

    def command_runner(command, **kwargs):
        commands.append((command, kwargs))
        score = "SCORE: 100 (50/50) checks"
        return SimpleNamespace(returncode=0, stdout=score, stderr="")

    assert nd.collect_drift(release_fetch, bytes_fetch, command_runner) == []
    assert len(release_calls) == len(nd.FAMILIES) == 2
    assert len(template_urls) == 2
    assert [command[0:2] for command, _ in commands] == [
        [sys.executable, "-m"],
        [sys.executable, ".rsidd/evaluate.py"],
    ]
    assert commands[0][1]["cwd"] == str(nd.ROOT)
    assert commands[1][1]["timeout"] == 600


def test_collect_drift_combines_upstream_pytest_and_evaluator_failures():
    release = {"assets": [{"name": "manifest.json",
                           "browser_download_url": "https://example.test/manifest.json"}]}
    commands = []

    def command_runner(command, **kwargs):
        commands.append(command)
        if command[0].endswith("-m") or "pytest" in command:
            return SimpleNamespace(returncode=1, stdout="1 failed", stderr="")
        return SimpleNamespace(returncode=0, stdout="SCORE: 49 (49/50 checks)", stderr="")

    findings = nd.collect_drift(
        lambda: release,
        lambda url: b"bad" if url.endswith("/manifest.json") else b"template",
        command_runner,
    )
    identifiers = [item for item, _ in findings]

    assert identifiers[:2] == [
        "pack:1:ponzles/Qwen3.5-3.8-Advanced-Chat-Template",
        "pack:2:ponzles/Qwen4-35B-A3B-Advanced-Chat-Template",
    ]
    assert "pytest" in identifiers
    assert "evaluator" in identifiers
    assert len(commands) == 2


def test_open_trackers_filters_markers_and_sorts_oldest_first(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    issues = [
        {"number": 9, "body": "other"},
        {"number": 80, "body": "new\nnightly-drift-tracker\n"},
        {"number": 20, "body": "old\nnightly-drift-tracker\n"},
    ]

    def gh_runner(*args):
        assert args[:2] == ("issue", "list")
        assert "--state" in args and "open" in args
        return SimpleNamespace(stdout=json.dumps(issues))

    assert nd.open_trackers(gh_runner) == [
        {"number": 20, "body": issues[2]["body"]},
        {"number": 80, "body": issues[1]["body"]},
    ]


def test_reconcile_green_closes_the_single_tracker(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    calls = []

    def gh_runner(*args):
        calls.append(args)
        return SimpleNamespace(stdout=json.dumps([]))

    assert nd.reconcile([], gh_runner) == "nothing"
    assert len(calls) == 1
    assert calls[0][:2] == ("issue", "list")

    existing = nd.issue_body(["pytest"])
    calls.clear()

    def close_runner(*args):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return SimpleNamespace(stdout=json.dumps([
                {"number": 41, "body": existing},
            ]))
        return SimpleNamespace(stdout="")

    assert nd.reconcile([], close_runner) == "close"
    assert calls[-1][:2] == ("issue", "close")
    assert "41" in calls[-1]
    assert "--reason" in calls[-1]
    assert "completed" in calls[-1]


def test_reconcile_comments_only_when_failure_set_changes(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    existing = nd.issue_body(["pytest"])
    calls = []

    def gh_runner(*args):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return SimpleNamespace(stdout=json.dumps([
                {"number": 41, "body": existing},
            ]))
        return SimpleNamespace(stdout="")

    assert nd.reconcile([("pytest", "failed")], gh_runner) == "nothing"
    assert len(calls) == 1

    assert nd.reconcile([("pytest", "failed"), ("evaluator", "low score")], gh_runner) == "comment"
    assert calls[-1][:2] == ("issue", "comment")
    assert "41" in calls[-1]
    assert "evaluator" in calls[-1][-1]


def test_reconcile_opens_one_and_closes_duplicate_trackers(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    calls = []
    bodies = {
        10: nd.issue_body(["pytest"]),
        11: nd.issue_body(["pytest"]),
    }

    def gh_runner(*args):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return SimpleNamespace(stdout=json.dumps([
                {"number": number, "body": body} for number, body in bodies.items()
            ]))
        return SimpleNamespace(stdout="")

    assert nd.reconcile([("pytest", "failed")], gh_runner) == "nothing"
    assert [call[:2] for call in calls] == [
        ("issue", "list"),
        ("issue", "close"),
    ]
    assert "11" in calls[1]
    assert "--reason" in calls[1] and "not_planned" in calls[1]

    calls.clear()
    bodies.clear()
    assert nd.reconcile([("pytest", "failed")], gh_runner) == "open"
    assert calls[-1][:2] == ("issue", "create")
    assert "nightly-drift-tracker" in calls[-1][-1]


def test_main_returns_zero_after_recording_drift(monkeypatch):
    findings = [("pytest", "failed")]
    reconciled = []

    monkeypatch.setattr(nd, "collect_drift", lambda *args: findings)

    def fake_reconcile(value):
        reconciled.append(value)
        return "open"

    monkeypatch.setattr(nd, "reconcile", fake_reconcile)
    assert nd.main([]) == 0
    assert reconciled == [findings]
