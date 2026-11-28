# The VM

The agent works inside **one Linux system** that is installed for it. It is a root filesystem (Debian, Alpine or Ubuntu) run with [proot](https://proot-me.github.io/): a user-space tool that translates file paths and fakes root, using `ptrace`. No privileges, no kernel modules, no daemon. When nothing is running, the VM costs no memory.

## What it is and is not

| Is | Is not |
|---|---|
| A real distro userland: `apk` or `apt`, `bash`, `git`, `python3`, `uv`, `npm` and compilers if you install them | A kernel: no systemd or init, no services at boot, no containers inside it, no Docker daemon |
| root inside (uid 0 as far as programs can tell), with its own `/root` | A security boundary. proot confines *paths*, not capabilities. See [security.md](security.md) |
| Able to reach the internet and listen on local ports | Able to open raw sockets, change the clock, mount filesystems or load modules |

Long-running things are started by the agent itself (`bash` with `background=true`) and stop when Ark-Agent restarts.

## Installing

Automatic: the Docker image installs it at build time into `ARK_VM_DIR` (`/opt/ark/vm`); if that could not happen, the first start installs it in the background and the chat page shows progress. Manual: `ark vm install [alpine|debian|ubuntu][:release]` (Alpine unless `ARK_DISTRO` says otherwise).

What happens: a static proot 5.5.0 is fetched on x86-64 (checksum-verified; other CPUs use the system's `proot`), the root filesystem tarball is resolved from the distribution's own published checksums (Debian and Ubuntu: LXC images and `cdimage`; Alpine: `latest-releases.yaml`), verified, extracted with a strict filter, tweaked for proot (DNS, apt settings, harmless shims for a few tools that need a real kernel), probed (`proot` must run a real program in it; if seccomp acceleration breaks it, that is switched off automatically), and then the `base` package profile is installed.

| System | Pick it for |
|---|---|
| `alpine` (default) | The smallest and fastest to install (musl; a few Python wheels and native Node modules need compiling, `apk` has many of them prebuilt) |
| `debian` | Compatibility: glibc, so nearly every prebuilt Python wheel and Node binary just works. Pick it if you hit musl trouble |
| `ubuntu` | When you want Ubuntu specifically |

Disk use is roughly a few MB for Alpine and about 150 MB for Debian before extra packages (not measured exactly; `ark vm status --long` shows yours). Installing at 0.1 CPU is slow: that is why the Docker build does it.

## Package profiles

`ark vm setup <profile>` or the Settings page; `ARK_VM_PROFILES` installs extra ones automatically.

| Profile | Contains |
|---|---|
| `base` (automatic) | git, curl, ca-certificates, ssh client, ripgrep, jq, less, procps, Python 3, and **uv** |
| `node` | Node.js and npm |
| `build` | A C/C++ toolchain and Python headers |
| `db` | the sqlite3 command line |
| `extra` | nano, vim, tmux, htop, zip/unzip, tree |

## Python with uv

[uv](https://docs.astral.sh/uv/) is installed with the base tools (`apk add uv` on Alpine where the release has it, otherwise the official static build from GitHub, verified against its published SHA-256) and the agent is told to use it: `uv init`, `uv add`, `uv run`, `uv venv` + `uv pip install`, `uvx`. There is no pip or venv package in the base set on purpose: uv replaces both, is far quicker, and keeps the system small. The VM's environment sets `UV_PYTHON_PREFERENCE=system` (use the VM's Python instead of downloading one), `UV_LINK_MODE=copy` (proot dislikes hard links) and a cache under `~/.cache/uv`.

## Home folder and persistence

The agent's `$HOME` is `/root`, bound to `<data>/home`. New chats start in `/root/work`. Because the home is a folder on the data disk:

- a **VM reset keeps the agent's files** (`ark vm reset` keeps home; `--wipe-home` deletes it);
- with a persistent data disk, work survives redeploys; without one (free Render), it does not ([deploy.md](deploy.md));
- the system itself (packages installed with `apt`/`apk`) lives in `ARK_VM_DIR`.

**`~/.ark/setup.sh`**: the agent is told to append its system-level installs (one idempotent command per line) to this file. `ark vm setup` (and the first-start provisioning) runs it after the profiles, so a fresh VM can be rebuilt to what it was. Python packages in project virtualenvs and `node_modules` inside `/root/work` already persist with the home.

## Upgrading and resetting

- `ark vm upgrade`: upgrades packages inside the *same* release (`apt-get upgrade`, `apk upgrade`). It does not jump to a new Debian or Alpine release.
- A **new release** is a fresh install: `ark vm reset debian:trixie` (or any release). The home folder is kept.
- While installing, upgrading or provisioning, the agent's tools answer that the system is busy instead of failing mysteriously, and `apt` is not run concurrently.

## What the agent sees

- `/proc` is a **safe view**: harmless system files (`uptime`, `meminfo`, `cpuinfo`, ...) plus a copy-only listing of the VM's own processes. The server's processes and environment are not visible. (`ARK_VM_REAL_PROC=1` exposes the real one; do not.)
- `/dev` is the host's, plus an empty `/dev/net` so install scripts that create `tun` do not crash.
- DNS is the host's `/etc/resolv.conf`.
- Environment: a clean one (`HOME`, `PATH` with `~/.local/bin` and friends, `DEBIAN_FRONTEND=noninteractive`, `PIP_BREAK_SYSTEM_PACKAGES=1`) plus the variables you set in Settings. Nothing from the server's environment is inherited.
- Programs installed by `curl ... | sh` (uv, rustup, bun, deno, go) land on `PATH` even for non-interactive commands.

## Host mode

`ARK_SANDBOX=host` skips the VM: commands run directly in the container, file tools see the whole container (minus the secret files). Use it only where proot cannot run at all (some hosts block `ptrace`), and only inside a container you can throw away.

## Seeing what it builds

A web app the agent starts on `127.0.0.1:<port>` (1024-65535, not Ark-Agent's port) opens at `/preview/<port>/` on the site, behind the login. Redirects, root-relative links in HTML and `url(/...)` in CSS are rewritten. WebSockets and JavaScript that builds absolute paths (`fetch('/api')`) are not supported: give such an app a base path. `ARK_PREVIEW=0` disables it.
