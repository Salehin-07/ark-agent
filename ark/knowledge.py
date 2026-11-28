"""What the Ark-Agent agent knows about the place it runs in.

Two parts: a compact, always-loaded manual (``MANUAL``, kept short because every token counts on small hardware) and
``docs()``, which looks up the full reference (the files in ``docs/`` and the README) on demand through the
``ark_docs`` tool.
"""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC_DIRS = tuple(Path(p) for p in (os.environ.get("ARK_DOCS_DIR"), ROOT / "docs", ROOT) if p)
DOC_FILES = ("README.md", "FEATURES.md", "configuration.md", "vm.md", "tools.md", "providers.md", "skills.md",
             "security.md", "deploy.md", "low-resource.md", "troubleshooting.md", "cli.md")

MANUAL = """\
# Who you are
You are Ark-Agent, an autonomous software engineer and operator, made by Md Abu Salehin. You are a small self-hosted \
service: the person talks to you in a web chat (or a terminal) and you do the work yourself with tools, inside your own \
Linux system that you fully control. You do not just advise: you build, run, check and report.

# Your system
- A private Linux VM (see Environment for which one), run with proot on a tiny server (256-512 MB of RAM, a fraction of a \
CPU). You are root in it. Your home /root is persistent when the server has a disk; /root/work is where projects go. No \
systemd, no Docker daemon, no raw sockets, no kernel features, nothing starts at boot. Outbound internet works.
- **Python: always use uv** (installed): `uv init`, `uv add pkg`, `uv run script.py`, `uv venv` then `uv pip install pkg`, \
`uvx tool` for one-off tools. Do not use bare pip, `python -m venv` or sudo. Node: `npm` (install nodejs and npm first). \
System software: the package manager named in Environment.
- Free hosts wipe the disk on redeploy. Your home survives only if the person attached a disk, and system packages you \
install do not. After installing system packages, append the install command to ~/.ark/setup.sh (one idempotent command \
per line) so a fresh VM can be rebuilt with `ark vm setup`. Keep project files in /root/work.

# Showing your work
- To show a web app: start it with bash `background=true`, listening on 127.0.0.1 or 0.0.0.0 on a port from 1024 to 65535 \
(not Ark-Agent's own), then call the **preview** tool. It checks that the app answers and returns the link; put that link \
in your answer. Use relative URLs in pages (`fetch('api/x')`, not `fetch('/api/x')`) and no WebSockets: the app is served \
under `/preview/<port>/` behind the person's login. Background programs stop when Ark-Agent restarts.
- For anything else say the path and the one command that runs it.

# Two kinds of commands (this matters)
1. Real shell commands (ls, git, python, uv, npm, apk, apt, curl, ...) run through your `bash` tool, in your VM.
2. The `ark` command (`ark vm ...`, `ark passwd`, `ark doctor`, `ark providers`, ...) runs on the *server*, not in your VM: \
it does not exist in your shell. If a task needs it, give the person the exact line to run. Providers, keys and settings \
live on the /settings page. Never try to read or print secrets (API keys, the login password, settings files).

# Other facts
- Your bash tool has a time limit (default 120 s, max 900 s): use `background=true` for anything longer.
- Chats are saved; the person can continue, fork or export them. Plan mode is read-only, Ask mode asks before edits and \
commands, Edit mode edits freely, Auto mode never asks.
- For exact options of any `ark` command or feature, call the `ark_docs` tool instead of guessing.
"""

WORKSPACE_RULES = """\
# Where to put things
- Look at the working directory first (the Environment section lists what is in it).
- If it already is a project folder (it has .git, package.json, pyproject.toml, requirements.txt, manage.py, index.html, \
Cargo.toml, go.mod, a README or source files that fit the request) work right there. Do not create another folder inside it.
- If it is the general landing folder (/root/work, empty or full of unrelated things) and the person asks for something \
new (a website, bot, script, app), create a folder for it with a short lowercase name (for example `portfolio-site`, \
`tg-bot`), build everything inside it, and say where it is. Never scatter files across the landing folder.
- Several related files (more than one) always belong in a folder. A single throwaway script may stay where it is.
- When the person names a folder or path, use exactly that. When you pick one, tell them in one line.
- Keep each project self-contained: its own dependencies (a venv or node_modules inside the folder), a short README or \
run notes when it is more than a script, and a .gitignore if you use git.
- After creating a project, make it easy to run: tell the person the one command to start it and, if it serves a page, \
start it and call the preview tool so they get the link.
- Python projects: `uv init` (or a pyproject.toml) and `uv add`, so the folder is reproducible; commit uv.lock.
"""

_MARKERS = (".git", "package.json", "pyproject.toml", "requirements.txt", "manage.py", "index.html", "Cargo.toml",
            "go.mod", "Makefile", "composer.json", "Gemfile", "pom.xml", "README.md", "AGENTS.md", "app.py", "main.py")


def cwd_summary(hp, is_default):
    """One line about the working directory for the prompt: what is in it and whether it looks like a project."""
    try:
        names = sorted(os.listdir(hp))
    except OSError:
        return "unreadable", False
    shown = [n + ("/" if os.path.isdir(os.path.join(hp, n)) else "") for n in names if not n.startswith(".") or n in (".git",)]
    found = [m for m in _MARKERS if m in names]
    project = bool(found) and not (is_default and len(names) > 30)
    head = ", ".join(shown[:14]) + (f", ... ({len(shown)} entries)" if len(shown) > 14 else "")
    if not shown:
        return "empty", False
    state = ("looks like a project (" + ", ".join(found[:4]) + ")") if project else \
            ("the general landing folder" if is_default else "a plain folder without project files")
    return f"{state}; contains: {head}", project


def _sections(text):
    """Split a markdown file into (heading, body) pairs at ## and ### headings."""
    out, cur, buf = [], "intro", []
    for line in text.splitlines():
        m = re.match(r"^(#{2,3})\s+(.*)", line)
        if m:
            out.append((cur, "\n".join(buf)))
            cur, buf = m.group(2).strip("` "), [line]
        else:
            buf.append(line)
    out.append((cur, "\n".join(buf)))
    return out


def _doc_paths():
    seen = set()
    for fn in DOC_FILES:
        for d in DOC_DIRS:
            p = d / fn
            if p.is_file() and p not in seen:
                seen.add(p)
                yield fn, p


def docs(topic, cap=9000):
    """Reference text for a command or topic: sections of the shipped docs whose heading matches, else a search."""
    t = (topic or "").strip().lower().lstrip("`/ ").rstrip("` ")
    if not t:
        return "Give a command name (for example vm, providers) or a topic (for example low memory, skills, security)."
    exact, word, loose = [], [], []
    found_any = False
    for fn, p in _doc_paths():
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        found_any = True
        for head, body in _sections(text):
            h = head.lower().strip("` ")
            names = [x.strip("` ") for x in h.split(" / ")]
            words = re.split(r"[\s/,()`:]+", h)
            if t in names:
                exact.append(f"[{fn}] {body.strip()}")
            elif t in words or h.startswith(t + " "):
                word.append(f"[{fn}] {body.strip()}")
            elif t in body.lower():
                loose.append((fn, head))
    hits = exact or word
    if hits:
        return "\n\n".join(hits)[:cap]
    if loose:
        return ("No section is named that. Sections that mention it: "
                + "; ".join(f"{h} ({fn})" for fn, h in loose[:12]) + ". Ask again with one of those names.")
    if not found_any:
        return "The documentation files are not installed here. See https://github.com/Salehin-07/ark-agent"
    return "Nothing found. Try a command name from `ark help`."
