"""Where the agent lives: one Linux VM (proot, no privileges needed) or, as an escape hatch, the host itself.

Everything the agent does touches the world through this module:

* :func:`fs` is the **file namespace**: paths are resolved *inside the VM's root filesystem* (symlinks included),
  so a file tool can never leave the VM, whatever path or link it is handed.
* :func:`spec` builds the **argv for a command** (``proot -0 -r <rootfs> ...``).
* :func:`install`, :func:`provision`, :func:`upgrade`, :func:`reset` manage the one VM. :func:`autostart` sets it up in
  the background on the first start, so a fresh deploy needs no manual step.

The functions keep a ``sid`` argument (always :data:`config.OWNER`) because the agent code was written for a
multi-user server; with one account it is simply ignored.

proot is a *path translation layer*, not a security boundary: the VM runs as the server's own user. Treat the whole
container as the sandbox (see ``docs/security.md``).
"""
import functools
import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import tarfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import config, distros, guestshims, procview, setup, shims, vmenv

HOST = "host"
VM = "vm"

ROOTFS_DIRNAME = "rootfs"
READY_MARKER = ".ready"
PROVISIONED_MARKER = ".provisioned"
DISTRO_FILE = "distro.json"
VM_HOME = "/root"                      # the agent's $HOME inside the VM (bound to <data>/home)
VM_START = "/root/work"                # where commands start when no directory is given
CACHE_KEEP = 2                         # downloaded rootfs tarballs kept for reuse
MAX_DOWNLOAD = 400 * 1024 * 1024

# Static proot build published by the proot project (x86-64 only). Preferred over a distro package: older distro
# proots lack flags and handle new glibc poorly. Other CPUs use the system's proot (apt/apk install proot).
PROOT_URL = "https://github.com/proot-me/proot/releases/download/v5.5.0/proot"
PROOT_SHA256 = "db185300a9daabbce86aca7632d8c7fdc4249f6f153171954013b70c5f491ec0"

# Where `curl ... | sh` installers put things (uv, pipx, rustup, bun, go, npm -g, deno): always on PATH, because
# non-interactive commands never read shell start-up files.
USER_BIN_DIRS = ("/root/.local/bin", "/root/.cargo/bin", "/root/.bun/bin", "/root/go/bin", "/root/.npm-global/bin",
                 "/root/.deno/bin")
SYSTEM_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/games:/usr/local/games"
ENV_FILE = shims.ENV_FILE
PROMPT_FILE = ".ark_prompt"
PROMPT_SOURCE = f'[ -r "$HOME/{PROMPT_FILE}" ] && . "$HOME/{PROMPT_FILE}"   # ark prompt'
PROMPT_FILE_TEXT = "# Managed by Ark-Agent: the prompt says which system you are in.\n" + shims.GAMES_PATH_SNIPPET + r"""case $- in
  *i*)
    if [ -n "$BASH_VERSION" ]; then
      PS1='\[\e[1;32m\]${ARK_VM:-vm}@ark\[\e[0m\]:\[\e[1;34m\]\w\[\e[0m\]\$ '
    else
      PS1='${ARK_VM:-vm}@ark:\w\$ '
    fi
    ;;
esac
"""


class SandboxError(Exception):
    """The agent cannot do that here (VM missing, path escapes, proot cannot run, ...). Text is shown to the user."""


class NotReady(SandboxError):
    """The VM is not usable (yet): still installing, failed, or never set up."""


@dataclass
class Spec:
    """How to launch a process: argv + working directory + environment."""
    argv: list
    cwd: str
    env: dict
    mode: str = HOST
    vm: str = ""
    note: str = field(default="", repr=False)


# ================================================================================ state
_lock = threading.RLock()
_state = {"state": "absent", "message": "", "since": 0.0}
_proot_lock = threading.Lock()
_no_seccomp = False
_BUSY = ("installing", "provisioning", "updating")


def _set(state, message=""):
    with _lock:
        _state.update(state=state, message=message, since=time.time())


def rootfs_path(sid=None, vm=None):
    return config.VM_DIR / ROOTFS_DIRNAME


def home_path(sid=None, vm=None):
    return config.HOME_DIR


def supported():
    return os.name == "posix" and os.uname().sysname == "Linux"


def mode():
    return config.SANDBOX


def is_installed():
    return (config.VM_DIR / READY_MARKER).exists() and (rootfs_path() / "etc").is_dir()


def distro_info(sid=None, vm=None):
    """What was installed: ``{"id", "release", "family", "label", "installed_at"}`` (``{}`` when nothing is)."""
    try:
        return json.loads((config.VM_DIR / DISTRO_FILE).read_text())
    except (OSError, ValueError):
        return {}


def family(sid=None, vm=None):
    return distro_info().get("family") or ""


def vm_name():
    return distro_info().get("id") or "vm"


def state():
    """``absent`` | ``installing`` | ``provisioning`` | ``updating`` | ``failed`` | ``ready``."""
    with _lock:
        st = _state["state"]
    if st in _BUSY or st == "failed":
        return st
    if mode() == HOST:
        return "ready"
    return "ready" if is_installed() else "absent"


def status():
    with _lock:
        st, msg, since = _state["state"], _state["message"], _state["since"]
    info = distro_info()
    proot = find_proot()
    return {"mode": mode(), "state": state(), "message": msg if st in _BUSY or st == "failed" else "", "since": since,
            "distro": info.get("id", ""), "release": info.get("release", ""), "label": info.get("label", ""),
            "family": info.get("family", ""), "installed_at": info.get("installed_at", 0),
            "provisioned": (config.VM_DIR / PROVISIONED_MARKER).exists(),
            "proot": proot or "", "proot_version": proot_version(proot) if proot else "",
            "seccomp": not _seccomp_off(), "arch": distros.machine()}


def busy():
    with _lock:
        return _state["state"] in _BUSY


def not_ready_message():
    st = state()
    with _lock:
        msg = _state["message"]
    if st in ("installing", "provisioning"):
        return f"the agent's Linux system is still being set up ({msg or st}); try again in a minute"
    if st == "updating":
        return "the agent's Linux system is being upgraded; try again when it is done"
    if st == "failed":
        return f"the agent's Linux system could not be set up: {msg}. Fix the cause, then run `ark vm install`"
    return "the agent's Linux system is not installed yet: run `ark vm install` (or restart the server to set it up)"


def _require_ready():
    if mode() == HOST:
        return
    if not supported():
        raise SandboxError("the VM needs Linux (set ARK_SANDBOX=host to run commands on this machine directly)")
    if state() != "ready":
        raise NotReady(not_ready_message())


# ===================================================================== current target
def current_target(sid=None):
    return HOST if mode() == HOST else f"vm:{vm_name()}"


def target_label(sid=None):
    if mode() == HOST:
        return "this machine (host mode)"
    info = distro_info()
    return (info.get("label") or info.get("id") or "VM") + " VM"


def targets(sid=None):
    return {"label": target_label(), "current": current_target(), "state": state()}


def home(sid=None):
    """The agent's home directory as the agent sees it (``~``)."""
    return str(config.HOME_DIR) if mode() == HOST else VM_HOME


def start_dir(sid=None):
    """Where a new chat starts."""
    if mode() == HOST:
        try:
            config.HOST_WORKDIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return str(config.HOST_WORKDIR)
    return VM_START


# =================================================================== proot
def _seccomp_marker():
    return config.VM_DIR / ".no-seccomp"


def _seccomp_off():
    return _no_seccomp or bool(os.environ.get("PROOT_NO_SECCOMP")) or _seccomp_marker().exists()


def _pinned_proot():
    return config.VM_DIR / "bin" / "proot"


def find_proot():
    """The proot to run: explicit override, then our pinned build, then the system's."""
    for cand in (os.environ.get("ARK_VM_PROOT"), str(_pinned_proot()), shutil.which("proot")):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


@functools.lru_cache(maxsize=4)
def proot_version(proot):
    """Best-effort version string of a proot binary (for `vm doctor`)."""
    import subprocess
    try:
        p = subprocess.run([proot, "--version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    text = (p.stdout or "") + (p.stderr or "")
    m = re.search(r"\bv?(\d+\.\d+(?:\.\d+)?)", text)
    return m.group(1) if m else "unknown"

@functools.lru_cache(maxsize=8)
def proot_supports(proot, flag):
    """Does this proot build know ``flag``? (Distro packages can be old: Ubuntu
    24.04 ships 5.1.0, which lacks ``--kill-on-exit``.)"""
    import subprocess
    try:
        p = subprocess.run([proot, "--help"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return flag in (p.stdout or "") + (p.stderr or "")

def _download(url, dest, sha256=None, progress=None):
    """Stream ``url`` to ``dest`` (atomically), verifying ``sha256`` if given."""
    import requests                       # imported here: the web server never needs it for a plain start
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + f".part{os.getpid()}")
    h = hashlib.sha256()
    try:
        with requests.get(url, stream=True, timeout=(10, 60)) as r:
            r.raise_for_status()
            total = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    total += len(chunk)
                    if total > MAX_DOWNLOAD:
                        raise SandboxError("download too large; aborting")
                    h.update(chunk)
                    f.write(chunk)
                    if progress:
                        progress(total)
        if sha256 and h.hexdigest() != sha256.lower():
            raise SandboxError(
                f"checksum mismatch for {url} (expected {sha256[:12]}…, "
                f"got {h.hexdigest()[:12]}…)")
        os.replace(tmp, dest)
    except requests.RequestException as e:
        raise SandboxError(f"download failed: {e}") from e
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return dest

def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()



def ensure_proot():
    """Return a usable proot path, downloading the pinned static build on x86-64 when there is none."""
    with _proot_lock:
        found = find_proot()
        if found and (found != shutil.which("proot") or distros.machine() not in ("x86_64", "amd64")):
            return found
        if distros.machine() not in ("x86_64", "amd64"):
            if found:
                return found
            raise SandboxError(f"no prebuilt proot for {os.uname().machine}: install it with your package manager "
                               "(apt/apk install proot) or set ARK_VM_PROOT")
        dest = _pinned_proot()
        try:
            _download(PROOT_URL, dest, PROOT_SHA256)
            os.chmod(dest, 0o755)
            return str(dest)
        except SandboxError:
            if found:
                return found                       # a distro proot is better than nothing
            raise


# ============================================================ root filesystem download
def _prune_cache(cache, keep):
    files = sorted((p for p in cache.glob("*") if p.is_file() and ".part" not in p.name),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[CACHE_KEEP:]:
        if p != keep:
            p.unlink(missing_ok=True)


def _fetch_rootfs(distro, release, progress=None):
    """``(tarball_path, label)`` for a verified root filesystem (cached).

    ``ARK_VM_ROOTFS_URL`` (+ optional ``ARK_VM_ROOTFS_SHA256``) overrides the catalog: air-gapped mirrors and tests."""
    cache = config.VM_DIR / "cache"
    override = os.environ.get("ARK_VM_ROOTFS_URL")
    if override:
        name = re.sub(r"[^A-Za-z0-9._-]", "_", override.rsplit("/", 1)[-1]) or "rootfs.tar.gz"
        dest = cache / name
        want = os.environ.get("ARK_VM_ROOTFS_SHA256")
        if dest.exists() and (not want or _sha256_file(dest) == want.lower()):
            return dest, distro.name
        return _download(override, dest, want, progress), distro.name
    try:
        src = distros.resolve(distro, release)
    except distros.DistroError as e:
        raise SandboxError(str(e)) from e
    dest = cache / src.filename
    if not (dest.exists() and _sha256_file(dest) == src.sha256):
        _download(src.url, dest, src.sha256, progress)
    _prune_cache(cache, keep=dest)
    return dest, src.label


def _extract_filter(member, dest):
    """tarfile filter: safe paths, no device nodes, always owner-writable."""
    member = tarfile.tar_filter(member, dest)
    if member is None or member.isdev():
        return None
    if member.isdir():
        return member.replace(mode=member.mode | 0o700)
    if member.isfile():
        return member.replace(mode=member.mode | 0o600)
    return member

def _flatten_single_dir(target):
    """Some tarballs (Kali NetHunter) wrap the system in one top-level folder."""
    kids = list(Path(target).iterdir())
    if len(kids) == 1 and kids[0].is_dir() and not (Path(target) / "etc").exists():
        inner = kids[0]
        for item in list(inner.iterdir()):
            os.replace(item, Path(target) / item.name)
        inner.rmdir()

def _extract(tarball, target):
    target = Path(target)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with tarfile.open(tarball) as tf:
        tf.extractall(target, filter=_extract_filter)
    _flatten_single_dir(target)

def _fix_resolv_conf(rootfs):
    """Make ``etc/resolv.conf`` a plain file.

    Debian-family images ship it as a symlink into /run/systemd (dangling in a
    VM); a regular file keeps the host-DNS bind mount and any tool that rewrites
    the file working.
    """
    conf = Path(rootfs) / "etc" / "resolv.conf"
    try:
        if conf.is_symlink() or not conf.exists():
            conf.parent.mkdir(parents=True, exist_ok=True)
            conf.unlink(missing_ok=True)
            host = ""
            try:
                host = Path("/etc/resolv.conf").read_text()
            except OSError:
                pass
            conf.write_text(host if "nameserver" in host else "nameserver 1.1.1.1\nnameserver 8.8.8.8\n")
    except OSError:
        pass

def _post_setup(rootfs, distro):
    """Small per-family tweaks so the system behaves under proot."""
    rootfs = Path(rootfs)
    for d in ("dev", "proc", "tmp", "root", "home", "etc", "usr/local/bin"):
        (rootfs / d).mkdir(parents=True, exist_ok=True)
    try:
        (rootfs / "tmp").chmod(0o1777)
    except OSError:
        pass
    _fix_resolv_conf(rootfs)
    if distro.family == "debian":
        # Pre-answer tzdata's "which time zone?" question.
        tz = rootfs / "etc/timezone"
        if not tz.exists():
            tz.write_text("Etc/UTC\n")
        lt = rootfs / "etc/localtime"
        if not lt.exists() and not lt.is_symlink():
            try:
                lt.symlink_to("/usr/share/zoneinfo/Etc/UTC")
            except OSError:
                pass
        # apt normally drops to an unprivileged `_apt` user, which fake-root
        # proot cannot do; services must not try to start during installs; and
        # `apt` (as opposed to apt-get) nags "does not have a stable CLI
        # interface" whenever its output is not a terminal (e.g. `vm run`).
        conf = rootfs / "etc/apt/apt.conf.d"
        conf.mkdir(parents=True, exist_ok=True)
        (conf / "99ark").write_text(
            'APT::Sandbox::User "root";\n'
            'APT::Cmd::Disable-Script-Warning "true";\n'
            'Acquire::Retries "3";\n'
            'Dpkg::Options { "--force-unsafe-io"; };\n')
        policy = rootfs / "usr/sbin/policy-rc.d"
        policy.parent.mkdir(parents=True, exist_ok=True)
        policy.write_text("#!/bin/sh\nexit 101\n")
        policy.chmod(0o755)



# ================================================================== home folder
def _seed_home(rootfs, home_dir):
    """Give a fresh ``/root`` the distro's dotfiles (the bind hides ``rootfs/root``), a prompt and a work folder."""
    home_dir = Path(home_dir)
    home_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home_dir, 0o700)
    except OSError:
        pass
    skel = Path(rootfs) / "root"
    try:
        if skel.is_dir() and not any(home_dir.iterdir()):
            for item in skel.iterdir():
                if item.is_file() and not item.is_symlink():
                    shutil.copy2(item, home_dir / item.name)
    except OSError:
        pass
    (home_dir / "work").mkdir(exist_ok=True)
    (home_dir / ".ark").mkdir(exist_ok=True)
    try:
        (home_dir / ".hushlogin").touch(exist_ok=True)
    except OSError:
        pass
    _write_text(home_dir / ENV_FILE, shims.ENV_FILE_TEXT)
    _write_text(home_dir / PROMPT_FILE, PROMPT_FILE_TEXT)
    for name in (".bashrc", ".profile"):
        rc = home_dir / name
        try:
            text = rc.read_text() if rc.exists() else ""
            if PROMPT_FILE not in text:
                rc.write_text(text.rstrip("\n") + "\n\n" + PROMPT_SOURCE + "\n")
        except OSError:
            pass
    try:
        prof = home_dir / ".profile"
        if ".bashrc" not in prof.read_text():
            with open(prof, "a") as f:
                f.write('\n[ -n "$BASH_VERSION" ] && [ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"\n')
    except OSError:
        pass


def _write_text(path, text):
    try:
        if not path.exists() or path.read_text() != text:
            path.write_text(text)
    except OSError:
        pass


def sync_guest_tools():
    """Install the small shims into the VM's ``/usr/local/bin`` (idempotent, cheap, never fatal)."""
    try:
        dest_dir = rootfs_path() / "usr/local/bin"
        dest_dir.mkdir(parents=True, exist_ok=True)
        table = {"ln": shims.LN_SHIM_TEXT, "ps": shims.PS_SHIM_TEXT, "top": shims.TOP_SHIM_TEXT, **guestshims.all_shims()}
        if (rootfs_path() / "etc/debian_version").exists():
            table.update(journalctl=shims.JOURNALCTL_SHIM_TEXT, **{"systemd-hwdb": shims.HWDB_SHIM_TEXT,
                                                                   "udevadm": shims.UDEVADM_SHIM_TEXT})
        for name, text in table.items():
            shim = dest_dir / name
            if not shim.exists() or shim.read_text() != text:
                shim.write_text(text)
                shim.chmod(0o755)
        _seed_home(rootfs_path(), config.HOME_DIR)
    except OSError:
        pass


# ================================================================ launching things
def _guest_shell():
    root = rootfs_path()
    for cand in ("/bin/bash", "/usr/bin/bash", "/bin/sh"):
        p = root / cand.lstrip("/")
        if p.exists() or p.is_symlink():
            return cand
    return "/bin/sh"


def _vm_env(probe=False):
    sh = _guest_shell()
    env = {
        "HOME": VM_HOME, "USER": "root", "LOGNAME": "root",
        "PATH": ":".join(USER_BIN_DIRS) + ":" + SYSTEM_PATH,
        "TERM": os.environ.get("TERM") or "xterm-256color", "LANG": "C.UTF-8", "HOSTNAME": vm_name(),
        "SHELL": sh, "ARK_VM": vm_name(), "PROOT_TMP_DIR": str(config.VM_DIR / "tmp"),
        # never ask questions: tzdata, keyboard and needrestart dialogs hang a non-interactive agent
        "DEBIAN_FRONTEND": "noninteractive", "NEEDRESTART_MODE": "a", "APT_LISTCHANGES_FRONTEND": "none",
        # inside a throwaway VM "externally managed" Python is only an obstacle
        "PIP_BREAK_SYSTEM_PACKAGES": "1", "PIP_ROOT_USER_ACTION": "ignore", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        # uv: use the VM's own Python (no multi-hundred-MB downloads), copy instead of hard-link (proot and overlay
        # filesystems dislike links), and allow `uv pip install --system` in a throwaway VM
        "UV_PYTHON_PREFERENCE": "system", "UV_LINK_MODE": "copy", "UV_BREAK_SYSTEM_PACKAGES": "1",
        "UV_NO_PROGRESS": "1", "UV_CACHE_DIR": f"{VM_HOME}/.cache/uv",
    }
    if _seccomp_off():
        env["PROOT_NO_SECCOMP"] = "1"
    if sh.endswith("bash"):
        env["BASH_ENV"] = f"{VM_HOME}/{ENV_FILE}"
    if not probe:
        for k, v in vmenv.load().items():
            if not k.startswith("PROOT_"):
                env[k] = v
    return env


def _proot_prefix(cwd):
    proot = find_proot()
    if not proot:
        raise SandboxError("proot is not installed: run `ark vm install` (it downloads one) or set ARK_VM_PROOT")
    argv = [proot, "-0", "-r", str(rootfs_path()), "-b", "/dev", "-b", f"{home_path()}:{VM_HOME}"]
    if config.env_bool("ARK_VM_REAL_PROC", False):
        argv += ["-b", "/proc"]       # opt-in: the real /proc also exposes the server's own processes and secrets
    else:
        # A safe /proc: harmless system files plus a copy-only view of the VM's own processes (see procview.py).
        for host, guest in procview.binds(config.VM_DIR, rootfs_path()):
            argv += ["-b", f"{host}:{guest}"]
    if os.path.exists("/etc/resolv.conf"):
        argv += ["-b", "/etc/resolv.conf:/etc/resolv.conf"]
    devnet = config.VM_DIR / "dev-net"      # some install scripts want to create /dev/net/tun; /dev is read-only for us
    try:
        devnet.mkdir(exist_ok=True)
        argv += ["-b", f"{devnet}:/dev/net"]
    except OSError:
        pass
    argv += ["-w", cwd or VM_START]
    if proot_supports(proot, "--kill-on-exit"):
        argv.append("--kill-on-exit")          # reap the VM's daemons when the shell exits
    return argv


def _vm_cwd(cwd):
    """Validate a guest cwd; fall back to the start folder."""
    if not cwd or not cwd.startswith("/"):
        return VM_START
    try:
        host, _ = resolve_in_root(rootfs_path(), cwd, binds=_binds())
        return cwd if host.is_dir() or cwd in (VM_HOME, VM_START) else VM_START
    except (OSError, SandboxError):
        return VM_START


def _host_env():
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TERM", "TZ", "TMPDIR") if k in os.environ}
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env.update(HOME=str(config.HOME_DIR), USER=os.environ.get("USER", "ark"))
    env.update({k: v for k, v in vmenv.load().items()})
    return env


def spec(sid, cmd, cwd, forced=None, tty=False):
    """The launch :class:`Spec` for a shell command (an empty ``cmd`` means a login shell)."""
    _require_ready()
    if mode() == HOST:
        exe = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
        argv = [exe, "-c", cmd] if cmd else [exe]
        wd = cwd if cwd and os.path.isdir(cwd) else start_dir()
        return Spec(argv, wd, _host_env(), HOST)
    config.ensure_private_dir(config.VM_DIR)
    guest_cwd = _vm_cwd(cwd)
    sh = _guest_shell()
    inner = [sh, "-c", cmd] if cmd else [sh, "-l"]
    return Spec(_proot_prefix(guest_cwd) + inner, str(config.VM_DIR), _vm_env(), VM, vm_name(), note=guest_cwd)


def run(cmd, cwd=None, timeout=600, env_extra=None):
    """Run a command in the sandbox and wait: ``(exit_code, combined_output)``. Used by setup tasks and the CLI."""
    sp = spec(config.OWNER, cmd, cwd or start_dir())
    env = dict(sp.env, **(env_extra or {}))
    try:
        p = subprocess.run(sp.argv, cwd=sp.cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return 124, ((e.stdout or b"").decode("utf-8", "replace") + f"\n[timed out after {timeout}s]")
    except OSError as e:
        raise SandboxError(f"could not start the command: {e}") from e
    return p.returncode, p.stdout.decode("utf-8", "replace")


# ------------------------------------------------------------------ path confinement
def _split(path):
    return [p for p in path.split("/") if p not in ("", ".")]

def _to_host(root, binds, parts):
    """Map guest path components to a host path, honouring bind mounts."""
    for vprefix, hdir in (binds or {}).items():
        pre = _split(vprefix)
        if parts[:len(pre)] == pre:
            return Path(hdir).joinpath(*parts[len(pre):])
    return root.joinpath(*parts)

def resolve_in_root(root, vpath, follow_last=True, max_links=40, binds=None):
    """Resolve ``vpath`` inside ``root`` as if ``root`` were ``/``.

    Symlinks (including absolute ones) are interpreted relative to ``root`` and
    ``..`` can never climb above it, so the result is always inside ``root`` (or
    inside one of the ``binds``, host directories mounted at a guest path — the
    VM's ``/root`` home). Returns ``(host_path, virtual_path)``.
    """
    root = Path(os.path.realpath(root))
    pending = list(reversed(_split(vpath)))
    resolved = []
    links = 0
    while pending:
        comp = pending.pop()
        if comp == "..":
            if resolved:
                resolved.pop()
            continue
        host = _to_host(root, binds, [*resolved, comp])
        if (follow_last or pending) and host.is_symlink():
            links += 1
            if links > max_links:
                raise OSError("too many levels of symbolic links")
            target = os.readlink(host)
            if target.startswith("/"):
                resolved = []
            pending.extend(reversed(_split(target)))
            continue
        resolved.append(comp)
    return _to_host(root, binds, resolved), "/" + "/".join(resolved)



class FsView:
    """A path namespace: the whole host (host mode) or the VM's root filesystem."""

    def __init__(self, root=None, binds=None):
        self.root = Path(root) if root else None
        self.binds = dict(binds or {})

    @property
    def unrestricted(self):
        return self.root is None

    def host(self, path, cwd=None, follow_last=True):
        """Map a (possibly relative) view path to a real host ``Path``."""
        path = (path or "").strip()
        if self.root is None:
            p = path if os.path.isabs(path) else os.path.join(cwd or start_dir(), path)
            return Path(os.path.abspath(p))
        if not path.startswith("/"):
            path = posixpath.join(cwd or VM_START, path)
        return resolve_in_root(self.root, path, follow_last, binds=self.binds)[0]

    def virt(self, host_path):
        """Map a real host path back to the view's path."""
        if self.root is None:
            return str(host_path)
        real = os.path.realpath(host_path)
        for vprefix, hdir in self.binds.items():
            h = os.path.realpath(hdir)
            if real == h or real.startswith(h + os.sep):
                rel = os.path.relpath(real, h)
                return vprefix if rel == "." else vprefix + "/" + rel.replace(os.sep, "/")
        rel = os.path.relpath(real, os.path.realpath(self.root))
        if rel == ".." or rel.startswith(".." + os.sep):
            raise SandboxError("path escapes the VM")
        return "/" if rel == "." else "/" + rel.replace(os.sep, "/")

    def default_cwd(self):
        return start_dir() if self.root is None else VM_START

    def child_virt(self, parent_virt, name):
        return os.path.join(parent_virt, name) if self.root is None else posixpath.join(parent_virt, name)


def _binds():
    return {VM_HOME: home_path()}


def fs(sid=None, forced=None):
    """The file namespace (raises :class:`NotReady` while the VM is not usable)."""
    _require_ready()
    if mode() == HOST:
        return FsView(None)
    return FsView(rootfs_path(), _binds())


# ====================================================================== installing
def _probe():
    """Run ``echo ok`` inside the VM. Returns an error string, or ``None``."""
    # `ls` is a real external program on every system (on Ubuntu 26.04 it is the Rust coreutils multi-call binary,
    # which old proots cannot run), so it catches a too-old proot.
    argv = _proot_prefix(VM_HOME) + ["/bin/sh", "-c", "echo ok; ls / >/dev/null || exit 3"]
    try:
        p = subprocess.run(argv, env=_vm_env(probe=True), capture_output=True, text=True, timeout=60,
                           cwd=str(config.VM_DIR))
    except Exception as e:                                                              # noqa: BLE001
        return str(e)
    if p.returncode != 0 or "ok" not in p.stdout:
        msg = (p.stderr or p.stdout or f"exit {p.returncode}").strip()[:300]
        if "unknown program" in msg or "prooted" in msg:
            msg += (f" - this proot ({proot_version(find_proot())}) is too old for this system; Ark-Agent needs "
                    "proot 5.5.0+ (it downloads one on x86-64) or an older release such as `ubuntu:24.04`")
        return msg
    return None


def _install_one(distro, release):
    global _no_seccomp
    base = config.VM_DIR
    try:
        config.ensure_private_dir(config.VM_DIR)
        config.ensure_private_dir(config.HOME_DIR)
        _set("installing", "fetching proot")
        ensure_proot()
        _set("installing", f"downloading {distro.name}")
        tarball, label = _fetch_rootfs(distro, release)
        _set("installing", "extracting")
        tmp_root = base / (ROOTFS_DIRNAME + ".new")
        _extract(tarball, tmp_root)
        final = rootfs_path()
        if final.exists():
            shutil.rmtree(final, ignore_errors=True)
        os.replace(tmp_root, final)
        (base / "tmp").mkdir(parents=True, exist_ok=True)
        _post_setup(final, distro)
        _seed_home(final, config.HOME_DIR)
        sync_guest_tools()
        _set("installing", "testing proot")
        (base / DISTRO_FILE).write_text(json.dumps({"id": distro.id, "release": release, "family": distro.family,
                                                    "label": label, "installed_at": int(time.time())}))
        err = _probe()
        if err:
            _no_seccomp = True                                  # retry without seccomp acceleration
            err = _probe()
            if not err:
                _seccomp_marker().write_text("1")
        if err:
            shutil.rmtree(final, ignore_errors=True)
            (base / DISTRO_FILE).unlink(missing_ok=True)
            raise SandboxError("proot cannot run on this host (ptrace may be blocked): " + err)
        (base / READY_MARKER).write_text(str(int(time.time())))
        return True
    except Exception as e:                                                              # noqa: BLE001
        shutil.rmtree(base / (ROOTFS_DIRNAME + ".new"), ignore_errors=True)
        _set("failed", str(e))
        return False


def provision(profiles=None, log=None):
    """Install package profiles (``base`` by default) inside the VM. Returns ``(ok, output)``."""
    names = setup.parse_profiles(config.env_str("ARK_VM_PROFILES", "")) if profiles is None else list(profiles)
    fam = family()
    if not fam:
        return False, "no VM is installed"
    try:
        cmd = setup.install_command(fam, names) if names else ""
    except ValueError as e:
        return False, str(e)
    with _lock:
        prev = _state["state"]
        if prev in _BUSY:
            return False, "the VM is busy"
        _set("provisioning", "installing " + (", ".join(names) or "your setup script"))
    try:
        code, out = _run_unlocked(cmd, timeout=3600) if cmd else (0, "")
        ok = code == 0
        script = config.HOME_DIR / setup.USER_SCRIPT
        if ok and "base" in names:
            c_uv, o_uv = _run_unlocked(setup.UV_SCRIPT, timeout=600)
            out += "\n--- uv ---\n" + o_uv
            if c_uv != 0:
                _log("uv could not be installed (the agent can still use pip or install it later): " + o_uv.strip()[-200:])
        if ok and script.is_file():
            code2, out2 = _run_unlocked(f"sh {VM_HOME}/{setup.USER_SCRIPT}", timeout=3600)
            out += "\n--- ~/.ark/setup.sh ---\n" + out2
            ok = code2 == 0
        if ok and set(names) >= {"base"}:
            (config.VM_DIR / PROVISIONED_MARKER).write_text(str(int(time.time())))
        return ok, out
    finally:
        if is_installed():
            _set("ready", "")
        else:
            _set("failed", "the VM disappeared while packages were being installed")


def _run_unlocked(cmd, timeout):
    """Like :func:`run` but allowed while the state says ``provisioning``/``updating`` (setup tasks)."""
    sp = _setup_spec(cmd)
    try:
        p = subprocess.run(sp.argv, cwd=sp.cwd, env=sp.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or b"").decode("utf-8", "replace") + f"\n[timed out after {timeout}s]"
    except OSError as e:
        return 127, str(e)


def _setup_spec(cmd):
    sh = _guest_shell()
    if mode() == HOST:
        return Spec(["/bin/sh", "-c", cmd], start_dir(), _host_env(), HOST)
    return Spec(_proot_prefix(VM_HOME) + [sh, "-c", cmd], str(config.VM_DIR), _vm_env(), VM, vm_name())


def _worker(distro, release, with_provision):
    ok = _install_one(distro, release)
    if ok:
        _set("ready", "")
        if with_provision and config.env_bool("ARK_VM_PROVISION", True):
            pok, out = provision()
            if not pok:
                _set("ready", "")
                _log("the base packages could not be installed (the VM works; the agent can install them): "
                     + out.strip()[-400:])


def _log(msg):
    try:
        print("[ark] " + msg, flush=True)
    except OSError:
        pass


def install(choice=None, wait=False, provision_after=True, force=False):
    """Set the VM up (downloads the root filesystem). Runs in the background unless ``wait``."""
    if mode() == HOST:
        raise SandboxError("ARK_SANDBOX=host: there is no VM to install")
    if not supported():
        raise SandboxError("the VM needs Linux")
    try:
        distro, release = distros.parse_choice(choice or distros.DEFAULT_DISTRO)
    except distros.DistroError as e:
        raise SandboxError(str(e)) from e
    with _lock:
        if _state["state"] in _BUSY:
            raise SandboxError("the VM is already being set up or upgraded")
        if is_installed() and not force:
            raise SandboxError("a VM is already installed (use `ark vm reset` first to replace it)")
        _set("installing", "starting")
    t = threading.Thread(target=_worker, args=(distro, release, provision_after), daemon=True, name="ark-vm-install")
    t.start()
    if wait:
        t.join()
    return status()


def autostart():
    """Called when the server starts: set the VM up in the background if it is missing or half provisioned."""
    if mode() == HOST or not supported() or not config.env_bool("ARK_VM_AUTOINSTALL", True):
        return
    with _lock:
        if _state["state"] in _BUSY:
            return
    if not is_installed():
        try:
            install()
        except SandboxError as e:
            _set("failed", str(e))
        return
    sync_guest_tools()
    if config.env_bool("ARK_VM_PROVISION", True) and not (config.VM_DIR / PROVISIONED_MARKER).exists():
        threading.Thread(target=lambda: provision(), daemon=True, name="ark-vm-provision").start()


def upgrade(wait=True):
    """Upgrade the VM's system packages in place (no new Linux release; see ``docs/vm.md``)."""
    _require_ready()
    if mode() == HOST:
        raise SandboxError("ARK_SANDBOX=host: there is no VM to upgrade")
    cmd = setup.UPGRADE[setup.family_key(family())]
    with _lock:
        if _state["state"] in _BUSY:
            raise SandboxError("the VM is busy")
        _set("updating", "upgrading packages")
    result = {}

    def work():
        try:
            result["code"], result["out"] = _run_unlocked(cmd, timeout=3600)
        finally:
            _set("ready" if is_installed() else "failed", "")
    t = threading.Thread(target=work, daemon=True, name="ark-vm-upgrade")
    t.start()
    if wait:
        t.join()
    return result


def reset(keep_home=True):
    """Delete the VM's root filesystem (and the agent's home too unless ``keep_home``)."""
    with _lock:
        if _state["state"] in _BUSY:
            raise SandboxError("the VM is busy")
    for name in (ROOTFS_DIRNAME, ROOTFS_DIRNAME + ".new", "procview", "dev-net"):
        shutil.rmtree(config.VM_DIR / name, ignore_errors=True)
    for name in (READY_MARKER, PROVISIONED_MARKER, DISTRO_FILE):
        (config.VM_DIR / name).unlink(missing_ok=True)
    if not keep_home:
        shutil.rmtree(config.HOME_DIR, ignore_errors=True)
    _set("absent", "")


def disk_usage():
    """Bytes used by the root filesystem and by the home folder (walks both: not for polling)."""
    def size(p):
        total = 0
        for root, _dirs, files in os.walk(p):
            for f in files:
                try:
                    total += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
        return total
    return {"rootfs": size(rootfs_path()) if rootfs_path().exists() else 0,
            "home": size(config.HOME_DIR) if config.HOME_DIR.exists() else 0}


def doctor():
    """Checks for ``ark doctor``: a list of ``(name, ok, detail)``."""
    out = [("platform", supported(), f"{os.uname().sysname} {distros.machine()}")]
    out.append(("data dir writable", os.access(config.DATA_DIR if config.DATA_DIR.exists() else config.DATA_DIR.parent,
                                               os.W_OK), str(config.DATA_DIR)))
    if mode() == HOST:
        out.append(("sandbox", True, "host mode (this machine is the sandbox)"))
        return out
    proot = find_proot()
    out.append(("proot", bool(proot), f"{proot} ({proot_version(proot)})" if proot else "not found (`ark vm install` downloads it)"))
    out.append(("VM installed", is_installed(), (distro_info().get("label") or "no") if is_installed() else "no"))
    if is_installed() and proot:
        err = _probe()
        out.append(("proot can run the VM", err is None, err or "ok"))
    out.append(("state", state() in ("ready", "absent"), state() + (": " + _state["message"] if _state["message"] else "")))
    return out
