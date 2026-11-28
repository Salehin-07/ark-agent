# The agent's tools

Every tool acts inside the VM (or on the host in `ARK_SANDBOX=host`). A tool result shown to the model is capped (14,000 characters); the page keeps more for display.

| Tool | What it does | Kind |
|---|---|---|
| `bash` | Run a shell command in the working directory; returns output and exit code. `background=true` starts it detached (at most 2 at once); `timeout` up to 900 s, default 120 s (Settings). Output streams live to the page | exec |
| `bash_output` | Latest output of a background command | exec |
| `bash_kill` | Stop a background command | exec |
| `read` | A text file with line numbers (400 lines by default, up to 2,000; long lines are cut). Binary files are reported, not dumped | read |
| `write` | Create or fully replace a file; parent folders are made | edit |
| `edit` | Exact-text replacement in a file that was read first. The text must match once; several edits can be sent at once. Every change is checkpointed for `/undo` | edit |
| `grep` | Regular-expression search over file contents (skips `.git`, `node_modules`, binaries), as content, file list or counts | read |
| `glob` | Find files by pattern such as `**/*.py`, newest first | read |
| `ls` | List a directory, optionally as a tree (depth 1-3) | read |
| `web_fetch` | Fetch a page or text file as plain text. The content is treated as untrusted data. Cloud metadata (link-local) addresses are refused | net |
| `web_search` | Best-effort web search: titles, links, snippets | net |
| `preview` | Show a web app the agent started: checks that it answers on `127.0.0.1:<port>` (1024-65535), warns about absolute `fetch('/...')` and WebSockets, and returns the `/preview/<port>/` link (the chat shows an *Open* button). Available in every mode | net |
| `skill` | Load a skill (saved instructions and helper files). See [skills.md](skills.md) | meta |
| `ark_docs` | Read this documentation by command or topic, so the agent does not guess | meta |
| `todo_write` | Keep a visible task list for multi-step work | meta |
| `ask_user` | Ask you a question with 2-4 options (you can also type an answer) | meta |
| `exit_plan_mode` | Plan mode only: present the plan for approval | meta |

## Modes

| Mode | Tools | Asks before |
|---|---|---|
| `plan` | read-only tools only (no `edit`, `write`, `bash`) | nothing; finishes with `exit_plan_mode` for your approval |
| `ask` (default) | all | edits and commands that are not on the read-only list (`ls`, `cat`, `git status`, ... are allowed unasked) |
| `edit` | all | commands (edits are free) |
| `auto` | all | nothing |

Permission cards offer *Allow once*, *Always allow* (this kind of action, for the rest of the chat) and *Deny*. Switch with `/mode` or the chip in the composer.

## Guard rails

- **Paths are resolved inside the VM**, symlinks included; a link pointing outside the VM leads nowhere (tested).
- The server's secrets (`<data>/state`, `providers.json`) cannot be reached by the file tools even in host mode, and are not mounted in the VM.
- In host mode only, obviously destructive commands (`rm -rf /`, `mkfs`, `shutdown`, fork bombs, ...) are refused. In a VM they are allowed, because a VM can be reset.
- The same tool call repeated again and again stops the turn.
- Fetched pages and search results are marked as untrusted data, not instructions (see [security.md](security.md) for what this does and does not cover).

## Slash commands

`/help /new /sessions /model /provider /mode /plan /compact /context /undo /cwd /rename /fork /init /todos /export /skills /memory /cost /clear`, plus every skill and every custom command (`.ark/commands/NAME.md`, with `$ARGUMENTS`). `@path` in a message attaches a file.

## Project instructions

`AGENTS.md` (or `.ark/AGENTS.md`) in the working directory or its parents is added to the prompt, like in other agents. `/init` asks the agent to write one for the project.
