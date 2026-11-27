"""A test base class: a fresh app, a logged-in client, clean state between tests."""
import unittest

import helpers  # noqa: F401
from ark import auth, tools
from ark.app import create_app

_app = None


def app():
    global _app
    if _app is None:
        _app = create_app()
        _app.config["TESTING"] = True
    return _app


class Base(unittest.TestCase):
    def setUp(self):
        auth.reset_limits()
        app()

    def tearDown(self):
        tools.kill_background()

    def anon(self):
        return app().test_client()

    def client(self):
        c = app().test_client()
        r = c.post("/login", data={"password": "adminpass123"})
        assert r.status_code == 302, r.status_code
        return c

    admin = client            # the agent tests were written with an ``admin()`` helper
