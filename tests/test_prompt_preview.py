"""What the agent is told about itself, and the preview tool."""
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import helpers  # noqa: F401
from base import Base
from ark import config, engine, store, tools


def ctx(mode="auto"):
    s = store.create("ark", str(config.HOST_WORKDIR), mode=mode)
    return tools.Ctx("ark", s, str(config.HOST_WORKDIR), threading.Event())


class PromptTests(Base):
    def prompt(self, mode="ask"):
        return engine.build_system(ctx(mode), mode)

    def test_it_knows_who_it_is(self):
        p = self.prompt()
        self.assertTrue(p.startswith("# Who you are"))
        for needle in ("Ark-Agent", "Md Abu Salehin", "autonomous software engineer", "your own", "root"):
            self.assertIn(needle, p)

    def test_it_knows_its_environment_and_commands(self):
        p = self.prompt()
        self.assertIn("Python: always use uv", p.replace("**", ""))
        self.assertIn("`ark` command", p)
        self.assertIn("runs on the *server*", p)
        self.assertIn("~/.ark/setup.sh", p)
        self.assertIn("256-512 MB", p)

    def test_it_is_told_to_be_effective_and_efficient(self):
        p = self.prompt()
        self.assertIn("# Be effective and efficient", p)
        for needle in ("issue independent reads", "choose correctness", "Run the code before claiming", "Lead with the result"):
            self.assertIn(needle, p.replace("\\\n", ""), needle)

    def test_it_knows_to_use_the_preview_tool(self):
        p = self.prompt()
        self.assertIn("**preview** tool", p)
        self.assertIn("then show it with the preview tool", p)
        self.assertIn("preview", {t["name"] for t in tools.TOOLS})

    def test_prompt_stays_small(self):
        self.assertLess(len(self.prompt()), 9500)        # about 2,300 tokens, paid on every turn

    def test_preview_is_allowed_in_plan_mode(self):
        self.assertIn("preview", tools.READ_ONLY)


class _App(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/boom":
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Traceback: kaboom")
            return
        html = b"<html><title>My  Site</title><script>fetch('/api/items')</script></html>" if self.path == "/abs" \
            else b"<html><title>My  Site</title><a href='x.html'>x</a></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)


class PreviewToolTests(Base):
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

    def test_working_app_returns_the_link(self):
        r = tools.t_preview(ctx(), {"port": self.port})
        self.assertTrue(r["ok"], r)
        self.assertIn("HTTP 200", r["content"])
        self.assertIn("Page title: My Site", r["content"])
        self.assertIn(f"/preview/{self.port}/", r["content"])
        self.assertEqual(r["ui"]["link"], f"/preview/{self.port}/")
        self.assertNotIn("Warning", r["content"])

    def test_path_is_kept_in_the_link(self):
        r = tools.t_preview(ctx(), {"port": self.port, "path": "docs/a.html"})
        self.assertEqual(r["ui"]["link"], f"/preview/{self.port}/docs/a.html")

    def test_warns_about_absolute_fetch(self):
        r = tools.t_preview(ctx(), {"port": self.port, "path": "/abs"})
        self.assertIn("Warning", r["content"])
        self.assertIn("relative URLs", r["content"])

    def test_server_error_shows_the_start_of_the_body(self):
        r = tools.t_preview(ctx(), {"port": self.port, "path": "/boom"})
        self.assertTrue(r["ok"])
        self.assertIn("server error", r["content"])
        self.assertIn("kaboom", r["content"])

    def test_nothing_listening_explains_what_to_do(self):
        r = tools.t_preview(ctx(), {"port": 59321})
        self.assertFalse(r["ok"])
        self.assertIn("nothing is listening", r["content"])
        self.assertIn("background=true", r["content"])

    def test_port_and_path_rules(self):
        for bad in ({"port": 80}, {"port": config.PORT}, {"port": "x"}, {"port": 70000}, {"port": self.port, "path": "/a b"}):
            self.assertFalse(tools.t_preview(ctx(), bad)["ok"], bad)

    def test_can_be_turned_off(self):
        os.environ["ARK_PREVIEW"] = "0"
        try:
            r = tools.t_preview(ctx(), {"port": self.port})
            self.assertFalse(r["ok"])
            self.assertIn("ARK_PREVIEW=0", r["content"])
        finally:
            os.environ.pop("ARK_PREVIEW")


if __name__ == "__main__":
    unittest.main()
