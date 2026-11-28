# Contributing

## Set up

```bash
git clone https://github.com/Salehin-07/ark-agent && cd ark-agent
uv sync                      # creates .venv from uv.lock (with ruff)
```

## Run the checks

```bash
uv run ruff check ark tests
uv run python -m unittest discover -s tests          # 120+ tests, about 15 s
```

Real-VM tests are skipped unless you provide a static busybox and a proot:

```bash
apt-get download busybox-static && dpkg-deb -x busybox-static*.deb bb     # busybox is bb/usr/bin/busybox
curl -sL -o proot https://github.com/proot-me/proot/releases/download/v5.5.0/proot && chmod +x proot
ARK_TEST_BUSYBOX=$PWD/bb/usr/bin/busybox ARK_VM_PROOT=$PWD/proot uv run python -m unittest discover -s tests
```

Browser-side checks (jsdom): `npm install --no-save jsdom && node tests/js/agent_check.js && node tests/js/settings_check.js`.

Tests import `tests/helpers.py` first: it points `ARK_DATA_DIR` at a temporary folder and defaults to host mode. Anything that needs a real VM uses `tests/rootfs.py` (a busybox root filesystem and a local mirror).

## Rules of the house

1. **Every setting, command, tool and provider is documented.** `tests/test_docs.py` fails if an `ARK_*` variable appears in the code but not in `docs/configuration.md`, or a tool/provider/command is missing from its page.
2. **Everything the agent does goes through `ark/sandbox.py`.** Tools do not build host paths or commands themselves.
3. **Secrets stay server-side.** A change that returns a key to the browser, puts one in a prompt, or lets a tool read `state/` is a bug. Add a test.
4. **Memory matters.** Do not add a dependency, a background thread or a module-level import of something heavy without saying what it costs. Measure with `ark doctor`.
5. **No framework on the front end.** The pages are plain JavaScript and CSS; keep them that way, and keep markup out of strings built from model output (use `textContent`).
6. Dependencies are managed with uv: `uv add <pkg>` (and commit `uv.lock`). Bump the version in `ark/__init__.py` and `pyproject.toml`, add a `## X.Y.Z` section to `CHANGELOG.md`, and say what was not tested.

## Commit style

Short imperative subject; the body says *why*. One logical change per commit.

## Reporting bugs

Include `ark doctor` output, the distro, the host, and the relevant log lines. For security problems, see [SECURITY.md](SECURITY.md) instead.
