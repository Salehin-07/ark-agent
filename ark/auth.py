"""One account, one password.

Which password is in force, strongest first:

1. a password saved by ``ark passwd`` or the settings page (a salted PBKDF2 hash in ``<data>/state/auth.json``);
2. ``ARK_PASSWORD`` in the environment;
3. nothing configured: the built-in default, ``ark``. It lets a fresh install be opened at once, and every page then
   warns until it is changed. **Change it before exposing the site** (``ark passwd`` or Settings > Account).

Sessions carry a fingerprint of the password in force, so changing the password signs every other browser out.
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


DEFAULT_PASSWORD = "ark"


def source():
    """Which password is in force: ``"file"``, ``"env"`` or ``"default"``."""
    if _read_file():
        return "file"
    return "env" if os.environ.get("ARK_PASSWORD") else "default"


def insecure():
    """True while the password is the well-known default (also when ``ARK_PASSWORD`` is set to it)."""
    src = source()
    return src == "default" or (src == "env" and os.environ.get("ARK_PASSWORD") == DEFAULT_PASSWORD)


def _read_file():
    try:
        d = json.loads(_file().read_text())
        if d.get("hash") and d.get("salt"):
            return d
    except (OSError, ValueError):
        pass
    return None


def set_password(password):
    """Save a new password (hashed). Raises ``ValueError`` if it is too short, too long or the default."""
    if not isinstance(password, str) or len(password) < config.MIN_PASSWORD:
        raise ValueError(f"the password must be at least {config.MIN_PASSWORD} characters")
    if len(password) > 256:
        raise ValueError("the password is too long (256 characters at most)")
    if password == DEFAULT_PASSWORD:
        raise ValueError("choose something other than the default password")
    config.ensure_private_dir(config.STATE_DIR)
    salt = secrets.token_bytes(16)
    data = {"salt": salt.hex(), "iter": _ITER, "hash": _hash(password, salt), "changed": int(time.time())}
    tmp = _file().with_name("auth.json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, _file())


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).digest()


def verify(password):
    if not isinstance(password, str) or not password or len(password) > 1024:
        return False
    d = _read_file()
    if d:
        try:
            want = d["hash"]
            got = _hash(password, bytes.fromhex(d["salt"]), int(d.get("iter") or _ITER))
        except (ValueError, KeyError, TypeError):
            return False
        return hmac.compare_digest(want, got)
    # compare digests so neither the length nor the content of the real password leaks through timing
    real = os.environ.get("ARK_PASSWORD") or DEFAULT_PASSWORD
    return hmac.compare_digest(_digest(password), _digest(real))


def fingerprint():
    """A short value that changes whenever the password in force changes (kept in the session cookie)."""
    d = _read_file()
    if d:
        return "f" + d["hash"][:16]
    env = os.environ.get("ARK_PASSWORD")
    if env:
        return "e" + hashlib.sha256(b"ark-fp:" + env.encode()).hexdigest()[:16]
    return "default"


def logged_in(session):
    """Is this session signed in with the password that is in force right now?"""
    return bool(session.get("ok")) and hmac.compare_digest(str(session.get("pv", "")), fingerprint())


def sign_in(session):
    session["ok"] = True
    session["pv"] = fingerprint()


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
