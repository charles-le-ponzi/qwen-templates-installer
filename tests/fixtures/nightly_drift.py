"""Report-only CapLift drift logic used by .github/workflows/nightly-drift.yml.

The installer is the source of truth for families and release URLs. This
module deliberately keeps all network and process I/O at its edges so the
policy tests can run hermetically.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

TRACKER_MARKER = "nightly-drift-tracker"
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
FINGERPRINT_RE = re.compile(r"(?m)^failure_fingerprint: ([0-9a-f]{64})$")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import caplift_setup as cs  # noqa: E402

FAMILIES = cs.FAMILIES
RELEASE_API = cs.RELEASE_API
PACK_FILES = cs.PACK_FILES


def failure_fingerprint(items):
    """Return a stable hash of the sorted, unique failing item identifiers."""
    normalized = sorted(set(items))
    return hashlib.sha256(
        json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def issue_body(items):
    """Build a deterministic report whose body changes only with the failure set."""
    fp = failure_fingerprint(items)
    lines = [
        TRACKER_MARKER,
        "## Nightly CapLift drift detected",
        "",
        f"failure_fingerprint: {fp}",
        "",
        "Drifted items:",
    ]
    lines.extend(f"- {item}" for item in sorted(set(items)))
    return "\n".join(lines)


def family_drift(family_id, family, release_fetch, bytes_fetch):
    """Return ``(item_id, detail)`` findings for one family's two upstreams."""
    findings = []
    repo = family["hf_repo"]

    try:
        release = release_fetch()
        if not isinstance(release, dict):
            raise ValueError("latest release response is not an object")
        asset = next(
            (asset for asset in release.get("assets", [])
             if asset.get("name") == "manifest.json"),
            None,
        )
        if asset is None:
            raise LookupError("latest release has no manifest.json asset")
        json.loads(bytes_fetch(asset["browser_download_url"]))
    except Exception as exc:  # noqa: BLE001 - every upstream error is a finding
        findings.append((
            f"pack:{family_id}:{repo}",
            f"{type(exc).__name__}: {exc}",
        ))

    template_url = f"https://huggingface.co/{repo}/resolve/main/chat_template.jinja"
    try:
        bytes_fetch(template_url)
    except Exception as exc:  # noqa: BLE001 - every upstream error is a finding
        findings.append((
            f"template:{family_id}:{repo}",
            f"{type(exc).__name__}: {exc}",
        ))

    return findings


def collect_drift(release_fetch, bytes_fetch, command_runner):
    """Collect findings from every family, pytest, and the project evaluator."""
    findings = []
    for family_id, family in FAMILIES.items():
        findings.extend(family_drift(family_id, family, release_fetch, bytes_fetch))

    commands = (
        ("pytest", [sys.executable, "-m", "pytest", "tests", "-q"]),
        ("evaluator", [sys.executable, ".rsidd/evaluate.py"]),
    )
    for item_id, command in commands:
        try:
            result = command_runner(
                command,
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                check=False,
            )
            output = (result.stdout or "") + (result.stderr or "")
            if result.returncode != 0:
                findings.append((item_id, f"exit {result.returncode}: {output[-1000:]}"))
            elif item_id == "evaluator":
                match = re.search(
                    r"SCORE: (\d+) \((\d+)/(\d+)\) checks?", output
                )
                if (not match or int(match.group(1)) != 100
                        or int(match.group(2)) != int(match.group(3))):
                    findings.append(("evaluator", f"not fully green: {output[-1000:]}"))
        except Exception as exc:  # noqa: BLE001 - a broken check is drift
            findings.append((item_id, f"{type(exc).__name__}: {exc}"))

    return findings


def _read_bounded(response):
    data = response.read(MAX_RESPONSE_BYTES + 1)
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("response too large")
    return data


def http_json(url):
    """Fetch bounded, unauthenticated JSON without executing upstream content."""
    import urllib.request

    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "caplift-nightly-drift-check",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(_read_bounded(response))


def http_bytes(url):
    """Fetch bounded raw bytes from an untrusted upstream."""
    import urllib.request

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "caplift-nightly-drift-check", "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return _read_bounded(response)


def gh(*args, **kwargs):
    """Thin, checked subprocess adapter for the runner's GitHub CLI."""
    return subprocess.run(
        ["gh", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=True,
        **kwargs,
    )


def open_trackers(gh_runner=gh):
    """Return open marker-bearing issues, oldest first."""
    repository = os.environ["GITHUB_REPOSITORY"]
    result = gh_runner(
        "issue", "list", "--repo", repository, "--state", "open",
        "--limit", "1000", "--json", "number,body",
    )
    issues = json.loads(result.stdout)
    return sorted(
        ({"number": int(issue["number"]), "body": issue.get("body") or ""}
         for issue in issues if TRACKER_MARKER in (issue.get("body") or "")),
        key=lambda issue: issue["number"],
    )


def apply_tracker_action(action, body, issue, gh_runner=gh):
    """Apply the pure tracker decision through gh, without shell interpolation."""
    if action == "nothing":
        return
    repository = os.environ["GITHUB_REPOSITORY"]
    number = str(issue["number"]) if issue is not None else None
    if action == "open":
        gh_runner(
            "issue", "create", "--repo", repository,
            "--title", "Nightly CapLift drift check",
            "--body", body,
        )
    elif action == "comment":
        gh_runner("issue", "comment", number, "--repo", repository, "--body", body)
    elif action == "close":
        gh_runner(
            "issue", "close", number, "--repo", repository,
            "--reason", "completed", "--comment", body,
        )
    else:
        raise ValueError(f"unknown tracker action: {action}")


def reconcile(findings, gh_runner=gh):
    """Open, update, close, or leave one stable tracker for this failure set."""
    trackers = open_trackers(gh_runner)
    existing = trackers[0] if trackers else None
    action, body = tracker_action([item for item, _ in findings], existing)

    # Maintain exactly one open tracker even if older runs left duplicates.
    if existing is not None:
        for duplicate in trackers[1:]:
            gh_runner(
                "issue", "close", str(duplicate["number"]),
                "--repo", os.environ["GITHUB_REPOSITORY"],
                "--reason", "not_planned",
                "--comment", "Duplicate nightly-drift-tracker issue; consolidated.",
            )

    apply_tracker_action(action, body, existing, gh_runner)
    return action


def main(argv=None):
    """Run the report-only check; drift is reported, never enforced."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-output")
    args = parser.parse_args(argv)

    findings = collect_drift(
        lambda: http_json(RELEASE_API),
        http_bytes,
        subprocess.run,
    )
    for item_id, detail in findings:
        print(f"DRIFT {item_id}: {detail}")
    print(f"DRIFT_COUNT {len(findings)}")
    if args.json_output:
        Path(args.json_output).write_text(
            json.dumps(findings, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    action = reconcile(findings)
    print(f"TRACKER_ACTION {action}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def tracker_action(items, existing):
    """Return (open, comment, close, or nothing) plus any issue body/comment."""
    if not items:
        if existing is None:
            return "nothing", None
        return "close", "Resolved by a green nightly CapLift drift check."

    body = issue_body(items)
    if existing is None:
        return "open", body

    match = FINGERPRINT_RE.search(existing.get("body", ""))
    if match and match.group(1) == failure_fingerprint(items):
        return "nothing", None

    # Older trackers may have the marker and item list but predate fingerprints.
    listed_items = set(re.findall(r"(?m)^- ([A-Za-z0-9_.:/-]+)$", existing.get("body", "")))
    if listed_items and listed_items == set(items):
        return "nothing", None
    return "comment", body
