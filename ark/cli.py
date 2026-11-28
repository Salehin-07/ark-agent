"""The ``ark`` command: run the server, talk to the agent from a terminal, manage its VM, providers and password.

    ark serve                    start the web server (gunicorn when available)
    ark run "fix the failing test"    one headless turn; prints the answer (use --mode auto to let it act freely)
    ark chat                     interactive terminal chat
    ark sessions                 list / show / delete saved chats
    ark providers                list / set / default / test / remove AI providers
    ark vm status|install|setup|upgrade|reset|shell|exec|list     manage the agent's Linux system
    ark env                      list / set / unset variables the agent's commands can read
    ark passwd  set the login password
    ark doctor                   check that everything needed is in place
"""
import argparse
import getpass
import os
import sys
import time

from . import __version__, auth, config, providers, sandbox, store, vmenv
from . import engine as core


def out(*a):
    print(*a, flush=True)


def err(*a):
    print(*a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------ serve
def cmd_serve(args):
    if args.host:
        os.environ["ARK_HOST"] = args.host
    if args.port:
        os.environ["ARK_PORT"] = str(args.port)
    try:
        import gunicorn  # noqa: F401
        have = os.name == "posix"
    except ImportError:
        have = False
    if have and args.server != "builtin":
        os.execvp(sys.executable, [sys.executable, "-m", "gunicorn", "-c", "python:ark.gunicorn_conf", "ark.wsgi:app"])
    from werkzeug.serving import make_server
    from .app import create_app, startup
    app = create_app()
    startup()
    host, port = os.environ.get("ARK_HOST", config.HOST), int(os.environ.get("ARK_PORT") or config.PORT)
    out(f"[ark] serving on http://{host}:{port} (built-in server: for development; install gunicorn for production)")
    srv = make_server(host, port, app, threaded=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        core.cancel_all()
    return 0


# ----------------------------------------------------------------------------------------- running turns
def new_session(cwd, provider=None, model=None, mode=None):
    view = sandbox.fs(config.OWNER)
    start = view.default_cwd()
    if cwd:
        hp = view.host(cwd, start)
        if not os.path.isdir(hp):
            raise SystemExit(f"no such directory: {cwd}")
        start = view.virt(hp)
    cfg = providers.resolve(config.OWNER, provider, model)
    if not cfg:
        raise SystemExit("no AI provider is ready: run `ark providers set <id> --key <API key>` (see `ark providers`)")
    return store.create(config.OWNER, start, provider=cfg["id"], model=cfg["model"],
                        mode=mode or providers.options()["mode"], target=sandbox.current_target(config.OWNER) or "")


def run_turn(sess, text, interactive=False, quiet=False):
    """Run one turn and stream it to the terminal. Returns the process exit code (0 ok, 1 error)."""
    cmd = core.handle_command(config.OWNER, sess, text)
    if cmd is not None:
        if cmd.get("notice"):
            out(cmd["notice"])
        if not cmd.get("prompt") and cmd.get("start") != "compact":
            return 0
    try:
        run = core.start(config.OWNER, sess, text, **({"prompt": cmd["prompt"]} if cmd and cmd.get("prompt") else {}))
    except core.Busy as e:
        err(str(e))
        return 1
    seq, code, midline = 0, 0, False
    try:
        while True:
            evs, done, _reset = run.follow(seq, 1.0)
            for ev in evs:
                seq = ev["seq"]
                t = ev["t"]
                if t == "text":
                    sys.stdout.write(ev["d"])
                    sys.stdout.flush()
                    midline = not ev["d"].endswith("\n")
                elif t == "tool" and not quiet:
                    if midline:
                        out()
                        midline = False
                    err(f"  > {ev.get('title') or ev.get('name')}")
                elif t == "tool_end" and not quiet and not ev.get("ok"):
                    err("    (failed)")
                elif t in ("notice", "error"):
                    if midline:
                        out()
                        midline = False
                    err(("error: " if t == "error" else "") + ev.get("m", ""))
                    code = 1 if t == "error" else code
                elif t == "ask":
                    code = max(code, _answer(sess, ev, interactive))
            if done:
                break
    except KeyboardInterrupt:
        run.cancel.set()
        err("\n(stopped)")
        code = 130
    if midline:
        out()
    return code


def _answer(sess, ev, interactive):
    """Permission prompts and questions. Without a terminal the safe answer is used (deny / first option)."""
    opts = ev.get("options") or []
    if not interactive or not sys.stdin.isatty():
        pick = "Deny" if ev.get("kind") == "permission" else (opts[0] if opts else "")
        err(f"  ? {ev.get('title')} -> {pick or '(no answer)'} (use --mode auto to allow actions without asking)")
        core.answer(config.OWNER, sess.id, ev["id"], pick)
        return 0
    err(f"\n? {ev.get('title')}")
    if ev.get("detail"):
        err(ev["detail"][:1500])
    for i, o in enumerate(opts, 1):
        err(f"  {i}. {o}")
    try:
        raw = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        raw = "Deny"
    if raw.isdigit() and 1 <= int(raw) <= len(opts):
        raw = opts[int(raw) - 1]
    core.answer(config.OWNER, sess.id, ev["id"], raw or (opts[0] if opts else ""))
    return 0


def _wait_vm(quiet=False):
    """Block (printing progress) while the VM is being set up."""
    last = None
    while sandbox.state() in ("installing", "provisioning", "updating"):
        msg = sandbox.status()["message"]
        if msg != last and not quiet:
            err(f"[ark] VM: {msg}")
            last = msg
        time.sleep(1)


def _ensure_vm():
    if sandbox.mode() == sandbox.HOST:
        return
    if sandbox.state() == "absent":
        sandbox.autostart()
    _wait_vm()
    if sandbox.state() != "ready":
        raise SystemExit(sandbox.not_ready_message())


def cmd_run(args):
    _ensure_vm()
    text = " ".join(args.prompt).strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        raise SystemExit("give a prompt: ark run \"what to do\"")
    sess = None
    if args.continue_:
        rows = store.list_sessions(config.OWNER)
        sess = store.get(config.OWNER, rows[0]["id"]) if rows else None
    sess = sess or new_session(args.cwd, args.provider, args.model, args.mode)
    return run_turn(sess, text, interactive=False, quiet=args.quiet)


def cmd_chat(args):
    _ensure_vm()
    sess = new_session(args.cwd, args.provider, args.model, args.mode)
    out(f"Ark-Agent {__version__}  |  {sess.meta.get('provider')}/{sess.meta.get('model')}  |  mode {sess.meta.get('mode')}"
        f"  |  /help for commands, Ctrl-D to leave")
    while True:
        try:
            text = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            out()
            return 0
        if text:
            run_turn(sess, text, interactive=True)


# ---------------------------------------------------------------------------------------------- sessions
def cmd_sessions(args):
    if args.action == "list":
        for r in store.list_sessions(config.OWNER)[:50]:
            out(f"{r['id']}  {time.strftime('%Y-%m-%d %H:%M', time.localtime(r.get('updated') or 0))}  {r.get('title') or '(untitled)'}")
        return 0
    if not args.id:
        raise SystemExit("give a chat id")
    s = store.get(config.OWNER, args.id)
    if not s:
        raise SystemExit("no such chat")
    if args.action == "delete":
        store.delete(config.OWNER, args.id)
        out("deleted")
    else:
        for m in s.messages:
            c = m.get("content")
            out(f"[{m.get('role')}] " + (c if isinstance(c, str) else str(c))[:2000])
    return 0


# --------------------------------------------------------------------------------------------- providers
def cmd_providers(args):
    if args.action == "list":
        d = providers.load().get("default") or ""
        for r in providers.public_table(config.OWNER):
            flag = "ready " if r["usable"] else "      "
            out(f"{flag}{'*' if r['id'] == d else ' '} {r['id']:<14} {r['name']:<22} {r['model']}")
        out("\n* default. Set one up: ark providers set <id> --key <API key> [--model M] [--base URL]")
        return 0
    if args.action == "set":
        fields = {}
        if args.key is not None:
            fields["api_key"] = args.key
        if args.model:
            fields["model"] = args.model
        if args.base:
            fields["base"] = args.base
        if args.id not in {r["id"] for r in providers.public_table(config.OWNER)}:
            fields.update(name=args.name or args.id, kind=args.kind, needs_key=bool(args.key))
        try:
            providers.save_provider(args.id, fields)
        except (ValueError, TypeError) as e:
            raise SystemExit(str(e))
        if not providers.load().get("default") and any(r["id"] == args.id and r["usable"] for r in providers.provider_table(config.OWNER)):
            providers.set_default(args.id)
        out(f"saved '{args.id}'")
        return 0
    if args.action == "default":
        providers.set_default(args.id)
        out(f"default: {args.id}")
        return 0
    if args.action == "remove":
        providers.remove_provider(args.id)
        out("removed")
        return 0
    cfg = providers.config_for(args.id, config.OWNER)
    if not cfg:
        raise SystemExit("add a key (or a base URL) first")
    r = providers.test(cfg)
    out(("works: " if r["ok"] else "failed: ") + (r["message"] or ""))
    return 0 if r["ok"] else 1


# ----------------------------------------------------------------------------------------------------- vm
def cmd_vm(args):
    a = args.action
    if a == "list":
        from . import distros
        for d in distros.CATALOG.values():
            out(f"{d.id:<8} {d.label}")
        out("\nInstall: ark vm install <name>[:release]   (default: " + distros.DEFAULT_DISTRO + ")")
        return 0
    if a == "status":
        st = sandbox.status()
        for k in ("mode", "state", "label", "release", "family", "proot", "proot_version", "arch", "provisioned", "message"):
            out(f"{k:<14} {st.get(k)}")
        if args.long and sandbox.is_installed():
            du = sandbox.disk_usage()
            out(f"{'system size':<14} {du['rootfs'] // 1048576} MB   home {du['home'] // 1048576} MB")
        return 0
    if a == "doctor":
        return cmd_doctor(args)
    if sandbox.mode() == sandbox.HOST:
        raise SystemExit("ARK_SANDBOX=host: there is no VM")
    if a == "install":
        sandbox.install(args.arg[0] if args.arg else None)
        _wait_vm()
        st = sandbox.status()
        out("ready: " + (st["label"] or "") if st["state"] == "ready" else "failed: " + st["message"])
        return 0 if st["state"] == "ready" else 1
    if a == "setup":
        names = args.arg or ["base"]
        ok, text = sandbox.provision(names)
        out(text[-3000:])
        return 0 if ok else 1
    if a == "upgrade":
        r = sandbox.upgrade(wait=True)
        out((r.get("out") or "")[-3000:])
        return 0 if r.get("code") == 0 else 1
    if a == "reset":
        if not args.yes and sys.stdin.isatty():
            if input("Delete the VM's system" + (" AND the agent's home folder" if args.wipe_home else " (home is kept)") + "? [y/N] ").lower() != "y":
                return 1
        sandbox.reset(keep_home=not args.wipe_home)
        out("reset")
        if not args.no_install:
            sandbox.install(args.arg[0] if args.arg else None)
            _wait_vm()
            out("state: " + sandbox.state())
        return 0
    if a == "shell":
        _ensure_vm()
        sp = sandbox.spec(config.OWNER, "", sandbox.start_dir(), tty=True)
        os.chdir(sp.cwd)
        os.execvpe(sp.argv[0], sp.argv, sp.env)
    if a == "exec":
        _ensure_vm()
        if not args.arg:
            raise SystemExit("ark vm exec <command>")
        code, text = sandbox.run(" ".join(args.arg), timeout=args.timeout)
        sys.stdout.write(text)
        return code
    raise SystemExit("unknown vm action")


# --------------------------------------------------------------------------------------------- env, passwd
def cmd_env(args):
    if args.action == "list":
        for k in sorted(vmenv.load()):
            out(k)
    elif args.action == "set":
        value = args.value if args.value is not None else getpass.getpass("value: ")
        try:
            vmenv.set_var(args.name, value)
        except ValueError as e:
            raise SystemExit(str(e))
        out("set " + args.name)
    else:
        out("removed" if vmenv.unset(args.name) else "not set")
    return 0


def cmd_passwd(args):
    if auth.source() == "env":
        out("note: this saved password replaces the ARK_PASSWORD from the environment.")
    pw = args.password or getpass.getpass("new password: ")
    if not args.password and getpass.getpass("again: ") != pw:
        raise SystemExit("they do not match")
    try:
        auth.set_password(pw)
    except ValueError as e:
        raise SystemExit(str(e))
    out("password saved")
    return 0


def cmd_doctor(args):
    bad = 0
    out(f"Ark-Agent {__version__}  python {sys.version.split()[0]}  data {config.DATA_DIR}")
    for name, ok, detail in sandbox.doctor():
        out(f"  [{'ok' if ok else '!!'}] {name}: {detail}")
        bad += 0 if ok else 1
    rows = [r for r in providers.public_table(config.OWNER) if r["usable"]]
    out(f"  [{'ok' if rows else '!!'}] AI provider: " + (", ".join(r["id"] for r in rows) if rows else "none ready (ark providers set <id> --key ...)"))
    out(f"  [{'!!' if auth.insecure() else 'ok'}] password: {auth.source()}" + (" (the default 'ark': change it with `ark passwd`)" if auth.insecure() else ""))
    bad += 1 if auth.insecure() else 0
    try:
        import resource
        out(f"  [ok] this process uses {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB at most (profile: {config.PROFILE})")
    except ImportError:
        pass
    return 1 if bad else 0


# --------------------------------------------------------------------------------------------------- main
def build_parser():
    p = argparse.ArgumentParser(prog="ark", description="Ark-Agent: an AI agent with its own Linux VM.")
    p.add_argument("--version", action="version", version=f"ark-agent {__version__}")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("serve", help="start the web server")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--server", choices=("auto", "builtin"), default="auto")
    s.set_defaults(fn=cmd_serve)

    for name, fn, h in (("run", cmd_run, "one headless turn"), ("chat", cmd_chat, "interactive terminal chat")):
        s = sub.add_parser(name, help=h)
        s.add_argument("-p", "--provider")
        s.add_argument("-m", "--model")
        s.add_argument("--mode", choices=core.MODES, help="plan | ask | edit | auto")
        s.add_argument("--cwd", help="working directory inside the VM")
        if name == "run":
            s.add_argument("-c", "--continue", dest="continue_", action="store_true", help="continue the latest chat")
            s.add_argument("-q", "--quiet", action="store_true", help="only the answer, no tool lines")
            s.add_argument("prompt", nargs="*")
        s.set_defaults(fn=fn)

    s = sub.add_parser("sessions", help="saved chats")
    s.add_argument("action", nargs="?", default="list", choices=("list", "show", "delete"))
    s.add_argument("id", nargs="?")
    s.set_defaults(fn=cmd_sessions)

    s = sub.add_parser("providers", help="AI providers")
    s.add_argument("action", nargs="?", default="list", choices=("list", "set", "default", "remove", "test"))
    s.add_argument("id", nargs="?")
    s.add_argument("--key")
    s.add_argument("--model")
    s.add_argument("--base")
    s.add_argument("--name")
    s.add_argument("--kind", default="openai", choices=("openai", "anthropic"))
    s.set_defaults(fn=cmd_providers)

    s = sub.add_parser("vm", help="the agent's Linux system")
    s.add_argument("action", nargs="?", default="status",
                   choices=("status", "install", "setup", "upgrade", "reset", "shell", "exec", "list", "doctor"))
    s.add_argument("arg", nargs="*")
    s.add_argument("--yes", action="store_true")
    s.add_argument("--wipe-home", action="store_true")
    s.add_argument("--no-install", action="store_true", help="with reset: do not reinstall")
    s.add_argument("--long", action="store_true", help="with status: also measure disk use")
    s.add_argument("--timeout", type=int, default=600)
    s.set_defaults(fn=cmd_vm)

    s = sub.add_parser("env", help="variables for the agent's commands")
    s.add_argument("action", nargs="?", default="list", choices=("list", "set", "unset"))
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?")
    s.set_defaults(fn=cmd_env)

    s = sub.add_parser("passwd", help="set the login password")
    s.add_argument("password", nargs="?")
    s.set_defaults(fn=cmd_passwd)

    s = sub.add_parser("doctor", help="check the installation")
    s.set_defaults(fn=cmd_doctor)
    return p


def main(argv=None):
    p = build_parser()
    args = p.parse_args(argv)
    if not getattr(args, "fn", None):
        p.print_help()
        return 0
    try:
        if args.cmd == "providers" and args.action in ("set", "default", "remove", "test") and not args.id:
            raise SystemExit("give a provider id (see `ark providers`)")
        if args.cmd == "env" and args.action in ("set", "unset") and not args.name:
            raise SystemExit("give a variable name")
        code = args.fn(args)
    except sandbox.SandboxError as e:
        err(f"error: {e}")
        return 1
    return code or 0


if __name__ == "__main__":
    sys.exit(main())
