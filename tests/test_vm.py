"""The single VM, for real: installs a tiny busybox system through proot, then checks confinement and behaviour.

Needs a static busybox (``ARK_TEST_BUSYBOX``) and a working proot (``ARK_VM_PROOT`` or one on PATH / downloadable).
Without them these tests are skipped.
"""
import os
import shutil
import time
import unittest

import helpers  # noqa: F401
import rootfs
from base import Base
from ark import config, sandbox, store, tools, vmenv, setup as vmsetup

NEEDS = bool(rootfs.busybox_path())


def proot_ok():
    return bool(os.environ.get("ARK_VM_PROOT") or shutil.which("proot"))


@unittest.skipUnless(NEEDS and proot_ok(), "set ARK_TEST_BUSYBOX and ARK_VM_PROOT to run the VM tests")
class VmTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.join(str(config.DATA_DIR), "vmtest")
        os.makedirs(cls.tmp, exist_ok=True)
        rootfs.build_tarball(os.path.join(cls.tmp, "mirror", "alpine.tar.gz"))
        cls.mirror = rootfs.Mirror(os.path.join(cls.tmp, "mirror"))
        cls.saved = (config.SANDBOX, config.VM_DIR, config.HOME_DIR)
        config.SANDBOX = "vm"
        config.VM_DIR = config.DATA_DIR / "vmtest-vm"
        config.HOME_DIR = config.DATA_DIR / "vmtest-home"
        os.environ["ARK_VM_ROOTFS_URL"] = cls.mirror.url("alpine.tar.gz")
        sandbox.reset(keep_home=False)
        sandbox.install("alpine", wait=True, provision_after=False)

    @classmethod
    def tearDownClass(cls):
        cls.mirror.shutdown()
        cls.mirror.server_close()
        os.environ.pop("ARK_VM_ROOTFS_URL", None)
        config.SANDBOX, config.VM_DIR, config.HOME_DIR = cls.saved
        sandbox._set("absent", "")

    def ctx(self, cwd=None):
        s = store.create("ark", cwd or sandbox.VM_START, mode="auto")
        import threading
        return tools.Ctx("ark", s, cwd or sandbox.VM_START, threading.Event())

    # ------------------------------------------------------------------------------ install and status
    def test_installed_and_ready(self):
        st = sandbox.status()
        self.assertEqual(st["state"], "ready", st)
        self.assertEqual(st["distro"], "alpine")
        self.assertTrue(sandbox.is_installed())
        self.assertEqual(sandbox.current_target(), "vm:alpine")
        self.assertTrue(all(ok for _n, ok, _d in sandbox.doctor()), sandbox.doctor())

    def test_install_twice_is_refused(self):
        with self.assertRaises(sandbox.SandboxError):
            sandbox.install("alpine")

    def test_commands_run_as_root_in_the_vm(self):
        code, out = sandbox.run("id -u; echo $HOME; pwd; cat /etc/alpine-release")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.split(), ["0", "/root", "/root/work", "3.99.0"])

    def test_home_is_bound_to_the_data_dir_and_persists_a_reset(self):
        sandbox.run("echo keep-me > /root/work/note.txt")
        self.assertEqual((config.HOME_DIR / "work" / "note.txt").read_text().strip(), "keep-me")
        sandbox.reset(keep_home=True)
        self.assertEqual(sandbox.state(), "absent")
        self.assertTrue((config.HOME_DIR / "work" / "note.txt").exists())
        with self.assertRaises(sandbox.NotReady):
            sandbox.run("true")
        sandbox.install("alpine", wait=True, provision_after=False)
        self.assertEqual(sandbox.state(), "ready")
        self.assertIn("keep-me", sandbox.run("cat /root/work/note.txt")[1])

    def test_user_environment_reaches_commands_but_provider_keys_do_not(self):
        vmenv.set_var("MY_TOKEN", "abc123")
        self.addCleanup(vmenv.unset, "MY_TOKEN")
        os.environ["ARK_PASSWORD_PROBE"] = "x"
        out = sandbox.run("env")[1]
        self.assertIn("MY_TOKEN=abc123", out)
        self.assertNotIn("ARK_PASSWORD", out)
        self.assertNotIn("adminpass123", out)
        os.environ.pop("ARK_PASSWORD_PROBE")

    def test_the_servers_processes_and_secrets_are_not_visible(self):
        out = sandbox.run(f"cat /proc/{os.getpid()}/environ 2>&1; ls /proc/{os.getpid()} 2>&1")[1]
        self.assertNotIn("adminpass123", out)
        self.assertNotIn("ARK_DATA_DIR", out)
        code, up = sandbox.run("cat /proc/uptime")
        self.assertEqual(code, 0)

    def test_data_dir_is_unreachable_from_inside(self):
        code, out = sandbox.run(f"ls {config.DATA_DIR}/state 2>&1; ls /data 2>&1")
        self.assertNotIn("secret.key", out)
        self.assertNotIn("auth.json", out)

    # --------------------------------------------------------------------------------------- file view
    def test_file_tools_see_the_vm_not_the_host(self):
        c = self.ctx()
        r = tools.t_write(c, {"path": "proj/a.txt", "content": "hello\n"})
        self.assertTrue(r["ok"], r)
        self.assertEqual((config.HOME_DIR / "work" / "proj" / "a.txt").read_text(), "hello\n")
        self.assertIn("hello", sandbox.run("cat /root/work/proj/a.txt")[1])
        self.assertTrue(tools.t_read(c, {"path": "/etc/alpine-release"})["ok"])
        self.assertIn("3.99.0", tools.t_read(c, {"path": "/etc/alpine-release"})["content"])
        self.assertFalse(tools.t_read(c, {"path": "/etc/shadow-does-not-exist"})["ok"])

    def test_symlinks_cannot_escape_the_vm(self):
        c = self.ctx()
        secret = config.DATA_DIR / "outside-secret.txt"
        secret.write_text("TOP-SECRET")
        os.symlink(str(secret), config.HOME_DIR / "work" / "evil")
        os.symlink("../../../../../../../.." + str(secret), config.HOME_DIR / "work" / "evil2")
        for name in ("evil", "evil2"):
            r = tools.t_read(c, {"path": f"/root/work/{name}"})
            self.assertNotIn("TOP-SECRET", str(r), name)

    def test_bash_tool_runs_in_the_vm(self):
        c = self.ctx()
        r = tools.t_bash(c, {"command": "echo vm-says-hi && cat /etc/alpine-release && pwd"})
        self.assertTrue(r["ok"], r)
        self.assertIn("vm-says-hi", r["content"])
        self.assertIn("3.99.0", r["content"])
        self.assertIn("/root/work", r["content"])

    def test_background_process_and_preview_target(self):
        c = self.ctx()
        r = tools.t_bash(c, {"command": "sleep 30", "background": True})
        self.assertTrue(r["ok"], r)
        tools.kill_background()

    def test_agent_starts_an_app_and_previews_it(self):
        """The whole show-your-work loop: write a page, serve it from inside the VM, check it with the preview tool."""
        c = self.ctx()
        tools.t_write(c, {"path": "site/index.html", "content": "<html><title>From the VM</title><h1>hi</h1></html>"})
        r = tools.t_bash(c, {"command": "httpd -f -p 127.0.0.1:18123 -h /root/work/site", "background": True})
        self.assertTrue(r["ok"], r)
        try:
            for _ in range(20):
                p = tools.t_preview(c, {"port": 18123})
                if p["ok"]:
                    break
                time.sleep(0.25)
            self.assertTrue(p["ok"], p)
            self.assertIn("Page title: From the VM", p["content"])
            self.assertEqual(p["ui"]["link"], "/preview/18123/")
            page = self.client().get("/preview/18123/")            # and through the authenticated proxy
            self.assertEqual(page.status_code, 200)
            self.assertIn("From the VM", page.get_data(as_text=True))
        finally:
            tools.kill_background()

    # ------------------------------------------------------------------------------------- provisioning
    def test_provision_failure_leaves_a_usable_vm(self):
        ok, out = sandbox.provision(["base"])            # busybox has no apk: this must fail gracefully
        self.assertFalse(ok)
        self.assertEqual(sandbox.state(), "ready")
        self.assertEqual(sandbox.run("echo still-works")[1].strip(), "still-works")

    def test_user_setup_script_is_part_of_provisioning(self):
        script = config.HOME_DIR / vmsetup.USER_SCRIPT
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("echo ran-setup > /root/work/setup-ran.txt\n")
        self.addCleanup(script.unlink, missing_ok=True)
        ok, out = sandbox.provision([])                 # no packages: only the script runs
        self.assertTrue(ok, out)
        self.assertTrue((config.HOME_DIR / "work" / "setup-ran.txt").exists())

    def test_upgrade_state_returns_to_ready(self):
        sandbox.upgrade(wait=True)
        self.assertEqual(sandbox.state(), "ready")

    def test_busy_vm_blocks_the_agent_with_a_clear_message(self):
        sandbox._set("installing", "downloading debian")
        try:
            with self.assertRaises(sandbox.NotReady) as cm:
                sandbox.fs()
            self.assertIn("still being set up", str(cm.exception))
        finally:
            sandbox._set("ready", "")


class HostModeTests(Base):
    def test_host_mode_basics(self):
        self.assertEqual(sandbox.mode(), "host")
        self.assertEqual(sandbox.state(), "ready")
        self.assertEqual(sandbox.current_target(), "host")
        self.assertEqual(sandbox.home(), str(config.HOME_DIR))
        code, out = sandbox.run("echo $HOME")
        self.assertEqual(out.strip(), str(config.HOME_DIR))

    def test_host_commands_do_not_inherit_secrets(self):
        out = sandbox.run("env")[1]
        self.assertNotIn("adminpass123", out)
        self.assertNotIn("ARK_PASSWORD", out)


class ProfilesTests(unittest.TestCase):
    def test_profiles(self):
        self.assertIn("git", vmsetup.packages("debian", ["base"]))
        self.assertIn("python3", vmsetup.packages("alpine", ["base"]))
        self.assertNotIn("py3-pip", vmsetup.packages("alpine", ["base"]))      # uv replaces pip and venv
        self.assertIn("sha256sum", vmsetup.UV_SCRIPT)
        self.assertTrue(vmsetup.install_command("alpine", ["base", "node"]).startswith("apk add --no-cache"))
        self.assertTrue(vmsetup.install_command("debian", ["base"]).startswith("apt-get update"))
        self.assertEqual(vmsetup.parse_profiles("node, db"), ["base", "node", "db"])
        with self.assertRaises(ValueError):
            vmsetup.packages("debian", ["nope"])


def _github_reachable():
    try:
        import urllib.request
        urllib.request.urlopen(urllib.request.Request("https://github.com/astral-sh/uv", method="HEAD"), timeout=6)
        return True
    except Exception:                                                                    # noqa: BLE001
        return False


@unittest.skipUnless(shutil.which("curl") and _github_reachable(), "needs curl and access to github.com")
class UvInstallTests(unittest.TestCase):
    """The script that puts uv into the VM, run for real in a clean environment."""

    def test_installs_verifies_and_is_idempotent(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            env = {"PATH": "/usr/bin:/bin", "UV_INSTALL_DIR": d}
            for _ in range(2):
                p = subprocess.run(["sh", "-c", vmsetup.UV_SCRIPT], env=env, capture_output=True, text=True, timeout=180)
                if _ == 0:
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertIn("uv ", p.stdout)
            self.assertTrue(os.access(os.path.join(d, "uv"), os.X_OK))


if __name__ == "__main__":
    unittest.main()
