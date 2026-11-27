"""Central, environment-driven configuration for Ark-Agent.

Everything tunable is an ``ARK_*`` environment variable, read once at import. Nothing here touches the network or
starts a thread, so importing it is free (that matters on a 256 MB machine).

Environment variables (the full list with defaults is in ``docs/configuration.md``)
-----------------------------------------------------------------------------------
``ARK_DATA_DIR``       Where sessions, keys, the agent's home folder and state live (default ``./data``). Point it at
                       a persistent disk to keep chats and work across deploys.
``ARK_VM_DIR``         Where the VM's root filesystem lives (default ``<data>/vm``). The Docker image bakes the VM
                       into ``/opt/ark/vm`` so a fresh deploy has it ready at once.
``ARK_PASSWORD``       The login password. If unset, a random one is generated on first start and printed once.
``ARK_SANDBOX``        ``vm`` (default: commands and files live inside the VM) or ``host`` (the container itself is
                       the sandbox; for hosts where proot cannot run, and for tests).
``ARK_DISTRO``         ``debian`` (default), ``alpine``, ``ubuntu`` or ``arch``, optionally ``name:release``.
``ARK_PORT`` / ``PORT``, ``ARK_HOST``  Where the web server listens (default 0.0.0.0:5000).
"""
import os
import secrets
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER = "ark"                    # the one account. Kept as a name so the store layout could one day hold more


def env_str(name, default=""):
    val = os.environ.get(name)
    return default if val is None or val == "" else val.strip()


def env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None or val == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def env_int(name, default, lo=None, hi=None):
    try:
        n = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        n = default
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


DATA_DIR = Path(env_str("ARK_DATA_DIR", "./data")).expanduser().resolve()
VM_DIR = Path(env_str("ARK_VM_DIR", str(DATA_DIR / "vm"))).expanduser().resolve()
HOME_DIR = DATA_DIR / "home"             # becomes /root inside the VM (the agent's persistent workspace)
STATE_DIR = DATA_DIR / "state"           # secrets: signing key, password hash, VM environment. Off limits to the agent

SANDBOX = env_str("ARK_SANDBOX", "vm").lower()
if SANDBOX not in ("vm", "host"):
    SANDBOX = "vm"
HOST_WORKDIR = Path(env_str("ARK_WORKDIR", str(DATA_DIR / "workspace"))).expanduser()   # cwd when ARK_SANDBOX=host

HOST = env_str("ARK_HOST", "0.0.0.0")
PORT = env_int("ARK_PORT", env_int("PORT", 5000), 1, 65535)

MIN_PASSWORD = env_int("ARK_MIN_PASSWORD", 8, 1, 128)
LOGIN_ATTEMPTS = env_int("ARK_LOGIN_ATTEMPTS", 6, 1, 1000)
LOGIN_LOCKOUT = env_int("ARK_LOGIN_LOCKOUT", 300, 1, 86400)

# Memory profile. "low" (default) is tuned for 256-512 MB; "normal" lifts the limits for a bigger machine.
PROFILE = env_str("ARK_PROFILE", "low").lower()
if PROFILE not in ("low", "normal"):
    PROFILE = "low"


def detect_platform(environ=None):
    """Recognise a managed host from its environment. Returns ``(name, public_hostnames)``; ``name`` is ``None`` on
    a plain server. Used to trust the platform's proxy headers and to find the public URL for the keep-alive ping."""
    e = os.environ if environ is None else environ
    name, hosts = None, []
    if e.get("RENDER"):
        name = "render"
        hosts.append(e.get("RENDER_EXTERNAL_HOSTNAME"))
    if e.get("RAILWAY_PROJECT_ID") or e.get("RAILWAY_ENVIRONMENT"):
        name = "railway"
        hosts.append(e.get("RAILWAY_PUBLIC_DOMAIN"))
    if e.get("FLY_APP_NAME"):
        name = "fly"
        hosts.append(e["FLY_APP_NAME"] + ".fly.dev")
    if e.get("KOYEB_APP_NAME"):
        name = "koyeb"
        hosts.append(e.get("KOYEB_PUBLIC_DOMAIN"))
    if e.get("DYNO"):
        name = "heroku"
        hosts.append(e.get("HEROKU_APP_DEFAULT_DOMAIN_NAME"))
    if e.get("K_SERVICE"):
        name = "cloudrun"
    if e.get("WEBSITE_SITE_NAME") or e.get("CONTAINER_APP_NAME"):
        name = "azure"
    return name, tuple(h.lower() for h in hosts if h)


PLATFORM, PLATFORM_HOSTS = detect_platform()
TRUST_PROXY = env_bool("ARK_TRUST_PROXY", PLATFORM is not None)
COOKIE_SECURE = env_bool("ARK_COOKIE_SECURE", PLATFORM is not None)


def public_url():
    """The site's public URL (explicit ``ARK_PUBLIC_URL``, else what the platform reports), or ``""``."""
    url = env_str("ARK_PUBLIC_URL")
    if not url and PLATFORM_HOSTS:
        url = "https://" + PLATFORM_HOSTS[0]
    if not url and os.environ.get("RENDER_EXTERNAL_URL"):
        url = os.environ["RENDER_EXTERNAL_URL"]
    return url.rstrip("/")


KEEPALIVE = env_bool("ARK_KEEPALIVE", PLATFORM == "render")
KEEPALIVE_INTERVAL = env_int("ARK_KEEPALIVE_INTERVAL", 600, 60, 3600)


def ensure_private_dir(path):
    """Create ``path`` (and parents) readable only by this user."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def read_secret(name, nbytes=32):
    """A random secret persisted in the state dir (created on first use, mode 0600)."""
    ensure_private_dir(STATE_DIR)
    p = STATE_DIR / name
    try:
        val = p.read_text().strip()
        if val:
            return val
    except OSError:
        pass
    val = secrets.token_hex(nbytes)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(val)
    return val
