# Round 49 brief

- kind: build
- job: harden/install: verify downloaded pack bytes against upstream SHA256 when the release manifest publishes checksums - fail loudly on mismatch, keep hash-fallback for manifests without checksums, hermetic evaluator check
- scope: caplift_setup.py, .rsidd/evaluate.py
- started: 2026-12-25T08:53:54.432668+00:00
