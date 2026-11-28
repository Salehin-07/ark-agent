# AGENTS.md

Instructions for AI coding agents (and people) working on this repository.

## What this is
Ark-Agent: a small, self-hosted autonomous coding agent with its own proot Linux VM, a Flask web UI and a CLI, built to run on 256-512 MB. Python 3.11+, managed with uv (`uv.lock`), Flask, requests, gunicorn. No database, no front-end build.

## Layout
`ark/` the package (see docs/architecture.md), `ark/static` and `ark/templates` the UI, `tests/` unit, VM and jsdom tests, `docs/` the documentation, `deploy/` the container entrypoint.

## Commands
```bash
uv sync
uv run ruff check ark tests
uv run python -m unittest discover -s tests
ARK_TEST_BUSYBOX=... ARK_VM_PROOT=... uv run python -m unittest discover -s tests -p "test_vm.py"   # real VM tests
node tests/js/agent_check.js && node tests/js/settings_check.js      # needs jsdom
```

## Rules
- Everything the agent touches goes through `ark/sandbox.py`. Do not build host paths or commands in tools.
- Secrets (`state/`, `providers.json`, keys) never reach the browser, the model, a log or the VM. Add a test for any change near them.
- Keep memory and CPU use low; justify any new dependency, thread or heavy import.
- Document every `ARK_*` variable in `docs/configuration.md`, every tool in `docs/tools.md`, every provider in `docs/providers.md`, every CLI command in `docs/cli.md` (tests enforce this).
- Front end: plain JS/CSS, `textContent` for anything from the model, no inline scripts (the CSP forbids them).
- Do not push to `main` with failing checks; say what you could not test.
