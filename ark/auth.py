"""One account, one password.

Where the password comes from, in this order:

1. ``ARK_PASSWORD`` in the environment (wins; change it by changing the variable).
2. ``<data>/state/auth.json`` (a salted PBKDF2 hash, written by ``ark passwd`` or the settings page).
3. Neither: a random password is generated on first start and printed once in the server log.

Login attempts are rate limited per client address. Everything here is stdlib only.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from . import config

_ITER = 200_000
_lock = threading.Lock()
_fails = {}            # ip -> {"n": int, "first": float, "until": float}
_MAX_TRACKED = 2000


def _file():
    return config.STATE_DIR / "auth.json"


def _hash(password, salt, iters=_ITER):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters).hex()


def source():
    """``"env"``, ``"file"`` or ``None`` (nothing configured yet)."""
    if os.environ.get("ARK_PASSWORD"):
        return "env"
    return "file" if _read_file() else None


def _read_file():
    try:
        d = json.loads(_file().read_text())
        if d.get("hash") and d.get("salt"):
            return d
    except (OSError, ValueError):
        pass
    return None


def set_password(password):
    """Store a new password (hashed). Raises ``ValueError`` if it is too short."""
    if not isinstance(password, str) or len(password) < config.MIN_PASSWORD:
        raise ValueError(f"the password must be at least {config.MIN_PASSWORD} characters")
    if len(password) > 256:
        raise ValueError("the password is too long (256 characters at most)")
    config.ensure_private_dir(config.STATE_DIR)
    salt = secrets.token_bytes(16)
    data = {"salt": salt.hex(), "iter": _ITER, "hash": _hash(password, salt), "changed": int(time.time())}
    tmp = _file().with_name("auth.json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, _file())


def bootstrap():
    """Make sure a password exists. Returns the generated one (to print once) or ``None``."""
    if source():
        return None
    pw = secrets.token_urlsafe(12)
    set_password(pw)
    return pw


def verify(password):
    if not isinstance(password, str) or not password or len(password) > 1024:
        return False
    env = os.environ.get("ARK_PASSWORD")
    if env:
        # compare digests so neither the length nor the content of the real password leaks through timing
        return hmac.compare_digest(hashlib.sha256(password.encode()).digest(), hashlib.sha256(env.encode()).digest())
    d = _read_file()
    if not d:
        return False
    try:
        want = d["hash"]
        got = _hash(password, bytes.fromhex(d["salt"]), int(d.get("iter") or _ITER))
    except (ValueError, KeyError, TypeError):
        return False
    return hmac.compare_digest(want, got)


# ------------------------------------------------------------------------------- brute-force guard
def locked(ip, now=None):
    """Seconds left of a lock-out for ``ip`` (0 when free to try)."""
    now = now or time.time()
    with _lock:
        rec = _fails.get(ip)
        if rec and rec["until"] > now:
            return int(rec["until"] - now) + 1
    return 0


def failed(ip, now=None):
    now = now or time.time()
    with _lock:
        if len(_fails) > _MAX_TRACKED:
            for k in [k for k, v in _fails.items() if v["until"] < now and now - v["first"] > config.LOGIN_LOCKOUT]:
                _fails.pop(k, None)
        rec = _fails.get(ip)
        if not rec or now - rec["first"] > config.LOGIN_LOCKOUT:
            rec = _fails[ip] = {"n": 0, "first": now, "until": 0}
        rec["n"] += 1
        if rec["n"] >= config.LOGIN_ATTEMPTS:
            rec["until"] = now + config.LOGIN_LOCKOUT
            rec["n"], rec["first"] = 0, now


def succeeded(ip):
    with _lock:
        _fails.pop(ip, None)


def reset_limits():
    with _lock:
        _fails.clear()
