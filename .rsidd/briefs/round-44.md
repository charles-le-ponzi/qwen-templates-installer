# Round 44 brief

- kind: build
- job: feature/install: installer self-update check - compare the local caplift_setup.py version against the latest GitHub release tag (semver-ish, skip pre-releases) and print an update-available notice; extend --check-updates to cover the installer itself, hermetic evaluator check
- scope: caplift_setup.py, .rsidd/evaluate.py
- started: 2026-12-23T07:08:52.376864+00:00
