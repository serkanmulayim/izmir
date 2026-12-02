[← Docs index](../index.md)

# Testing

- [1. Run them](#1-run-them)
- [2. What the command does](#2-what-the-command-does)
- [3. Troubleshooting](#3-troubleshooting)

## 1. Run them

Needs `git` and `bash` (Linux or macOS). From this repo:

```bash
tests/run.sh
```

Expected: a summary line with `0 failed`. The same command runs on GitHub for every push (the badge in the README).
A second GitHub check runs it against the newest hermes-agent (`HERMES_AGENT_REF=main tests/run.sh`), weekly
and on every push, to show early when a Hermes change affects Izmir.

## 2. What the command does

The tests load Izmir through Hermes's real plugin loader and play an app against Izmir's own server. No running
Hermes, profile or model is needed.

1. Finds hermes-agent: `$HERMES_AGENT_DIR`, else `../hermes-agent`, else downloads it into `.hermes-agent/`
   (git-ignored) at the commit in `tests/hermes-agent.pin`, the version the tests are known to pass with.
2. Prepares Hermes's isolated test environment (`setup-hermes.sh --runtime-only --test-environment`). The first run
   downloads Hermes's pinned Python and libraries; later runs are quick.
3. Runs `tests/test_izmir.py` with Hermes's test runner (`scripts/run_tests.sh`).

## 3. Troubleshooting

| Symptom | Fix |
|---|---|
| "These tests run inside Hermes" | Plain `pytest` was used: run `tests/run.sh` |
| "Note: hermes-agent is at …" | `../hermes-agent` is at another commit than the pin, so failures may come from Hermes changes. To use the pinned commit instead: `HERMES_AGENT_DIR=$PWD/.hermes-agent tests/run.sh` |

[← Docs index](../index.md)
