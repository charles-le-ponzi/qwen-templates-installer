# Round 66 brief

- kind: build
- job: harden/install: atomic config writes with backup-then-restore for template attach - write to a temp file in the same directory, atomic rename, keep a .bak of the previous config, restore on failed attach, hermetic evaluator check
- scope: caplift_setup.py, .rsidd/evaluate.py, tests/
- started: 2027-01-01T12:24:31.766747+00:00
