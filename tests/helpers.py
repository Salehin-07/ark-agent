"""Shared test setup: isolates all Ark-Agent state in a throwaway data dir and defaults to host mode.

Must be imported BEFORE any ``ark`` module, because ``ark.config`` reads the environment at import time.
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

if not os.environ.get("ARK_TEST_KEEP"):
    _tmp = tempfile.mkdtemp(prefix="ark-test-")
    os.environ["ARK_DATA_DIR"] = _tmp
    os.environ.pop("ARK_VM_DIR", None)
    atexit.register(shutil.rmtree, _tmp, ignore_errors=True)
for _v in ("RENDER", "ARK_PUBLIC_URL", "ARK_KEEPALIVE", "ARK_DISTRO", "ARK_VM_ROOTFS_URL", "ARK_PROFILE", "PORT", "ARK_PORT"):
    os.environ.pop(_v, None)
os.environ["ARK_SANDBOX"] = "host"            # VM tests switch ark.config.SANDBOX themselves
os.environ["ARK_PASSWORD"] = "adminpass123"
os.environ["ARK_LOGIN_ATTEMPTS"] = "3"
os.environ["ARK_LOGIN_LOCKOUT"] = "30"
os.environ["ARK_MIN_PASSWORD"] = "8"
os.environ["ARK_VM_AUTOINSTALL"] = "0"
