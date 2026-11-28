"""The Flask application: login, the agent page, the settings page, health check, preview proxy."""
import os
from datetime import timedelta
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for

from . import __version__, auth, config, keepalive, sandbox, settings_api, web
from . import preview as preview_mod

_started = False


def _client_ip():
    return request.remote_addr or "?"


def create_app():
    app = Flask(__name__, static_folder=str(config.HERE / "static"), template_folder=str(config.HERE / "templates"))
    app.config.update(
        SECRET_KEY=config.read_secret("secret.key"),
        SESSION_COOKIE_NAME="ark_session", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=config.COOKIE_SECURE, PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=32 * 1024 * 1024, SEND_FILE_MAX_AGE_DEFAULT=3600, JSON_SORT_KEYS=False,
    )
    if config.TRUST_PROXY:
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    app.register_blueprint(web.bp)
    app.register_blueprint(settings_api.bp)
    app.register_blueprint(preview_mod.bp)

    @app.before_request
    def guard():
        """CSRF: a state-changing request must come from this site (browsers always send Sec-Fetch-Site / Origin)."""
        if request.method in ("GET", "HEAD", "OPTIONS") or request.path.startswith("/preview/"):
            return None
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return jsonify(error="cross-site request refused"), 403
        origin = request.headers.get("Origin")
        if origin and origin != "null" and urlsplit(origin).netloc != request.host:
            return jsonify(error="cross-origin request refused"), 403
        return None

    @app.after_request
    def headers(resp):
        if not request.path.startswith("/preview/"):
            resp.headers.setdefault("X-Content-Type-Options", "nosniff")
            resp.headers.setdefault("X-Frame-Options", "DENY")
            resp.headers.setdefault("Referrer-Policy", "same-origin")
            resp.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        return resp

    @app.get("/")
    def index():
        return redirect(url_for("agent_ui.page") if auth.logged_in(session) else url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            if auth.logged_in(session):
                return redirect(url_for("agent_ui.page"))
            return render_template("login.html", error="", version=__version__)
        ip = _client_ip()
        wait = auth.locked(ip)
        if wait:
            return render_template("login.html", error=f"Too many attempts. Try again in {wait} s.", version=__version__), 429
        if auth.verify(request.form.get("password", "")):
            auth.succeeded(ip)
            theme = session.get("theme")
            session.clear()
            if theme:
                session["theme"] = theme
            auth.sign_in(session)
            session.permanent = True
            return redirect(url_for("agent_ui.page"))
        auth.failed(ip)
        return render_template("login.html", error="Wrong password.", version=__version__), 401

    @app.route("/logout", methods=["GET", "POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/settings")
    def settings_page():
        if not auth.logged_in(session):
            return redirect(url_for("login"))
        resp = Response(render_template("settings.html", theme=session.get("theme") or "dark", version=__version__,
                                        v=int(os.path.getmtime(config.HERE / "static" / "settings.js"))))
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/healthz")
    def healthz():
        return Response("ok\n", mimetype="text/plain", headers={"Cache-Control": "no-store"})

    @app.get("/manifest.webmanifest")
    def manifest():
        return jsonify(name="Ark-Agent", short_name="Ark-Agent", description="An AI agent with its own Linux VM.",
                       start_url="/agent", scope="/", display="standalone", background_color="#0b0f14", theme_color="#0b0f14",
                       icons=[{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                              {"src": "/static/logo.png", "sizes": "512x512", "type": "image/png"}])

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return jsonify(error="not found"), 404
        return Response("Not found\n", 404, mimetype="text/plain")

    @app.errorhandler(413)
    def too_big(_e):
        return jsonify(error="that request is too large"), 413

    return app


def startup():
    """Once per process: warn about the default password, set the VM up in the background, start the keep-alive."""
    global _started
    if _started:
        return
    _started = True
    if auth.insecure():
        bar = "=" * 64
        print(f"\n{bar}\n Ark-Agent is using the DEFAULT password: ark\n"
              " Anyone who can reach this site can sign in and run commands.\n"
              " Change it now: Settings > Account, `ark passwd`, or set ARK_PASSWORD.\n" + bar + "\n", flush=True)
    elif auth.source() == "env" and len(os.environ.get("ARK_PASSWORD", "")) < config.MIN_PASSWORD:
        print(f"[ark] warning: ARK_PASSWORD is shorter than {config.MIN_PASSWORD} characters", flush=True)
    sandbox.autostart()
    keepalive.start()
