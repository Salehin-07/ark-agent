# Skills, commands and project instructions

A **skill** is a folder with a `SKILL.md` that teaches the agent a kind of task: a short front-matter (`name`, `description`) followed by instructions and optional helper files. The agent sees only the names and descriptions until it needs one, then loads it with the `skill` tool. Ark-Agent reads the same folders as other agents:

| Where | Scope |
|---|---|
| `<project>/.ark/skills`, `.claude/skills`, `.agents/skills`, `.opencode/skills` (the working directory and up to five parents) | project |
| the same names under the agent's home (`~/.ark/skills`, ...) and `~/.config/opencode/skills` | global |
| `ark/bundled_skills/` in the install (read-only) | built-in |

The nearest definition of a name wins. One skill ships built in: `find-skills`, which helps the person find an installable skill.

## Managing skills

In the chat: `/skills` lists them, `/skills add <owner/repo or github link> [skill names] [--project]` installs one (for example `/skills add anthropics/skills frontend-design`), `/skills new <name>` scaffolds one, `/skills remove <name>`. The installer only downloads from GitHub (`github.com`, `codeload.github.com`, `raw.githubusercontent.com`), caps archives at 60 MB and files at 1 MB, and refuses unsafe paths.

**The agent never installs a skill by itself**: a skill is text the agent would then follow, so *you* install it after seeing what it is.

## Custom commands

A Markdown file `.ark/commands/review.md` becomes `/review`. The first line (`# Review code`) is its description; `$ARGUMENTS` is replaced by what you type after the command.

## Project instructions

`AGENTS.md` or `.ark/AGENTS.md` in the working directory (or a parent) is added to the system prompt. `/memory` shows what was loaded. Keep it short: it costs tokens on every turn.

## Standing instructions

Settings > Agent behaviour > *Standing instructions* is text added to every chat (language, style, rules). Up to 8,000 characters.
