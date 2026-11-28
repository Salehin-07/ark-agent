# Configuration

Everything is an environment variable read once at start. Provider keys can also be set on the **Settings** page (stored on the server, never sent back to the browser). Changing a variable means restarting the server.

## Core

| Variable | Default | Meaning |
|---|---|---|
| `ARK_PASSWORD` | `ark` (default) | The login password. **Order of precedence: a password saved with `ark passwd` or on the Settings page, then `ARK_PASSWORD`, then the built-in default `ark`.** While the default (or `ark` itself) is in force, every page and the server log warn, and anyone who finds the site can sign in: set your own before exposing it. Saved passwords are stored hashed; changing it signs every other device out |
| `ARK_DATA_DIR` | `./data` (`/data` in Docker) | Chats, settings, secrets and the agent's home folder. Put it on a persistent disk to keep them |
| `ARK_VM_DIR` | `<data>/vm` (`/opt/ark/vm` in Docker) | The VM's root filesystem. The Docker image bakes it in here, outside the data disk, so a mounted disk does not hide it |
| `ARK_SANDBOX` | `vm` | `vm`: commands and files live inside the VM. `host`: the machine itself is the sandbox (for hosts where proot cannot run, and for tests). In host mode nothing confines the agent: run it in a container |
| `ARK_WORKDIR` | `<data>/workspace` | Where new chats start in host mode |
| `ARK_HOST`, `ARK_PORT` / `PORT` | `0.0.0.0`, `5000` | Where the web server listens (`PORT` is what Render and Heroku set) |
| `ARK_PROFILE` | `low` | `low` (8 threads, tight limits) or `normal` (32 threads) |
| `ARK_THREADS` | by profile | Worker threads. Each open chat stream holds one |
| `ARK_LOG_LEVEL` | `warning` | gunicorn log level |

## The VM

| Variable | Default | Meaning |
|---|---|---|
| `ARK_DISTRO` | `alpine` | `alpine`, `debian` or `ubuntu`, optionally with a release: `debian:bookworm`, `ubuntu:24.04`, `alpine:3.20`. Used for the first install; also the Docker build argument |
| `ARK_VM_AUTOINSTALL` | `1` | Install the VM in the background on start when it is missing. `0` leaves it to `ark vm install` |
| `ARK_VM_PROVISION` | `1` | After installing, install the `base` package profile (git, curl, ripgrep, jq, Python 3 and [uv](https://docs.astral.sh/uv/)) |
| `ARK_VM_PROFILES` | empty | Extra package profiles to install with `base`: `node`, `build`, `db`, `extra` (space or comma separated) |
| `ARK_VM_PROOT` | auto | Path of the proot binary to use. Otherwise a pinned static proot 5.5.0 is downloaded on x86-64, or the system's `proot` is used |
| `ARK_VM_ROOTFS_URL`, `ARK_VM_ROOTFS_SHA256` | empty | Use this root filesystem tarball instead of the catalog (mirrors, air-gapped installs, tests) |
| `ARK_VM_REAL_PROC` | `0` | `1` binds the real `/proc` into the VM. This exposes the server's own processes and their environment (secrets) to the agent. Leave it off |
| `PROOT_NO_SECCOMP` | unset | Set `1` to turn off proot's seccomp acceleration. Ark-Agent also does this by itself, once, if a probe fails |

## Web server and login

| Variable | Default | Meaning |
|---|---|---|
| `ARK_MIN_PASSWORD` | `8` | Minimum length for a password set through the app |
| `ARK_LOGIN_ATTEMPTS` | `6` | Wrong passwords per address before a lock-out |
| `ARK_LOGIN_LOCKOUT` | `300` | Lock-out length in seconds |
| `ARK_TRUST_PROXY` | on for known hosts | Trust `X-Forwarded-*` headers from the platform's proxy (Render, Railway, Fly, Koyeb, Heroku, Cloud Run, Azure are detected) |
| `ARK_COOKIE_SECURE` | on for known hosts | Mark the session cookie `Secure` (needs HTTPS) |
| `ARK_PREVIEW` | `1` | `0` turns off the `/preview/<port>/` proxy |
| `ARK_PUBLIC_URL` | platform's | The site's public URL, for the keep-alive ping |
| `ARK_KEEPALIVE` | on for Render | Ping `<public url>/healthz` so a free host does not sleep the service |
| `ARK_KEEPALIVE_INTERVAL` | `600` | Seconds between pings (60 to 3600) |
| `ARK_DOCS_DIR` | the repo's `docs/` | Where the agent's `ark_docs` tool reads the documentation |
| `ARK_RUN_AS_ROOT` | `0` | Docker entrypoint only: `1` skips dropping to the unprivileged `ark` user |

## Provider keys

Set one of these, or add the key on the Settings page. A key on the Settings page wins over the environment.

| Provider | Variables |
|---|---|
| Anthropic | `ANTHROPIC_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |
| Hugging Face | `HF_TOKEN`, `HUGGINGFACE_API_KEY`, `HUGGING_FACE_HUB_TOKEN`, `HUGGINGFACEHUB_API_TOKEN` |
| Groq | `GROQ_API_KEY` |
| Google Gemini | `GEMINI_API_KEY`, `GOOGLE_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |
| Mistral | `MISTRAL_API_KEY` |
| xAI | `XAI_API_KEY` |
| Together | `TOGETHER_API_KEY` |
| Cerebras | `CEREBRAS_API_KEY` |
| Fireworks | `FIREWORKS_API_KEY` |
| NVIDIA NIM | `NVIDIA_API_KEY` |
| OpenCode Zen | `OPENCODE_API_KEY`, `ZEN_API_KEY` |
| Ollama, LM Studio | `OLLAMA_API_KEY`, `LMSTUDIO_API_KEY` (usually none needed) |

## Agent behaviour (Settings page)

Default mode (`ask`), maximum steps per turn (40), parallel chats (2), compaction threshold (80 % of the context window), command timeout (120 s) and standing instructions are edited on the Settings page, not in the environment. They are stored in `<data>/agent/providers.json` next to the provider settings.

## Variables for the agent's commands

The Settings page (or `ark env set NAME VALUE`) stores variables that every command the agent runs can read, for example `GITHUB_TOKEN`. They are stored in `<data>/state/vm-env.json` (mode 0600). The agent can print them; give it only what it needs. Names starting with `ARK_` or `PROOT_`, and `PATH`, `HOME`, `LD_PRELOAD` and similar, are refused.

## Test-only

`ARK_TEST_BUSYBOX` (a static busybox binary, enables the real-VM tests) and `ARK_TEST_KEEP` (keep the test data directory). Used by `tests/`.
