# Changelog

## 1.0.0

First release: the agent of [Rconsole](https://github.com/Salehin-07/rconsole-ark) (v1.5.x), separated into a standalone project and rebuilt for 256-512 MB of RAM and 0.1 CPU.

### Ported from Rconsole
- The agent engine: tool loop, permission modes, context compaction, slash commands, undo checkpoints, loop guard.
- The 16 tools, with their path confinement, background jobs and output limits.
- The provider layer (16 built-in providers, custom endpoints, streaming for OpenAI-style and Anthropic-style APIs, retries, model lists, key scrubbing).
- Sessions (append-only files), skills (Claude Code / OpenCode compatible), project instructions, the chat UI.
- The proot VM machinery: distro resolvers with published checksums, strict extraction, resolv.conf and apt fixes, the shims, the safe `/proc` view, the seccomp fallback.

### New
- **One VM, installed at deploy time**: baked into the Docker image, with a background install on first start as the fallback; base tools installed automatically; package profiles; `~/.ark/setup.sh`; in-place upgrades; resets that keep the home folder.
- A **single-account design**: password from `ARK_PASSWORD` or a hash in the data folder (generated and printed once if neither), PBKDF2, login lock-out, CSRF guard, strict CSP.
- A **settings page** (providers, agent behaviour, VM, environment variables, password, theme) and a login page, replacing Rconsole's dashboard.
- The **`ark` CLI**: `serve`, `run` (headless), `chat`, `sessions`, `providers`, `vm`, `env`, `passwd`, `doctor`.
- **Preview proxy** (`/preview/<port>/`) so you can open what the agent builds.
- **Host mode** (`ARK_SANDBOX=host`) for hosts where proot cannot run.
- Low-resource tuning: one worker with threads, no keep-alive, RAM heartbeat, lazy imports, `MALLOC_ARENA_MAX=2`; about 65 MB idle.
- Keep-alive self-ping, platform detection (Render, Railway, Fly, Koyeb, Heroku, Cloud Run, Azure).
- The agent's manual rewritten for its new home; `ark_docs` tool replaces `rconsole_docs`.
- Docker image (unprivileged user), compose file, Render blueprint, CI and release workflows.
- Full documentation set, with tests that fail when the docs drift from the code.

### Removed (Rconsole-only)
Multi-user accounts and admin roles, the browser console, file manager, dashboard, service supervisor, `expose`, encrypted backup, repo storage, VM snapshots, multiple VMs, Arch and Kali systems.

### Known limits
- Not yet run on a real Render deployment, in a real `docker build`, or against the real distro mirrors from the build environment: the VM install was verified with proot against a busybox root filesystem served locally, and the resolvers are the ones Rconsole used in production.
- No built-in backup of the data folder: on hosts without a persistent disk, have the agent push work to Git ([docs/deploy.md](docs/deploy.md)).
- The VM is not a security boundary ([docs/security.md](docs/security.md)).

### Roadmap (not promised)
Encrypted backup of the data folder to a private Git repository; a second account; MCP client support; a real container backend as an alternative to proot; Arch.
