# Troubleshooting

Start with `ark doctor`. It checks the platform, the data folder, proot, the VM, the provider and the password.

## The page says the Linux system is still being set up

First start without a baked VM: it downloads and extracts a root filesystem and installs the base tools. At 0.1 CPU that can take several minutes. Watch the log, or run `ark vm status`. If it ends in `failed`, the message says why; fix it and run `ark vm install` (or reset: `ark vm reset`).

## "proot cannot run on this host (ptrace may be blocked)"

proot needs the `ptrace` system call. Some sandboxes (gVisor, some hardened Kubernetes and serverless platforms, Docker with a strict seccomp profile) block it. Options: run on a host that allows it, add `--cap-add SYS_PTRACE` (Docker) or a seccomp profile that permits `ptrace`, or use `ARK_SANDBOX=host` inside a container you can throw away (the VM's confinement is then gone; see [security.md](security.md)).

If it fails only with seccomp acceleration, Ark-Agent retries once with `PROOT_NO_SECCOMP=1` by itself and remembers.

## "this proot is too old for this system"

Some systems (Ubuntu 26.04, with its Rust coreutils) need proot 5.5.0 or newer. On x86-64 Ark-Agent downloads one; on arm64 install a recent `proot` and set `ARK_VM_PROOT`, or choose an older release: `ark vm reset ubuntu:24.04`.

## No proot download (air-gapped, GitHub blocked)

Put a proot binary somewhere and set `ARK_VM_PROOT=/path/proot`. For root filesystems, host a tarball and set `ARK_VM_ROOTFS_URL` (and `ARK_VM_ROOTFS_SHA256`).

## "Wrong password" or a lock-out

Six wrong tries lock that address for 5 minutes (`ARK_LOGIN_ATTEMPTS`, `ARK_LOGIN_LOCKOUT`). If you lost the password: run `ark passwd` on the server (`uv run ark passwd` from a checkout). A password saved that way or on the Settings page replaces `ARK_PASSWORD`, so changing the variable alone will not help once one was saved; deleting `<data>/state/auth.json` returns to `ARK_PASSWORD` (or the default `ark`).

## No answer from the agent, or "No AI provider is set up"

Settings > AI providers: add a key, Save, press **Test**. Or `ark providers`. A provider with a key but without tool calling support will answer but never act: choose a model that supports tools. "401/403" means the key is wrong or lacks access to the model; "429" is the provider's rate limit (the agent retries with backoff and says so).

## The model keeps repeating itself, or stops after a few steps

"Stopped: the agent kept repeating the same call" is the loop guard. Rephrase, or switch to a stronger model. "Stopped after N steps" is the step limit (Settings > Agent behaviour). Long chats compact automatically; `/compact` does it now.

## A command in the chat times out

The default is 120 s (max 900). The agent is told to use `background=true` for long jobs. Raise the default in Settings > Agent behaviour > Command timeout.

## `apt-get`, `apk` or `uv` is killed or very slow

Out of memory or CPU. See [low-resource.md](low-resource.md). On 256 MB, install heavy things on a bigger machine or bake them into the image.

## `apt-get` prints warnings about `/proc`, `systemd`, `udev`

Harmless under proot; shims keep the known ones quiet and make the installs succeed. If a package's post-install script fails, the agent can usually continue with `dpkg --configure -a` or skip it.

## A web app does not appear at `/preview/<port>/`

- It must listen on `127.0.0.1` or `0.0.0.0` (not a Unix socket), on a port from 1024 to 65535 other than Ark-Agent's.
- "nothing is listening on port N" means the process is not running: start it with `background=true` and check `bash_output`.
- Pages that call `fetch('/api/...')` with a leading slash hit Ark-Agent, not the app. Give the app a base path or use relative URLs.
- WebSockets are not proxied.

## Chats are gone after a redeploy

No persistent disk. See [deploy.md](deploy.md#free-tiers-and-what-gets-lost).

## The server restarts by itself on a free host

Probably the memory limit. `ARK_PROFILE=low` (default), `ARK_THREADS=4`, parallel chats 1, and avoid compiling inside the VM.

## Docker build says "VM could not be baked in"

The build machine forbids `ptrace`. Not fatal: the VM installs on first start. To avoid the wait, build on a machine that allows it, or push an image built elsewhere.

## Windows

The server runs (`ark serve` falls back to Werkzeug), but the VM needs Linux. Use WSL2, Docker, or `ARK_SANDBOX=host`.
