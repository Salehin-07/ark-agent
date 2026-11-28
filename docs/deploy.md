# Deploying

Ark-Agent is one container (or one Python process) listening on `PORT`. It needs outbound HTTPS (model API, distro mirrors, GitHub for proot) and nothing inbound except the web port.

| Host | Notes |
|---|---|
| **Render** | The easiest. `render.yaml` is a free-plan blueprint (Docker runtime, health check `/healthz`). Render sets `PORT`, `RENDER_*` and HTTPS; Ark-Agent detects it, trusts the proxy headers, marks cookies `Secure` and turns on the keep-alive ping |
| **Fly.io, Railway, Koyeb, Heroku, Cloud Run, Azure Container Apps** | Deploy the Dockerfile. All are detected for proxy headers. Mount a volume at `/data` where the host offers one |
| **Any VPS** | `docker compose up -d` behind Caddy or nginx for HTTPS, or run `ark serve` under systemd (below) |
| **Your own machine, a phone with Termux** | `uv sync` then `uv run ark serve`. Termux needs `proot` installed; `ARK_VM_PROOT` points at it |

Set `ARK_PASSWORD` to something long. Without it the default password **`ark`** is used: fine for a first look on your own machine, not for anything reachable from the internet (the pages and the log warn until you change it in Settings > Account). The agent runs commands, so the login is the front door: put it behind HTTPS (every managed host does this for you).

## Free tiers and what gets lost

A free Render web service has **no persistent disk** and sleeps after 15 idle minutes:

- **Sleep**: `ARK_KEEPALIVE` is on by default on Render; the server pings its own public URL every 10 minutes, which keeps it awake without an external monitor.
- **Disk**: every deploy or restart starts from the image. Chats, settings (including saved provider keys), the agent's home and any packages it installed are gone. Provider keys survive if you set them as environment variables instead of saving them on the Settings page; the password survives if you set `ARK_PASSWORD`.

Ways to keep work, cheapest first:

1. **Let the agent push to Git.** Add a `GITHUB_TOKEN` (a fine-grained token limited to the repositories you want) under Settings > Environment, and ask the agent to commit and push finished work. This is the pattern that works on any free tier.
2. **Attach a disk** where the host offers one (Render paid plans, Fly volumes, Railway volumes): mount it at `/data`. Chats, keys, the password hash and the agent's home then survive. Packages installed in the VM do not (they live in the image's `/opt/ark/vm`): keep `~/.ark/setup.sh` up to date, or rebake by redeploying with `ARK_VM_PROFILES`.
3. Keep `~/.ark/setup.sh` and `ARK_VM_PROFILES` so a fresh VM is rebuilt automatically at first start.

Ark-Agent 1.0 has no built-in encrypted backup of the data folder (Rconsole has one; it is a candidate for a later version, see the changelog).

## Docker

```bash
docker build -t ark-agent .                                    # Alpine VM baked in (default: small and quick)
docker build --build-arg ARK_DISTRO=debian -t ark-agent .      # Debian: glibc, widest compatibility
docker run -d -p 5000:5000 -e ARK_PASSWORD=... -v ark-data:/data --memory 512m --cpus 0.5 ark-agent
```

The entrypoint fixes the ownership of `/data` and then drops to an unprivileged user (`ark`, uid 1000); set `ARK_RUN_AS_ROOT=1` only if you must. If the image build forbids `ptrace`, the VM is not baked in and is installed on first start instead (look for "VM could not be baked in" in the build log).

Memory limits: `--memory 256m` works for the server and light work; installing system packages and compiling Python or Node packages are what need more. See [low-resource.md](low-resource.md).

## systemd (no Docker)

```ini
[Unit]
Description=Ark-Agent
After=network-online.target

[Service]
User=ark
WorkingDirectory=/opt/ark-agent
Environment=ARK_DATA_DIR=/var/lib/ark-agent PORT=5000
EnvironmentFile=/etc/ark-agent.env
ExecStart=/opt/ark-agent/.venv/bin/ark serve          # after `uv sync` in /opt/ark-agent
Restart=on-failure
MemoryMax=512M

[Install]
WantedBy=multi-user.target
```

`/etc/ark-agent.env` holds `ARK_PASSWORD=...` (mode 0600). Terminate HTTPS in front (Caddy: `reverse_proxy 127.0.0.1:5000`) and set `ARK_TRUST_PROXY=1` and `ARK_COOKIE_SECURE=1`. For server-sent events, turn proxy buffering off for the site (the app sends `X-Accel-Buffering: no`, which nginx honours).

## Updating

Pull the new version (or redeploy the image) and restart. The data folder format is stable across 1.x. The VM is separate: `ark vm upgrade` for packages, `ark vm reset` for a new release.
