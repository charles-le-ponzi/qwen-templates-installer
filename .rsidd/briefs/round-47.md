# Round 47 brief

- kind: build
- job: harden/install: verify downloaded pack bytes against upstream SHA256 when the release manifest publishes checksums - fail loudly on mismatch, keep hash-fallback for manifests without checksums, hermetic evaluator check
- scope: caplift_setup.py, .rsidd/evaluate.py
- started: 2026-12-24T11:38:20.590185+00:00
