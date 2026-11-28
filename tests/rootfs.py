"""Build a tiny root filesystem (busybox) for VM tests, and serve it over HTTP like a distro mirror.

Tests need a real busybox binary: set ``ARK_TEST_BUSYBOX`` to a static one (``apt-get download busybox-static`` and
unpack it, or Alpine's ``busybox-static`` package). Without it the VM tests are skipped, everything else still runs.
"""
import io
import os
import shutil
import tarfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APPLETS = ("sh ash ls cat echo mkdir rm cp mv ln pwd env id uname sleep touch chmod head tail grep sed awk sort uniq wc tr "
           "find xargs date true false test printf kill ps basename dirname readlink tee seq expr diff which wget "
           "cut printenv hostname stat dd httpd nohup").split()


def busybox_path():
    p = os.environ.get("ARK_TEST_BUSYBOX") or ""
    return p if p and os.path.isfile(p) else ""


def build_tarball(dest, busybox=None):
    """Write ``dest`` (a .tar.gz) holding a minimal Alpine-looking system around ``busybox``."""
    busybox = busybox or busybox_path()
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(dest, "w:gz") as tf:
        for d in ("bin", "usr/bin", "usr/local/bin", "etc", "tmp", "root", "home", "dev", "proc", "var/tmp", "sbin"):
            ti = tarfile.TarInfo(d)
            ti.type = tarfile.DIRTYPE
            ti.mode = 0o755
            tf.addfile(ti)
        bb = tf.gettarinfo(busybox, "bin/busybox")
        bb.mode = 0o755
        with open(busybox, "rb") as f:
            tf.addfile(bb, f)
        for a in APPLETS:
            ti = tarfile.TarInfo(f"bin/{a}")
            ti.type = tarfile.SYMTYPE
            ti.linkname = "busybox"
            tf.addfile(ti)
        for name, text in (("etc/alpine-release", "3.99.0\n"), ("etc/os-release", 'NAME="Alpine Linux"\nID=alpine\n'),
                           ("etc/passwd", "root:x:0:0:root:/root:/bin/sh\n"), ("etc/group", "root:x:0:\n")):
            data = text.encode()
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(data))
    return dest


class Mirror(ThreadingHTTPServer):
    """Serves one directory; ``url(name)`` is what ``ARK_VM_ROOTFS_URL`` should point at."""
    daemon_threads = True

    def __init__(self, directory):
        directory = str(directory)

        class H(SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=directory, **k)

            def log_message(self, *a):
                pass
        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, name):
        return f"http://127.0.0.1:{self.server_address[1]}/{name}"


def cleanup(path):
    shutil.rmtree(path, ignore_errors=True)
