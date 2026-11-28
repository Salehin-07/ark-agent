# Features

Everything Ark-Agent does, by area. Settings are in [docs/configuration.md](docs/configuration.md).

## The agent
- Autonomous tool loop: plan, act, observe, continue, up to a step limit (default 40), with a loop guard that stops a model repeating the same call.
- 17 tools: `bash` (foreground and background, live output, timeout up to 900 s), `bash_output`, `bash_kill`, `read`, `write`, `edit` (exact match, multi-edit, undo checkpoints), `grep`, `glob`, `ls`, `web_fetch`, `web_search`, `preview`, `skill`, `ark_docs`, `todo_write`, `ask_user`, `exit_plan_mode`. See [docs/tools.md](docs/tools.md).
- Four modes: `plan` (read-only, ends with an approval card), `ask`, `edit`, `auto`; permission cards with *Allow once* / *Always allow* / *Deny*.
- Visible task list, questions with options, `@file` attachments, project instructions (`AGENTS.md`), standing instructions, custom commands, [skills](docs/skills.md).
- Knows who and where it is: its prompt names it (Ark-Agent, made by Md Abu Salehin), describes its VM and limits, separates its own shell commands from the `ark` commands only the person can run, and tells it to be effective and efficient on a tiny machine (batch independent calls, read only what it needs, keep output small, look facts up, verify before claiming, lead with the result). The `ark_docs` tool covers the details.
- Python with **uv**: installed in the VM, and the agent is told to use it (`uv init/add/run/venv/pip`, `uvx`) instead of pip and venv.
- **Previews are a tool**: after starting an app the agent calls `preview`, which checks that it answers and returns the link; the chat shows an *Open* button.
- Writes where it should: works in the current project folder, or makes a named folder for a new project in `/root/work`.

## Chats
- Saved sessions (append-only files, cheap to write and list), search, continue, rename, **fork**, export as Markdown, delete.
- `/undo` restores files as they were before the last turn (the last 15 turns are checkpointed).
- Context meter and **automatic compaction** at a configurable threshold; the full transcript is never rewritten. `/compact`, `/context`, `/cost`.
- Streams over server-sent events and **resumes** after a dropped connection from the last event seen.
- Runs continue while the page is closed; reopening a chat re-attaches to the running turn.

## Providers
- 16 built-ins (Anthropic, OpenAI, OpenRouter, Hugging Face, Groq, Gemini, DeepSeek, Mistral, xAI, Together, Cerebras, Fireworks, NVIDIA NIM, OpenCode Zen, Ollama, LM Studio) plus any custom OpenAI-compatible or Anthropic-style endpoint. See [docs/providers.md](docs/providers.md).
- Keys from the environment or stored server-side; never shown again, never given to the model, scrubbed from output.
- Model picker fed by the provider's own model list; retries with backoff on rate limits and transient errors; context window learned from the provider when it reports it.

## The VM
- One Linux system (Alpine by default, or Debian or Ubuntu) run with proot: no privileges, no daemon, no idle memory.
- **Installed for you at deploy time** (baked into the Docker image, otherwise in the background on first start), checksum-verified, with base tools.
- Package profiles (`base`, `node`, `build`, `db`, `extra`), `~/.ark/setup.sh` for rebuilding the system after a wipe, in-place upgrades, resets that keep the agent's home.
- A safe `/proc`, a clean environment, shims for the tools that misbehave under proot (`ln`, `ps`, `top`, `journalctl`, `udevadm`, ...), automatic seccomp fallback, `apt` made non-interactive.
- **Host mode** for hosts where proot cannot run. See [docs/vm.md](docs/vm.md).
- **Preview proxy**: apps the agent runs open at `/preview/<port>/` behind the login, with redirects and root-relative links rewritten; the `preview` tool is how the agent hands you the link.

## Web UI
- Mobile-first chat page and **responsive** settings page (section navigation, a sidebar on wide screens, 44 px touch targets, no horizontal overflow, themes that apply on both pages), 17 themes, installable (PWA manifest), keyboard-friendly, no framework and no build step.
- Settings: providers (add, test, set default, forget, custom), agent behaviour, VM (status, install more, upgrade, reset), environment variables for the agent's commands (write-only), **password change** (current, new, repeat; signs other devices out), theme.
- Shows VM set-up progress in the chat until it is ready.

## CLI
`ark serve | run | chat | sessions | providers | vm | env | passwd | doctor`. Headless `ark run` for scripts (denies permission prompts when there is no terminal). See [docs/cli.md](docs/cli.md).

## Operations
- uv-managed project (`uv.lock`), Docker image built with uv (multi-arch via the release workflow), `docker-compose.yml`, Render blueprint, systemd unit in [docs/deploy.md](docs/deploy.md).
- Keep-alive self-ping for free hosts (on by default on Render), proxy-header trust and secure cookies auto-detected for Render, Railway, Fly, Koyeb, Heroku, Cloud Run, Azure.
- gunicorn tuned for tiny machines (one worker, threads, no keep-alive, RAM heartbeat, no control socket); `MALLOC_ARENA_MAX=2`. About 65 MB idle. See [docs/low-resource.md](docs/low-resource.md).
- `/healthz`, Docker `HEALTHCHECK`, `ark doctor`.

## Security
Single password (saved hash, else `ARK_PASSWORD`, else the default `ark` with warnings on every page and in the log) with PBKDF2, lock-out and session invalidation on change, CSRF guard, strict CSP, secrets outside any tool's reach, path confinement inside the VM, unprivileged container user, pinned and verified downloads. See [docs/security.md](docs/security.md).

## Quality
136 automated tests: agent loop against fake OpenAI- and Anthropic-style servers, real-VM tests with proot (including serving an app from inside the VM and previewing it), uv installation, the agent's prompt and preview tool, web and CLI tests, preview proxy tests, distro resolver tests, documentation drift tests (every `ARK_*` variable, command, tool and provider must be documented), and jsdom checks of both pages. CI runs them on Python 3.11 and 3.13.

## Not included (on purpose)
Multiple users, a file manager, a service supervisor, a dashboard, encrypted backups, WebSocket previews, more than one VM, Arch/Kali systems. These belonged to Rconsole's job (hosting) rather than the agent's. See the roadmap in [CHANGELOG.md](CHANGELOG.md).
