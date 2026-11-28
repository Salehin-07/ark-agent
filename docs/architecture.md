# Architecture

```
 browser (agent page, settings page)            terminal (ark run / chat)
        |  JSON + server-sent events                     |
        v                                                v
   ark/app.py  Flask: login, CSRF guard, CSP, health, preview proxy
        |                         \
   ark/web.py  agent API          ark/settings_api.py  providers, VM, env, password, theme
        |
   ark/engine.py  the turn loop: prompt -> model -> tool calls -> results -> ... (one thread per chat)
     |        |          |            \
 providers  tools     store        skills / knowledge
 (HTTP)     (acts)    (chats on    (instructions, docs)
              |        disk)
         ark/sandbox.py  the only door to the outside world
              |
       +------+--------------------------+
       | VM: proot -r <rootfs> -b home    |   or   host mode (ARK_SANDBOX=host)
       +----------------------------------+
```

## Modules

| Module | Role |
|---|---|
| `config.py` | Environment-driven settings, paths, platform detection. Imports nothing heavy |
| `auth.py` | The one password (saved PBKDF2 hash, else `ARK_PASSWORD`, else the default), session fingerprints, login rate limiting |
| `app.py`, `wsgi.py`, `gunicorn_conf.py` | The Flask app and how it is served |
| `web.py` | The agent's HTTP API: sessions, send, stream, cancel, answer, fork, export, models, file suggestions |
| `settings_api.py` | Providers, options, VM actions, environment variables, password, theme |
| `engine.py` | The agent loop, system prompt, permission checks, context compaction, slash commands |
| `providers.py` | Provider catalogue, key storage, streaming clients (OpenAI-style and Anthropic-style), retries, model lists |
| `tools.py` | The tools, path confinement for them, background jobs, the bash guard |
| `store.py` | Chats as append-only JSON-lines files, an index, checkpoints for undo |
| `skills.py`, `knowledge.py` | Skills discovery and install; the agent's built-in manual and documentation lookup |
| `sandbox.py` | **Everything about where the agent runs**: VM install, proot launch, path confinement (`FsView`), state machine |
| `distros.py`, `setup.py`, `shims.py`, `guestshims.py`, `procview.py` | Root filesystem catalogue, package profiles, in-VM shims, the safe `/proc` view |
| `preview.py`, `keepalive.py`, `vmenv.py` | The preview proxy, the self-ping, variables for the agent's commands |
| `cli.py` | The `ark` command |

## One turn

1. `POST /api/agent/session/<id>/send` stores your message and starts a thread (`engine.start`). The reply is immediate.
2. The thread builds the system prompt (manual, environment, project instructions, skills list), sends the transcript and tool list to the provider, and streams the answer into an in-memory **event log** (`Run`).
3. Tool calls are checked against the mode (maybe an `ask` event waits for you), run through `tools.py` (which goes through `sandbox.py`), and their results are appended; loop until the model stops or limits are hit.
4. The browser follows the log with `GET .../stream?after=<seq>`. If the connection drops it reconnects from the last number it saw; nothing is lost. The finished transcript is on disk.

## State on disk (`ARK_DATA_DIR`)

```
state/            secret.key, auth.json (saved password hash), vm-env.json  mode 0700; no tool can read it
agent/providers.json                                                        provider keys and options, mode 0600
agent/users/ark/  sessions/*.jsonl, index, checkpoints                      chats
home/             the agent's /root (work/, .ark/, dotfiles)
vm/               (or ARK_VM_DIR) rootfs/, bin/proot, cache/, distro.json, .ready, .provisioned
```

The `users/ark` path is a leftover of the multi-user design the agent code came from: the account name is fixed (`config.OWNER`). The `user`/`sid` argument that many functions take is that constant; it keeps the door open for more accounts without rewriting the agent.

## The sandbox contract

`sandbox.py` offers: `fs()` (a `FsView` that maps view paths to host paths and back, confined to the VM's root and its one bind), `spec()` (argv + cwd + env for a command), `run()` (run and wait), and the VM lifecycle (`install`, `provision`, `upgrade`, `reset`, `autostart`, `status`, `doctor`). Tools never build paths or commands themselves. To support another backend (a real container runtime, a remote machine), implement those functions.

## HTTP surface

| Path | Notes |
|---|---|
| `/login`, `/logout`, `/healthz`, `/manifest.webmanifest` | No login needed except for logout's effect |
| `/agent`, `/settings` | The pages |
| `/api/agent/*` | Chats, streaming, models, file suggestions |
| `/api/settings`, `/api/settings/*`, `/api/vm`, `/api/vm/<action>` | Settings and the VM |
| `/preview/<port>/...` | Reverse proxy to an app in the VM (own CSRF/CSP rules: it is the agent's content). The agent reaches it through the `preview` tool |

All `/api` calls need the session cookie. State-changing requests are refused when `Sec-Fetch-Site: cross-site` or when `Origin` does not match the host.

## Testing

`tests/` has unit tests for every module in host mode, real-VM tests (proot plus a busybox root filesystem served by a local mirror), a fake OpenAI-compatible and Anthropic-compatible server for the agent loop, and jsdom checks for both pages. See [CONTRIBUTING.md](../CONTRIBUTING.md).
