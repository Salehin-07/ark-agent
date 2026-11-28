# Running on 256-512 MB and a tenth of a CPU

The design goal. This page says what is done for it, what was measured, and what still costs resources (and therefore what to avoid).

## Measured

On Python 3.12, Linux x86-64, host mode, nothing running:

| Process | Resident memory |
|---|---|
| gunicorn master | 26 MB |
| gunicorn worker (Flask, the agent, all modules loaded) | 39 MB |
| **Total at idle** | **about 65 MB** |

`ark doctor` prints the peak memory of its own process on your machine. A chat turn adds a few MB for the request and the event log; the model runs on the provider's servers, not on yours.

## What keeps it small

- **One worker, many threads** (`ark/gunicorn_conf.py`): a second worker would double the memory, and the agent's running chats live in the process anyway. 8 threads in the `low` profile (`ARK_THREADS`, or `ARK_PROFILE=normal` for 32).
- **Three small dependencies**, no database, no ORM, no frontend build. The pages are hand-written JavaScript and CSS (about 110 KB of JavaScript and CSS, plus 108 KB of fonts).
- **Lazy imports**: `requests` is loaded where it is needed; no heavy library is imported at start.
- **`MALLOC_ARENA_MAX=2`** in the Docker image: glibc otherwise keeps a malloc arena per thread, which wastes tens of MB with a thread pool.
- **Heartbeat files in RAM** (`worker_tmp_dir=/dev/shm`) so gunicorn does not touch the disk every few seconds.
- **No keep-alive connections** (`keepalive = 0`): idle connections would otherwise hold a graceful shutdown for its full timeout.
- **No polling**: waits are blocking waits (a condition variable for the event stream, one ping per 10 minutes for keep-alive). The browser reconnects a dropped stream from the last event it saw, so a phone losing signal costs nothing.
- **Context management**: long chats are summarised at 80 % of the model's window instead of growing without bound; tool output given to the model is capped at 14,000 characters; chat logs are append-only files, read lazily.
- **The VM is proot**: no daemon, no virtual machine, no second kernel. Idle cost is zero. The base package set is deliberately small.
- **The VM is baked in at build time**, so the slow, CPU-hungry part (extracting a root filesystem, `apt-get install`) happens on the build machine and not on a 0.1-CPU instance.

## What still needs resources

Be honest about the agent's own workload; these happen *inside* the VM and share the same budget:

| Task | Cost | Advice |
|---|---|---|
| `apt-get install` / `apk add` | CPU-bound, a minute or more at 0.1 CPU, plus disk | Bake what you need (`ARK_VM_PROFILES`, `~/.ark/setup.sh`) |
| `uv add` / `uv pip install` of packages with native code, `npm install` of large trees | Memory spikes of 200-500 MB (compilers, bundlers) | Prefer wheels (uv picks them); install on a bigger machine for heavy projects; use Alpine's `apk add py3-...` where it exists |
| Compiling (`gcc`, `cargo`, `webpack`) | The usual OOM killers on 256 MB | Avoid, or raise the limit temporarily |
| Running a web app plus a database | Each is a process | Use SQLite |
| Many parallel chats | `max_runs` (default 2) caps simultaneous turns | Leave it low |

The agent is told the size of the machine in its manual ("avoid heavy builds, big downloads and many parallel processes unless the task needs them"). If the container is killed for memory, the page reconnects when it restarts and the chat transcript is intact; the turn that was running is marked interrupted.

## Choosing settings for tiny hosts

| Setting | Suggestion |
|---|---|
| `ARK_DISTRO=alpine` | The default: smallest image, fastest install, least disk. Use `debian` if you hit musl problems with Python wheels |
| `ARK_PROFILE=low` | The default |
| `ARK_VM_PROFILES` | Leave empty; add `node` or `build` only if you need them |
| Agent behaviour > parallel chats | 1 on 256 MB |
| Agent behaviour > max steps | Lower it to bound a runaway turn |
| `ARK_KEEPALIVE_INTERVAL` | 600 is fine; it is a single tiny request |

## CPU

At 0.1 CPU everything is slower but nothing needs more than a sliver: the server mostly sleeps. Expect the first page load, the password check (200,000 PBKDF2 rounds: about a second) and any `apt` or compile step to be the slow parts. The model's thinking time dominates a chat turn anyway.
