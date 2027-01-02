# Round 67 brief

- kind: build
- job: verify/ci: add a scheduled nightly drift-check workflow - report-only GitHub Action on an off-minute UTC cron plus workflow_dispatch that re-fetches the hub pack manifest and chat_template.jinja for every family, re-runs pytest and .rsidd/evaluate.py, and opens an issue naming the drifted item when the pack or suite stops resolving; never gates a push
- scope: .github/workflows/, tests/
- started: 2027-01-02T09:16:50.813672+00:00
