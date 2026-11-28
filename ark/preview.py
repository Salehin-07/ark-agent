"""``/preview/<port>/...``: a small authenticated reverse proxy to a web app the agent started in its VM.

The VM shares the server's network, so an app listening on ``127.0.0.1:<port>`` is reachable from here. Browsers get it
behind the same login, under a path prefix, which means a few things are rewritten on the way back:

* ``Location`` headers and root-relative URLs in HTML (``href="/x"``, ``src="/x"``, ``action="/x"``) and CSS (``url(/x)``)
  get the ``/preview/<port>`` prefix, so plain sites, Flask, FastAPI and Express apps work unchanged;
* compressed bodies are never requested upstream (``Accept-Encoding: identity``), so the rewriting can see the text.

Not supported: WebSockets, and JavaScript that builds absolute paths (``fetch('/api')``): give such an app a base path.
"""
import re

import requests
from flask import Blueprint, Response, abort, request, session, stream_with_context

from . import auth, config

bp = Blueprint("preview", __name__)
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
       "upgrade", "content-length", "content-encoding", "set-cookie", "server", "date"}
MAX_REWRITE = 4 * 1024 * 1024
_ATTR = re.compile(rb"""(\b(?:href|src|action|poster|data-src|formaction)\s*=\s*["'])/(?!/)""", re.I)
_CSS = re.compile(rb"""(url\(\s*["']?)/(?!/)""", re.I)


def allowed_port(port):
    return 1024 <= port <= 65535 and port != config.PORT


def rewrite(body, ctype, prefix):
    p = prefix.encode()
    if "html" in ctype:
        body = _ATTR.sub(lambda m: m.group(1) + p + b"/", body)
    if "html" in ctype or "css" in ctype:
        body = _CSS.sub(lambda m: m.group(1) + p + b"/", body)
    return body


@bp.route("/preview/<int:port>/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
@bp.route("/preview/<int:port>/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def proxy(port, path):
    if not config.env_bool("ARK_PREVIEW", True):
        abort(404)
    if not auth.logged_in(session):
        return Response("sign in first", 401, mimetype="text/plain")
    if not allowed_port(port):
        return Response("that port cannot be previewed (use 1024-65535, not Ark-Agent's own port)", 400, mimetype="text/plain")
    prefix = f"/preview/{port}"
    url = f"http://127.0.0.1:{port}/{path}"
    skip = {"host", "cookie", "accept-encoding", "content-length", "connection", "origin", "referer", "authorization"}
    headers = {k: v for k, v in request.headers if k.lower() not in skip}
    headers["Accept-Encoding"] = "identity"
    headers["X-Forwarded-Prefix"] = prefix
    try:
        up = requests.request(request.method, url, params=request.args, headers=headers, data=request.get_data() or None,
                              stream=True, allow_redirects=False, timeout=(3, 120))
    except requests.ConnectionError:
        return Response(f"nothing is listening on port {port} in the VM (start the app first, on 127.0.0.1 or 0.0.0.0)", 502,
                        mimetype="text/plain")
    except requests.RequestException as e:
        return Response(f"preview failed: {e.__class__.__name__}", 502, mimetype="text/plain")
    out = {k: v for k, v in up.headers.items() if k.lower() not in HOP}
    loc = out.get("Location")
    if loc:
        if loc.startswith("/") and not loc.startswith("//"):
            out["Location"] = prefix + loc
        else:
            m = re.match(rf"https?://(?:127\.0\.0\.1|localhost|0\.0\.0\.0):{port}(/.*)?$", loc)
            if m:
                out["Location"] = prefix + (m.group(1) or "/")
    ctype = up.headers.get("Content-Type", "")
    size = int(up.headers.get("Content-Length") or 0)
    if request.method != "HEAD" and ("html" in ctype or "css" in ctype) and size <= MAX_REWRITE:
        body = rewrite(up.content, ctype, prefix)
        up.close()
        return Response(body, up.status_code, out)

    def gen():
        try:
            yield from up.iter_content(16384)
        finally:
            up.close()
    return Response(stream_with_context(gen()), up.status_code, out)
