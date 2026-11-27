"""Environment variables handed to every command the agent runs (for example a ``GITHUB_TOKEN`` for ``git push``).

Stored in ``<data>/state/vm-env.json`` (mode 0600). They are *given to the agent on purpose*: it can read them with
``env``. The provider API keys are never in here; they live in ``providers.json``, which no tool can open.
"""
import json
import os
import re

from . import config

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
RESERVED = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "PWD", "OLDPWD", "LD_PRELOAD", "LD_LIBRARY_PATH", "BASH_ENV", "ENV",
            "IFS", "PS1")


def _file():
    return config.STATE_DIR / "vm-env.json"


def load():
    try:
        d = json.loads(_file().read_text())
        return {k: str(v) for k, v in d.items() if isinstance(k, str) and NAME.match(k)}
    except (OSError, ValueError, AttributeError):
        return {}


def save(env):
    config.ensure_private_dir(config.STATE_DIR)
    tmp = _file().with_name("vm-env.json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(env, f, indent=1)
    os.replace(tmp, _file())


def check(name, value):
    """Raise ``ValueError`` if ``name``/``value`` may not be stored."""
    if not NAME.match(name or ""):
        raise ValueError("a name is letters, digits and underscores, and does not start with a digit")
    if name.upper() in RESERVED or name.upper().startswith(("ARK_", "PROOT_")):
        raise ValueError(f"{name} is reserved")
    if len(value) > 4096 or "\x00" in value:
        raise ValueError("that value is too long or has a NUL byte")


def set_var(name, value):
    check(name, value)
    env = load()
    if len(env) >= 64 and name not in env:
        raise ValueError("at most 64 variables")
    env[name] = value
    save(env)


def unset(name):
    env = load()
    if env.pop(name, None) is not None:
        save(env)
        return True
    return False
