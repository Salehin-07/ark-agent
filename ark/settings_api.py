"""JSON API behind the settings page: providers, agent options, the VM, environment variables, password, theme."""
import re
import threading

from flask import Blueprint, jsonify, request, session

from . import auth, config, providers, sandbox, store, vmenv
from . import engine as core
from . import setup as vmsetup

bp = Blueprint("settings_api", __name__)
SECRET_HDR = re.compile(r"auth|key|token|secret|cookie", re.I)
THEMES = ("dark", "light", "amber", "solarized", "dracula", "github", "ubuntu", "retro", "nord", "gruvbox", "matrix",
          "tokyonight", "catppuccin", "monokai", "everforest", "ayu", "papercolor")


def _need_login():
    if not auth.logged_in(session):
        return jsonify(error="unauthorized"), 401
    return None


def _providers_view():
    rows = providers.public_table(config.OWNER)
    keep = ("id", "name", "kind", "base", "model", "env", "needs_key", "note", "custom", "enabled", "has_key", "key_source",
            "key_env", "usable", "context", "max_tokens", "headers", "extra_body")
    saved = providers.load()["providers"]
    out = []
    for r in rows:
        d = {k: r[k] for k in keep}
        d["headers"] = {k: ("***" if SECRET_HDR.search(k) else v) for k, v in d["headers"].items()}
        d["saved"] = r["id"] in saved
        out.append(d)
    return {"providers": out, "default": providers.load().get("default") or "", "options": providers.options(),
            "modes": [{"id": m, "help": core.MODE_HELP[m]} for m in core.MODES],
            "chats": len(store.list_sessions(config.OWNER)), "active": len(core.active())}


def _vm_view():
    st = sandbox.status()
    st["profiles"] = [{"id": k, "help": vmsetup.DESCRIPTIONS.get(k, "")} for k in vmsetup.PROFILES]
    return st


@bp.get("/api/settings")
def get_settings():
    e = _need_login()
    if e:
        return e
    env = vmenv.load()
    return jsonify(agent=_providers_view(), vm=_vm_view(), env=sorted(env),
                   password={"source": auth.source(), "insecure": auth.insecure(), "min": config.MIN_PASSWORD},
                   theme=session.get("theme") or "dark", themes=THEMES, profile=config.PROFILE,
                   platform=config.PLATFORM or "", keepalive=config.KEEPALIVE)


@bp.post("/api/settings/agent/<action>")
def agent_action(action):
    e = _need_login()
    if e:
        return e
    data = request.get_json(silent=True) or {}
    pid = providers._clean_id(data.get("id") or "")
    if action == "save":
        fields = {k: data[k] for k in ("name", "kind", "base", "model", "enabled", "context", "max_tokens", "headers",
                                       "extra_body", "needs_key") if k in data}
        if data.get("clear_key"):
            fields["api_key"] = ""
        elif isinstance(data.get("api_key"), str) and data["api_key"].strip():
            fields["api_key"] = data["api_key"]
        try:
            providers.save_provider(pid, fields)
        except (ValueError, TypeError) as ex:
            return jsonify(ok=False, message=str(ex)), 400
        return jsonify(ok=True, message=f"saved provider '{pid}'", **_providers_view())
    if action == "remove":
        if not pid:
            return jsonify(ok=False, message="no provider chosen"), 400
        providers.remove_provider(pid)
        return jsonify(ok=True, message=f"removed the saved settings of '{pid}'", **_providers_view())
    if action == "default":
        if not any(r["id"] == pid and r["usable"] for r in providers.provider_table(config.OWNER)):
            return jsonify(ok=False, message="that provider has no key yet"), 400
        providers.set_default(pid)
        return jsonify(ok=True, message=f"'{pid}' is now the default provider", **_providers_view())
    if action == "test":
        cfg = providers.config_for(pid, config.OWNER)
        if not cfg:
            return jsonify(ok=False, message="add a key (or a base URL) first"), 400
        r = providers.test(cfg)
        if r["ok"]:
            msg = f"{cfg['name']} works: {r['ms']} ms" + (f", {r['models']} models" if r["models"] else "")
            return jsonify(ok=True, message=msg)
        return jsonify(ok=False, message=r["message"][:300]), 400
    if action == "options":
        o = {}
        try:
            if data.get("mode") in core.MODES:
                o["mode"] = data["mode"]
            for k in ("max_steps", "max_runs", "compact_pct", "bash_timeout"):
                if k in data and data[k] not in ("", None):
                    o[k] = int(data[k])
        except (TypeError, ValueError):
            return jsonify(ok=False, message="numbers only, please"), 400
        if isinstance(data.get("instructions"), str):
            o["instructions"] = data["instructions"][:8000]
        providers.set_options(o)
        return jsonify(ok=True, message="agent options saved", **_providers_view())
    return jsonify(error="unknown action"), 404


# ------------------------------------------------------------------------------------------------- VM
@bp.get("/api/vm")
def vm_status():
    e = _need_login()
    if e:
        return e
    return jsonify(_vm_view())


@bp.post("/api/vm/<action>")
def vm_action(action):
    e = _need_login()
    if e:
        return e
    data = request.get_json(silent=True) or {}
    try:
        if action == "install":
            sandbox.install(str(data.get("distro") or "") or None, force=False)
        elif action == "setup":
            names = [n for n in data.get("profiles", []) if isinstance(n, str)]
            vmsetup.packages(sandbox.family() or "debian", names)          # validates names
            threading.Thread(target=lambda: sandbox.provision(names), daemon=True).start()
        elif action == "upgrade":
            sandbox.upgrade(wait=False)
        elif action == "reset":
            if core.active():
                return jsonify(ok=False, message="the agent is working: wait for it to finish or stop it first"), 409
            sandbox.reset(keep_home=not data.get("wipe_home"))
            if data.get("reinstall", True):
                sandbox.install(str(data.get("distro") or "") or None)
        else:
            return jsonify(error="unknown action"), 404
    except (sandbox.SandboxError, ValueError) as ex:
        return jsonify(ok=False, message=str(ex)), 400
    return jsonify(ok=True, message=action + " started", vm=_vm_view())


# ------------------------------------------------------------------------------- environment, password, theme
@bp.post("/api/settings/env")
def env_set():
    e = _need_login()
    if e:
        return e
    d = request.get_json(silent=True) or {}
    name, value = str(d.get("name") or "").strip(), str(d.get("value") or "")
    try:
        if d.get("unset"):
            vmenv.unset(name)
        else:
            vmenv.set_var(name, value)
    except ValueError as ex:
        return jsonify(ok=False, message=str(ex)), 400
    return jsonify(ok=True, env=sorted(vmenv.load()))


@bp.post("/api/settings/password")
def password():
    e = _need_login()
    if e:
        return e
    d = request.get_json(silent=True) or {}
    ip = request.remote_addr or "?"
    if auth.locked(ip):
        return jsonify(ok=False, message="too many wrong attempts: wait a few minutes"), 429
    if not auth.verify(str(d.get("current") or "")):
        auth.failed(ip)
        return jsonify(ok=False, message="the current password is wrong"), 403
    try:
        auth.set_password(str(d.get("new") or ""))
    except ValueError as ex:
        return jsonify(ok=False, message=str(ex)), 400
    auth.succeeded(ip)
    auth.sign_in(session)              # this browser stays signed in; every other session is now invalid
    return jsonify(ok=True, message="password changed; other devices were signed out", insecure=auth.insecure())


@bp.post("/api/settings/theme")
def theme():
    e = _need_login()
    if e:
        return e
    t = str((request.get_json(silent=True) or {}).get("theme") or "")
    if t not in THEMES:
        return jsonify(ok=False, message="unknown theme"), 400
    session["theme"] = t
    session.permanent = True
    return jsonify(ok=True, theme=t)
