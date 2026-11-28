"""CLI, login/security of the web app, settings API, preview proxy."""
import contextlib
import io
import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import helpers  # noqa: F401
from base import Base
from test_agent import Fake

from ark import auth, cli, config, preview, providers, store, vmenv


class CliTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.fake = Fake()

    @classmethod
    def tearDownClass(cls):
        cls.fake.shutdown()
        cls.fake.server_close()

    def setUp(self):
        super().setUp()
        self.fake.script, self.fake.requests = [], []
        providers._path().unlink(missing_ok=True)

    def call(self, *argv):
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            try:
                code = cli.main(list(argv))
            except SystemExit as x:
                code = x.code if isinstance(x.code, int) else 1
                e.write(str(x.code) if not isinstance(x.code, int) else "")
        return code, o.getvalue(), e.getvalue()

    def provider(self):
        code, out, _ = self.call("providers", "set", "fake", "--key", "sk-abcdefgh1234", "--model", "m1", "--base", self.fake.base)
        self.assertEqual(code, 0, out)

    def test_run_without_provider_explains(self):
        code, _o, e = self.call("run", "hello")
        self.assertNotEqual(code, 0)
        self.assertIn("ark providers set", e)

    def test_providers_set_list_default(self):
        self.provider()
        code, out, _ = self.call("providers")
        self.assertIn("fake", out)
        self.assertNotIn("sk-abcdefgh1234", out)
        self.assertEqual(providers.load()["default"], "fake")

    def test_run_prints_the_answer_and_runs_tools(self):
        self.provider()
        work = os.path.join(config.DATA_DIR, "cliwork")
        os.makedirs(work, exist_ok=True)
        self.fake.script = [{"calls": [{"name": "write", "args": {"path": "hello.txt", "content": "hi\n"}}]}, {"text": "wrote it"}]
        code, out, err = self.call("run", "--mode", "auto", "--cwd", work, "make a file")
        self.assertEqual(code, 0, err)
        self.assertIn("wrote it", out)
        self.assertEqual(open(os.path.join(work, "hello.txt")).read(), "hi\n")
        self.assertEqual(len(store.list_sessions(config.OWNER)) >= 1, True)

    def test_run_denies_permission_prompts_without_a_terminal(self):
        self.provider()
        work = os.path.join(config.DATA_DIR, "cliwork2")
        os.makedirs(work, exist_ok=True)
        self.fake.script = [{"calls": [{"name": "bash", "args": {"command": "touch nope.txt"}}]}, {"text": "could not"}]
        code, out, err = self.call("run", "--mode", "ask", "--cwd", work, "touch a file")
        self.assertFalse(os.path.exists(os.path.join(work, "nope.txt")))
        self.assertIn("--mode auto", err)

    def test_passwd_and_env(self):
        self.assertEqual(self.call("passwd", "short")[0], 1)
        self.assertEqual(self.call("env", "set", "MY_VAR", "v1")[0], 0)
        self.assertIn("MY_VAR", self.call("env")[1])
        self.assertEqual(self.call("env", "set", "ARK_PASSWORD", "x")[0], 1)
        self.call("env", "unset", "MY_VAR")
        self.assertNotIn("MY_VAR", vmenv.load())

    def test_doctor_runs(self):
        code, out, _ = self.call("doctor")
        self.assertIn("Ark-Agent", out)
        self.assertIn("host mode", out)


class WebTests(Base):
    def test_login_flow_and_lockout(self):
        c = self.anon()
        self.assertEqual(c.get("/").status_code, 302)
        self.assertEqual(c.get("/login").status_code, 200)
        for _ in range(3):
            self.assertEqual(c.post("/login", data={"password": "nope"}).status_code, 401)
        r = c.post("/login", data={"password": "adminpass123"})
        self.assertEqual(r.status_code, 429)            # locked out even with the right password
        auth.reset_limits()
        r = c.post("/login", data={"password": "adminpass123"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(c.get("/agent").status_code, 200)
        c.get("/logout")
        self.assertEqual(c.get("/agent").status_code, 302)

    def test_everything_needs_login(self):
        c = self.anon()
        for path in ("/api/agent/state", "/api/settings", "/api/vm", "/api/agent/sessions"):
            self.assertEqual(c.get(path).status_code, 401, path)
        self.assertEqual(c.get("/settings").status_code, 302)
        self.assertEqual(c.get("/preview/8000/").status_code, 401)
        self.assertEqual(c.get("/healthz").status_code, 200)

    def test_security_headers_and_csrf(self):
        c = self.client()
        r = c.get("/agent")
        self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertNotIn("<script>", r.get_data(as_text=True).replace('<script src', ''))     # no inline scripts
        r = c.post("/api/settings/theme", json={"theme": "nord"}, headers={"Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        r = c.post("/api/settings/theme", json={"theme": "nord"}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.post("/api/settings/theme", json={"theme": "nord"}).status_code, 200)

    def test_settings_api_never_returns_keys(self):
        c = self.client()
        r = c.post("/api/settings/agent/save", json={"id": "groq", "api_key": "gsk_secretvalue99", "model": "x"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("gsk_secretvalue99", r.get_data(as_text=True))
        self.assertNotIn("gsk_secretvalue99", c.get("/api/settings").get_data(as_text=True))
        self.assertNotIn("gsk_secretvalue99", c.get("/api/agent/state").get_data(as_text=True))

    def test_env_vars_are_write_only_and_validated(self):
        c = self.client()
        self.assertEqual(c.post("/api/settings/env", json={"name": "TOKEN_A", "value": "s3cr3t"}).status_code, 200)
        data = c.get("/api/settings").get_data(as_text=True)
        self.assertIn("TOKEN_A", data)
        self.assertNotIn("s3cr3t", data)
        self.assertEqual(c.post("/api/settings/env", json={"name": "PATH", "value": "x"}).status_code, 400)
        self.assertEqual(c.post("/api/settings/env", json={"name": "ARK_X", "value": "x"}).status_code, 400)
        c.post("/api/settings/env", json={"name": "TOKEN_A", "unset": True})

    def test_password_change_works_even_with_env_password_and_signs_others_out(self):
        self.addCleanup(auth._file().unlink, missing_ok=True)
        c, other = self.client(), self.client()
        self.assertEqual(c.get("/api/settings").get_json()["password"]["source"], "env")
        bad = c.post("/api/settings/password", json={"current": "wrong-pass-1", "new": "brand-new-pass-9"})
        self.assertEqual(bad.status_code, 403)
        self.assertEqual(c.post("/api/settings/password", json={"current": "adminpass123", "new": "short"}).status_code, 400)
        self.assertEqual(c.post("/api/settings/password", json={"current": "adminpass123", "new": "ark"}).status_code, 400)
        r = c.post("/api/settings/password", json={"current": "adminpass123", "new": "brand-new-pass-9"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(c.get("/api/settings").status_code, 200)              # this browser stays signed in
        self.assertEqual(other.get("/api/settings").status_code, 401)          # every other session is signed out
        auth.reset_limits()
        self.assertEqual(self.anon().post("/login", data={"password": "adminpass123"}).status_code, 401)   # the env one is replaced
        self.assertEqual(self.anon().post("/login", data={"password": "brand-new-pass-9"}).status_code, 302)
        self.assertEqual(c.get("/api/settings").get_json()["password"]["source"], "file")

    def test_default_password_is_ark_and_every_page_warns(self):
        env = os.environ.pop("ARK_PASSWORD")
        self.addCleanup(os.environ.__setitem__, "ARK_PASSWORD", env)
        auth.reset_limits()
        c = self.anon()
        self.assertEqual(c.post("/login", data={"password": "adminpass123"}).status_code, 401)
        self.assertEqual(c.post("/login", data={"password": "ark"}).status_code, 302)
        self.assertTrue(c.get("/api/settings").get_json()["password"]["insecure"])
        self.assertTrue(c.get("/api/agent/state").get_json()["insecure_password"])

    def test_manifest_and_theme(self):
        c = self.client()
        self.assertEqual(c.get("/manifest.webmanifest").get_json()["name"], "Ark-Agent")
        self.assertEqual(c.post("/api/settings/theme", json={"theme": "bogus"}).status_code, 400)
        c.post("/api/settings/theme", json={"theme": "dracula"})
        self.assertIn('data-theme="dracula"', c.get("/settings").get_data(as_text=True))


class AuthUnitTests(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop("ARK_PASSWORD")
        auth._file().unlink(missing_ok=True)
        auth.reset_limits()

    def tearDown(self):
        os.environ["ARK_PASSWORD"] = self._env
        auth._file().unlink(missing_ok=True)

    def test_default_password(self):
        self.assertEqual(auth.source(), "default")
        self.assertTrue(auth.insecure())
        self.assertTrue(auth.verify("ark"))
        self.assertFalse(auth.verify("Ark"))
        self.assertFalse(auth.verify(""))

    def test_env_password_replaces_the_default(self):
        os.environ["ARK_PASSWORD"] = "a-longer-secret-1"
        self.assertEqual(auth.source(), "env")
        self.assertFalse(auth.insecure())
        self.assertTrue(auth.verify("a-longer-secret-1"))
        self.assertFalse(auth.verify("ark"))
        os.environ["ARK_PASSWORD"] = "ark"
        self.assertTrue(auth.insecure())                       # choosing the default on purpose is still insecure

    def test_stored_password_beats_env_and_default(self):
        os.environ["ARK_PASSWORD"] = "a-longer-secret-1"
        auth.set_password("saved-password-77")
        self.assertEqual(auth.source(), "file")
        self.assertTrue(auth.verify("saved-password-77"))
        self.assertFalse(auth.verify("a-longer-secret-1"))
        self.assertEqual(oct(os.stat(auth._file()).st_mode & 0o777), "0o600")
        self.assertNotIn("saved-password-77", auth._file().read_text())

    def test_set_password_rules(self):
        for bad in ("short", "ark", "x" * 300, 12345):
            with self.assertRaises(ValueError):
                auth.set_password(bad)

    def test_fingerprint_follows_the_password(self):
        fp0 = auth.fingerprint()
        auth.set_password("first-saved-pass")
        fp1 = auth.fingerprint()
        auth.set_password("second-saved-pass")
        self.assertEqual(len({fp0, fp1, auth.fingerprint()}), 3)
        sess = {"ok": True, "pv": auth.fingerprint()}
        self.assertTrue(auth.logged_in(sess))
        auth.set_password("third-saved-pass")
        self.assertFalse(auth.logged_in(sess))
        self.assertFalse(auth.logged_in({"ok": True}))


class _App(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/redir"):
            self.send_response(302)
            self.send_header("Location", "/page.html")
            self.end_headers()
            return
        body = b'<html><link href="/s.css"><a href="/x">x</a><a href="//cdn/y">y</a><img src="/i.png"></html>'
        if self.path.endswith(".css"):
            body = b"a{background:url(/bg.png)}"
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if self.path.endswith(".css") else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"got": data.decode(), "cookie": self.headers.get("Cookie")}).encode())


class PreviewTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _App)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_html_and_css_are_rewritten(self):
        c = self.client()
        body = c.get(f"/preview/{self.port}/").get_data(as_text=True)
        self.assertIn(f'href="/preview/{self.port}/s.css"', body)
        self.assertIn(f'href="/preview/{self.port}/x"', body)
        self.assertIn('href="//cdn/y"', body)              # protocol-relative URLs are left alone
        css = c.get(f"/preview/{self.port}/s.css").get_data(as_text=True)
        self.assertIn(f"url(/preview/{self.port}/bg.png)", css)

    def test_redirects_post_and_cookie_isolation(self):
        c = self.client()
        r = c.get(f"/preview/{self.port}/redir")
        self.assertEqual(r.headers["Location"], f"/preview/{self.port}/page.html")
        r = c.post(f"/preview/{self.port}/echo", data="hello")
        j = r.get_json()
        self.assertEqual(j["got"], "hello")
        self.assertIsNone(j["cookie"])                      # the Ark-Agent session cookie never reaches the app

    def test_port_rules(self):
        c = self.client()
        self.assertEqual(c.get("/preview/80/").status_code, 400)
        self.assertEqual(c.get(f"/preview/{config.PORT}/").status_code, 400)
        self.assertEqual(c.get("/preview/1/").status_code, 400)
        r = c.get("/preview/59999/")
        self.assertEqual(r.status_code, 502)
        self.assertTrue(preview.allowed_port(8000))


if __name__ == "__main__":
    unittest.main()
