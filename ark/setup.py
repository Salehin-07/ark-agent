"""Package profiles for the VM: what ``ark vm setup <profile>`` installs, per system family.

``base`` is installed automatically (at image build time when possible, otherwise on first start). The others are
opt-in: ``ARK_VM_PROFILES=base,node`` installs more automatically, ``ark vm setup node`` does it on demand, and the
agent can always run the package manager itself.
"""
PROFILES = {
    "base": {
        "alpine": "bash git curl ca-certificates openssh-client ripgrep jq less procps python3 py3-pip",
        "debian": "git curl ca-certificates openssh-client ripgrep jq less procps python3 python3-pip python3-venv",
    },
    "node": {"alpine": "nodejs npm", "debian": "nodejs npm"},
    "build": {"alpine": "build-base python3-dev", "debian": "build-essential python3-dev"},
    "db": {"alpine": "sqlite", "debian": "sqlite3"},
    "extra": {"alpine": "nano vim tmux htop zip unzip tree", "debian": "nano vim-tiny tmux htop zip unzip tree"},
}
DESCRIPTIONS = {
    "base": "git, curl, ripgrep, jq, Python 3 with pip and venv (installed automatically)",
    "node": "Node.js and npm",
    "build": "a C/C++ toolchain and Python headers (for packages that compile)",
    "db": "the sqlite3 command line",
    "extra": "nano, vim, tmux, htop, zip/unzip, tree",
}
INSTALL = {
    "debian": "apt-get update -qq && apt-get install -y --no-install-recommends {pkgs}",
    "alpine": "apk add --no-cache {pkgs}",
}
UPGRADE = {
    "debian": "apt-get update -qq && apt-get -y upgrade && apt-get -y autoremove && apt-get clean",
    "alpine": "apk update && apk upgrade",
}
USER_SCRIPT = ".ark/setup.sh"     # inside the VM's home: install commands the agent (or you) want repeated on a fresh VM


def family_key(family):
    return "alpine" if family == "alpine" else "debian"


def packages(family, profiles):
    """Space-separated package names for ``profiles`` on this family (unknown profile names raise ``ValueError``)."""
    out = []
    for p in profiles:
        if p not in PROFILES:
            raise ValueError(f"unknown profile '{p}' (known: {', '.join(PROFILES)})")
        for pkg in PROFILES[p][family_key(family)].split():
            if pkg not in out:
                out.append(pkg)
    return " ".join(out)


def install_command(family, profiles):
    return INSTALL[family_key(family)].format(pkgs=packages(family, profiles))


def parse_profiles(text):
    """``"base, node"`` -> ``["base", "node"]`` (``base`` is always first)."""
    names = [t for t in (text or "").replace(",", " ").split() if t]
    return ["base"] + [n for n in names if n != "base"]
