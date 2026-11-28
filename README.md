<p align="center"><img src="ark/static/logo.png" alt="Ark-Agent" width="96"></p>

# Ark-Agent

**An autonomous AI coding and operations agent that lives in its own Linux VM, and runs on 256 MB of RAM and a tenth of a CPU.**

Ark-Agent is the agent from [Rconsole](https://github.com/Salehin-07/rconsole-ark), separated into a project of its own and rebuilt for tiny machines. You give it an API key for any model provider, open a chat page, and ask for work. It reads, edits and runs things with real tools inside a private Linux system that is installed for it when you deploy. Nothing else is needed: no database, no Docker daemon, no root access.

*Made by Md Abu Salehin.*

## Why it is small

| | |
|---|---|
| Server memory at idle | about 65 MB (gunicorn master 26 MB + one worker 39 MB, measured) |
| Dependencies | Flask, requests, gunicorn, managed with [uv](https://docs.astral.sh/uv/) and a lockfile. No database, no frontend build step, no Node.js on the server |
| The VM | [proot](https://proot-me.github.io/) path translation: no privileges, no daemon, **zero memory while idle**. Alpine (the default) is a few MB on disk; Debian and Ubuntu are larger but use glibc |
| CPU | one worker process, many threads; every wait is a blocking wait, nothing polls |

Details and tuning: [docs/low-resource.md](docs/low-resource.md).

## Quick start

### Render (free plan, 512 MB)

1. Fork this repository, then in Render choose **New > Blueprint** and point it at your fork (it reads [render.yaml](render.yaml)).
2. Enter `ARK_PASSWORD` when asked (leave it empty and the default password is `ark`: the site warns until you change it). Deploy.
3. Open the site, sign in, open **Settings**, add an API key for a provider (several have free tiers), and start a chat.

The Linux system is baked into the Docker image when it can be, otherwise it is installed in the background on first start (a few minutes at 0.1 CPU; the page tells you). Render's free disk is not persistent, so chats and files reset on each deploy: see [docs/deploy.md](docs/deploy.md) for what that means and the options.

### Docker

```bash
cp .env.example .env          # set ARK_PASSWORD and, optionally, a provider key
docker compose up -d          # http://localhost:5000
```

or `docker run -p 5000:5000 -e ARK_PASSWORD=... -v ark-data:/data ark-agent`. Debian instead of Alpine: `--build-arg ARK_DISTRO=debian`.

### Without Docker (Linux), with [uv](https://docs.astral.sh/uv/)

```bash
git clone https://github.com/Salehin-07/ark-agent && cd ark-agent
uv sync                                    # creates .venv from uv.lock
export ARK_PASSWORD='something-long'
uv run ark providers set groq --key gsk_...   # or use the Settings page later
uv run ark vm install                      # downloads the Linux system (Alpine by default) and a static proot
uv run ark serve                           # http://localhost:5000
```

No clone needed to try it: `uvx --from git+https://github.com/Salehin-07/ark-agent ark serve`.

Terminal only, no web server: `uv run ark chat`, or one headless turn with `uv run ark run --mode auto "add tests for utils.py"`.

## What it can do

- **Real tools in its own VM**: `bash` (foreground and background), `read`, `write`, `edit` (exact-match, with undo), `grep`, `glob`, `ls`, `web_fetch`, `web_search`, `preview`, task lists, questions to you, skills. See [docs/tools.md](docs/tools.md).
- **It knows who and where it is**: its prompt says what Ark-Agent is, what its VM can and cannot do, which commands are its own and which are yours, and how to work effectively on a tiny machine (batch tool calls, small outputs, one heavy process at a time, look facts up, verify before claiming).
- **Python the fast way**: [uv](https://docs.astral.sh/uv/) is installed in the VM and the agent is told to use it instead of pip and venv.
- **Any model**: Anthropic, OpenAI, OpenRouter, Hugging Face, Groq, Gemini, DeepSeek, Mistral, xAI, Together, Cerebras, Fireworks, NVIDIA NIM, OpenCode Zen, Ollama, LM Studio, or any OpenAI-compatible or Anthropic-style endpoint you add. See [docs/providers.md](docs/providers.md).
- **Four modes**: `plan` (read-only), `ask` (asks before edits and commands), `edit`, `auto`.
- **Chats like a modern agent**: saved sessions, search, continue, fork, undo, export, context meter with automatic compaction, `/` commands, `@file` mentions, project instructions (`AGENTS.md`), custom commands and [skills](docs/skills.md) (compatible with Claude Code / OpenCode skill folders).
- **See what it builds**: the agent starts an app in the VM and calls its `preview` tool, which checks the app answers and gives you a link (`/preview/<port>/` on the same site, behind the same login).
- **A phone-friendly UI** with 17 themes, a settings page for providers, the VM, environment variables and your password.
- **A CLI**: `ark serve | run | chat | sessions | providers | vm | env | passwd | doctor`. See [docs/cli.md](docs/cli.md).

## The VM

The agent never touches the server's own filesystem. Its file tools resolve every path *inside the VM's root filesystem* (symlinks included), and its commands run through proot with a rewritten, harmless `/proc`. Its home folder `/root` is a folder on the server's data disk, so its work survives a VM reset. It records system installs in `~/.ark/setup.sh`, so a fresh VM can be rebuilt with `ark vm setup`. Details: [docs/vm.md](docs/vm.md).

**proot is a path translation layer, not a security boundary.** Run Ark-Agent in a container, give it only the keys and tokens it needs, and read [docs/security.md](docs/security.md).

## Documentation

| | |
|---|---|
| [FEATURES.md](FEATURES.md) | every feature, by area |
| [docs/configuration.md](docs/configuration.md) | every `ARK_*` setting |
| [docs/deploy.md](docs/deploy.md) | Render, Docker, VPS, Fly/Railway/Koyeb, persistence and backups |
| [docs/low-resource.md](docs/low-resource.md) | running on 256-512 MB and 0.1 CPU |
| [docs/vm.md](docs/vm.md) | the Linux system: distros, packages, upgrades, resets |
| [docs/tools.md](docs/tools.md), [providers.md](docs/providers.md), [skills.md](docs/skills.md) | the agent |
| [docs/cli.md](docs/cli.md) | the `ark` command |
| [docs/architecture.md](docs/architecture.md) | how it is built |
| [docs/security.md](docs/security.md), [SECURITY.md](SECURITY.md) | threat model, reporting |
| [docs/troubleshooting.md](docs/troubleshooting.md) | when something does not work |
| [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) | project |

## Origin

Rconsole is a browser Linux console for hosting bots and sites on free tiers, and it carried a built-in agent. Ark-Agent keeps what made that agent good (tool loop, providers, sessions, skills, the VM confinement and its proot fixes) and drops everything that needs many users (accounts, dashboards, file manager, service supervisor, backups). One account, one VM, one purpose.

## License

MIT. See [LICENSE](LICENSE).
