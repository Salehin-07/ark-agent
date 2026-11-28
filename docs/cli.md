# The `ark` command

`ark` runs on the server (or your own machine; from a checkout prefix it with `uv run`). It is not available inside the agent's VM, and the agent knows that.

```
ark serve [--host H] [--port P] [--server builtin]
ark run [-p PROVIDER] [-m MODEL] [--mode MODE] [--cwd DIR] [-c] [-q] [PROMPT...]
ark chat [-p PROVIDER] [-m MODEL] [--mode MODE] [--cwd DIR]
ark sessions [list|show ID|delete ID]
ark providers [list|set ID|default ID|test ID|remove ID]
ark vm [status|install|setup|upgrade|reset|shell|exec|list|doctor]
ark env [list|set NAME [VALUE]|unset NAME]
ark passwd [PASSWORD]
ark doctor
ark --version
```

## `ark serve`

Starts the web server: gunicorn with one worker and a thread pool ([`gunicorn_conf.py`](../ark/gunicorn_conf.py)). On Windows, or if gunicorn is missing, it falls back to Werkzeug's threaded server (`--server builtin` forces this; fine for development). Also starts the VM set-up in the background when the VM is missing, and the keep-alive ping when enabled. `PORT` / `ARK_PORT` and `ARK_HOST` choose the address.

## `ark run` and `ark chat`

The agent without the web page. `ark run "task"` does one turn, streaming the answer to stdout and one line per tool to stderr, then exits (`0` ok, `1` error, `130` interrupted). Use `-q` for the answer only, `-c` to continue the latest chat, and `--mode auto` to let it act without asking. Without a terminal, permission questions are **denied** (and questions get their first option), so a script never hangs and never acts unasked.

`ark chat` is an interactive loop with the same slash commands as the web page (`/help`, `/mode`, `/compact`, `/undo`, `/skills`, ...). Permission prompts are answered with a number or text. Chats made here appear in the web page, and the other way round.

Both need an AI provider (`ark providers set ...`) and wait for the VM to be ready (printing progress).

## `ark providers`

```
ark providers                                   list every provider; * marks the default, "ready" ones have a key
ark providers set groq --key gsk_... [--model llama-3.3-70b-versatile]
ark providers set mygw --key K --base https://host/v1 --model m1 [--kind openai|anthropic] [--name "My gateway"]
ark providers default groq
ark providers test groq                         one tiny request; prints the result
ark providers remove groq                       forget the saved settings and key
```

The first provider that becomes ready is made the default. A key can also come from the environment (see [configuration](configuration.md)).

## `ark vm`

| Action | What it does |
|---|---|
| `status [--long]` | State, system, proot version, whether base tools were installed. `--long` also measures disk use |
| `install [NAME[:RELEASE]]` | Download and set up the Linux system (Alpine unless told otherwise), then install the base tools and uv. Waits and prints progress |
| `setup [PROFILE...]` | Install package profiles (`base`, `node`, `build`, `db`, `extra`), then run `~/.ark/setup.sh` if it exists |
| `upgrade` | Upgrade the system's packages in place (`apt-get upgrade` / `apk upgrade`) |
| `reset [--wipe-home] [--no-install] [--yes] [NAME]` | Delete the system and install a fresh one. The agent's home folder is **kept** unless `--wipe-home` |
| `shell` | A login shell in the VM, as you would use it yourself |
| `exec COMMAND...` | Run one command in the VM and print its output (`--timeout S`) |
| `list` | The systems that can be installed |
| `doctor` | The same checks as `ark doctor`, VM part |

See [vm.md](vm.md).

## `ark env`

Variables the agent's commands can read (`GITHUB_TOKEN`, ...). `ark env set NAME` without a value asks for it without echo. `ark env` lists names only.

## `ark passwd`

Sets the login password (asks twice, or give it as an argument; at least 8 characters, and not `ark`). The saved password replaces `ARK_PASSWORD` and the built-in default, and signs every browser out.

## `ark doctor`

Prints a checklist: platform, writable data folder, proot, VM installed, proot able to run it, state, AI provider, password source, and the memory this process has used. Exits non-zero if something needs attention.
