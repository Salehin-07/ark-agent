/* Settings page: providers, agent options, the VM, environment variables, password, theme. No framework. */
(function () {
  "use strict";
  var root = document.getElementById("root"), toastEl = document.getElementById("toast"), D = null, tT;

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function toast(msg, bad) { toastEl.textContent = msg; toastEl.className = "show" + (bad ? " bad" : ""); clearTimeout(tT); tT = setTimeout(function () { toastEl.className = ""; }, 3600); }
  function api(url, body) {
    var opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(url, opt).then(function (r) {
      if (r.status === 401) { location.href = "/login"; throw new Error("signed out"); }
      return r.json().then(function (j) { if (!r.ok) { var e = new Error(j.message || j.error || ("error " + r.status)); throw e; } return j; });
    });
  }
  function act(btn, p, ok) {
    btn.disabled = true;
    return p.then(function (j) { if (ok) ok(j); return j; }, function (e) { toast(e.message, true); }).then(function (j) { btn.disabled = false; return j; });
  }
  function field(label, input) { var l = el("label", "f"); l.appendChild(el("span", null, label)); l.appendChild(input); return l; }
  function input(type, value, ph) { var i = el("input"); i.type = type; i.value = value == null ? "" : value; if (ph) i.placeholder = ph; i.autocomplete = "off"; i.spellcheck = false; return i; }
  var SECTIONS = [["providers", "AI providers"], ["agent", "Agent"], ["system", "Linux system"], ["env", "Environment"], ["account", "Account"], ["look", "Appearance"], ["about", "About"]];
  function card(key, title, help) { var c = el("section", "card"); c.id = "s-" + key; c.appendChild(el("h2", null, title)); if (help) c.appendChild(el("p", "help", help)); return c; }
  function btn(label, cls, fn) { var b = el("button", "btn " + (cls || ""), label); b.type = "button"; b.addEventListener("click", function () { fn(b); }); return b; }
  function chip(text, cls) { return el("span", "chip " + (cls || ""), text); }

  /* ---------- providers ---------- */
  function providerItem(p) {
    var d = el("details", "item"), s = el("summary");
    var nm = el("div", "nm"); nm.appendChild(el("span", null, p.name)); nm.appendChild(el("small", null, p.model || p.id)); s.appendChild(nm);
    if (D.agent.default === p.id) s.appendChild(chip("default", "info"));
    s.appendChild(chip(p.usable ? "ready" : (p.needs_key && !p.has_key ? "needs key" : "off"), p.usable ? "ok" : "warn"));
    d.appendChild(s);
    var b = el("div", "body");
    if (p.note) b.appendChild(el("p", "help", p.note));
    var key = input("password", "", p.has_key ? "saved (" + p.key_source + "): type to replace" : (p.needs_key ? "paste the API key" : "no key needed"));
    var model = input("text", p.model), base = input("text", p.base);
    var g = el("div", "grid2");
    g.appendChild(field("API key", key)); g.appendChild(field("Model", model));
    if (p.custom || p.id === "ollama" || p.id === "custom") g.appendChild(field("Base URL", base));
    b.appendChild(g);
    var r = el("div", "row");
    r.appendChild(btn("Save", "primary sm", function (x) {
      var body = { id: p.id, model: model.value.trim() };
      if (key.value.trim()) body.api_key = key.value.trim();
      if (p.custom || p.id === "ollama" || p.id === "custom") body.base = base.value.trim();
      act(x, api("/api/settings/agent/save", body), function (j) { D.agent = j; toast(j.message); render(); });
    }));
    r.appendChild(btn("Test", "sm", function (x) { act(x, api("/api/settings/agent/test", { id: p.id }), function (j) { toast(j.message); }); }));
    if (p.usable && D.agent.default !== p.id) r.appendChild(btn("Make default", "sm", function (x) { act(x, api("/api/settings/agent/default", { id: p.id }), function (j) { D.agent = j; toast(j.message); render(); }); }));
    if (p.saved) r.appendChild(btn("Forget", "sm danger", function (x) { if (confirm("Remove the saved settings (and key) of " + p.name + "?")) act(x, api("/api/settings/agent/remove", { id: p.id }), function (j) { D.agent = j; toast(j.message); render(); }); }));
    b.appendChild(r); d.appendChild(b); return d;
  }
  function addCustom() {
    var d = el("details", "item"), s = el("summary"); var cn = el("div", "nm"); cn.appendChild(el("span", null, "Add a custom provider")); s.appendChild(cn); d.appendChild(s);
    var b = el("div", "body"); b.appendChild(el("p", "help", "Any OpenAI-compatible (or Anthropic-style) endpoint: a self-hosted model, a gateway, a new service."));
    var id = input("text", "", "my-llm"), name = input("text", "", "My LLM"), base = input("url", "", "https://host/v1"), model = input("text", "", "model-id"), key = input("password", "", "API key (optional)");
    var kind = el("select"); [["openai", "OpenAI-compatible"], ["anthropic", "Anthropic-style"]].forEach(function (o) { var op = el("option", null, o[1]); op.value = o[0]; kind.appendChild(op); });
    var g = el("div", "grid2"); [["ID", id], ["Name", name], ["Base URL", base], ["Model", model], ["Kind", kind], ["API key", key]].forEach(function (f) { g.appendChild(field(f[0], f[1])); });
    b.appendChild(g);
    b.appendChild(btn("Add provider", "primary sm", function (x) {
      var body = { id: id.value.trim(), name: name.value.trim() || id.value.trim(), kind: kind.value, base: base.value.trim(), model: model.value.trim(), needs_key: !!key.value.trim() };
      if (key.value.trim()) body.api_key = key.value.trim();
      act(x, api("/api/settings/agent/save", body), function (j) { D.agent = j; toast(j.message); render(); });
    }));
    d.appendChild(b); return d;
  }
  function providers() {
    var c = card("providers", "AI providers", "Pick one, paste its key, press Save. Keys are stored on the server (mode 0600) and are never sent back to this page.");
    if (!D.agent.providers.some(function (p) { return p.usable; })) c.appendChild(el("div", "alert warn", "No provider is ready yet. Open one below and add its API key."));
    var l = el("div", "list");
    D.agent.providers.slice().sort(function (a, b) { return (b.usable - a.usable) || a.name.localeCompare(b.name); }).forEach(function (p) { l.appendChild(providerItem(p)); });
    l.appendChild(addCustom()); c.appendChild(l); return c;
  }

  /* ---------- agent options ---------- */
  function options() {
    var o = D.agent.options, c = card("agent", "Agent behaviour", "How much the agent may do on its own and how long it may work.");
    var mode = el("select"); D.agent.modes.forEach(function (m) { var op = el("option", null, m.id + ": " + m.help); op.value = m.id; if (m.id === o.mode) op.selected = true; mode.appendChild(op); });
    var steps = input("number", o.max_steps), timeout = input("number", o.bash_timeout), compact = input("number", o.compact_pct), runs = input("number", o.max_runs);
    var ins = el("textarea"); ins.value = o.instructions || ""; ins.placeholder = "Standing instructions added to every chat (style, language, rules)…";
    var g = el("div", "grid2");
    g.appendChild(field("Default mode", mode)); g.appendChild(field("Max steps per turn", steps)); g.appendChild(field("Command timeout (s)", timeout));
    g.appendChild(field("Compact context at (%)", compact)); g.appendChild(field("Parallel chats", runs)); c.appendChild(g);
    c.appendChild(el("div", null)); var w = field("Standing instructions", ins); w.style.marginTop = "12px"; c.appendChild(w);
    var r = el("div", "row"); r.style.marginTop = "12px";
    r.appendChild(btn("Save", "primary sm", function (x) {
      act(x, api("/api/settings/agent/options", { mode: mode.value, max_steps: steps.value, bash_timeout: timeout.value, compact_pct: compact.value, max_runs: runs.value, instructions: ins.value }),
        function (j) { D.agent = j; toast(j.message); render(); });
    }));
    c.appendChild(r); return c;
  }

  /* ---------- VM ---------- */
  function vm() {
    var v = D.vm, c = card("system", "The agent's Linux system", "The agent works inside its own VM. Its home folder (/root) is kept; installed packages live in the VM.");
    var stCls = v.state === "ready" ? "ok" : (v.state === "failed" ? "bad" : "warn");
    var dl = el("dl", "kv");
    [["State", null], ["System", v.label ? v.label + (v.release ? " " + v.release : "") : "not installed"], ["Mode", v.mode === "host" ? "host (this machine is the sandbox)" : "VM (proot " + (v.proot_version || "?") + ")"], ["CPU", v.arch]].forEach(function (kv) {
      dl.appendChild(el("dt", null, kv[0])); var dd = el("dd"); if (kv[1] === null) { dd.appendChild(chip(v.state, stCls)); if (v.message) dd.appendChild(document.createTextNode(" " + v.message)); } else dd.textContent = kv[1]; dl.appendChild(dd);
    });
    c.appendChild(dl);
    if (v.mode === "host") return c;
    if (v.state === "absent") c.appendChild(btn("Install the system", "primary", function (x) { act(x, api("/api/vm/install", {}), function () { toast("Installing: this takes a few minutes"); poll(); }); }));
    if (v.state === "ready") {
      var ch = el("div", "checks"), boxes = [];
      v.profiles.forEach(function (p) { if (p.id === "base") return; var l = el("label"); var i = el("input"); i.type = "checkbox"; i.value = p.id; l.appendChild(i); l.appendChild(el("span", null, p.id + ": " + p.help)); ch.appendChild(l); boxes.push(i); });
      c.appendChild(el("p", "help", "Install more software (the agent can also install anything itself):")); c.appendChild(ch);
      var r = el("div", "row"); r.style.marginTop = "12px";
      r.appendChild(btn("Install selected", "sm primary", function (x) {
        var names = boxes.filter(function (i) { return i.checked; }).map(function (i) { return i.value; });
        if (!names.length) return toast("Tick something first", true);
        act(x, api("/api/vm/setup", { profiles: names }), function () { toast("Installing…"); poll(); });
      }));
      r.appendChild(btn("Upgrade packages", "sm", function (x) { act(x, api("/api/vm/upgrade", {}), function () { toast("Upgrading…"); poll(); }); }));
      r.appendChild(btn("Reset the system", "sm danger", function (x) {
        if (confirm("Delete the VM's system and install a fresh one? Your files in /root are kept.")) act(x, api("/api/vm/reset", { reinstall: true }), function () { toast("Reinstalling…"); poll(); });
      }));
      c.appendChild(r);
    }
    if (v.state === "failed") c.appendChild(btn("Try again", "primary", function (x) { act(x, api("/api/vm/reset", { reinstall: true }), function () { poll(); }); }));
    return c;
  }
  var pollT;
  function poll() {
    clearTimeout(pollT);
    pollT = setTimeout(function () {
      api("/api/vm").then(function (v) { var was = D.vm.state; D.vm = v; if (v.state !== was || v.message) render(); if (["installing", "provisioning", "updating"].indexOf(v.state) >= 0) poll(); else if (was !== v.state) toast("The system is " + v.state); }).catch(function () {});
    }, 2500);
  }

  /* ---------- environment ---------- */
  function envCard() {
    var c = card("env", "Environment for the agent", "Variables every command can read, for example GITHUB_TOKEN for git push. The agent can see their values: give it only what it needs. Values are write-only here.");
    var l = el("div", "list");
    D.env.forEach(function (n) { var r = el("div", "envrow"); r.appendChild(el("span", "mono", n)); r.appendChild(btn("Remove", "sm danger", function (x) { act(x, api("/api/settings/env", { name: n, unset: true }), function (j) { D.env = j.env; render(); }); })); l.appendChild(r); });
    if (!D.env.length) l.appendChild(el("p", "note", "No variables set."));
    c.appendChild(l);
    var n = input("text", "", "NAME"), v = input("password", "", "value"), g = el("div", "grid2"); g.style.marginTop = "12px";
    g.appendChild(field("Name", n)); g.appendChild(field("Value", v)); c.appendChild(g);
    var r = el("div", "row"); r.style.marginTop = "12px";
    r.appendChild(btn("Set variable", "primary sm", function (x) { act(x, api("/api/settings/env", { name: n.value.trim(), value: v.value }), function (j) { D.env = j.env; toast("saved"); render(); }); }));
    c.appendChild(r); return c;
  }

  /* ---------- account + look ---------- */
  function account() {
    var pw = D.password, c = card("account", "Account", "One password protects this whole site. Changing it signs every other device out.");
    if (pw.insecure) c.appendChild(el("div", "alert bad", "This site still uses the default password (ark). Anyone who finds it can sign in and run commands. Set your own now."));
    else if (pw.source === "env") c.appendChild(el("p", "note", "The current password comes from the ARK_PASSWORD variable. A password saved here replaces it."));
    var cur = input("password", "", pw.insecure ? "ark" : "current password"), nw = input("password", "", pw.min + "+ characters"), again = input("password", "", "repeat the new password");
    cur.autocomplete = "current-password"; nw.autocomplete = "new-password"; again.autocomplete = "new-password";
    var g = el("div", "grid2"); g.style.marginTop = "12px";
    g.appendChild(field("Current password", cur)); g.appendChild(el("div")); g.appendChild(field("New password", nw)); g.appendChild(field("Repeat new password", again)); c.appendChild(g);
    var r = el("div", "row"); r.style.marginTop = "14px";
    r.appendChild(btn("Change password", "primary", function (x) {
      if (nw.value !== again.value) return toast("The two new passwords differ", true);
      act(x, api("/api/settings/password", { current: cur.value, new: nw.value }), function (j) { toast(j.message); cur.value = nw.value = again.value = ""; D.password.insecure = j.insecure; D.password.source = "file"; render(); });
    }));
    c.appendChild(r); return c;
  }
  function look() {
    var c = card("look", "Appearance", "Pick a colour theme. It is remembered in this browser."), s = el("select"); s.setAttribute("aria-label", "Theme");
    D.themes.forEach(function (t) { var o = el("option", null, t); o.value = t; if (t === D.theme) o.selected = true; s.appendChild(o); });
    s.addEventListener("change", function () { document.documentElement.setAttribute("data-theme", s.value); api("/api/settings/theme", { theme: s.value }).catch(function (e) { toast(e.message, true); }); });
    c.appendChild(field("Theme", s));
    return c;
  }
  function about() {
    var c = card("about", "This server"), dl = el("dl", "kv");
    [["Memory profile", D.profile], ["Host platform", D.platform || "self-hosted"], ["Keep-alive ping", D.keepalive ? "on" : "off"], ["Chats", String(D.agent.chats)]].forEach(function (kv) { dl.appendChild(el("dt", null, kv[0])); dl.appendChild(el("dd", null, kv[1])); });
    c.appendChild(dl); return c;
  }

  function banner() {
    var w = document.getElementById("warn");
    if (D.password.insecure) { w.hidden = false; w.textContent = ""; w.appendChild(document.createTextNode("Default password in use. ")); var a = el("a", null, "Change it now"); a.href = "#s-account"; w.appendChild(a); w.appendChild(document.createTextNode(".")); } else w.hidden = true;
  }
  var io;
  function buildNav() {
    var nav = document.getElementById("nav"); nav.textContent = "";
    SECTIONS.forEach(function (sx) { var a = el("a", null, sx[1]); a.href = "#s-" + sx[0]; a.dataset.k = sx[0]; nav.appendChild(a); });
    if (io) io.disconnect();
    if (!("IntersectionObserver" in window)) return;
    io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) nav.querySelectorAll("a").forEach(function (a) { a.setAttribute("aria-current", a.dataset.k === e.target.id.slice(2) ? "true" : "false"); }); });
    }, { rootMargin: "-120px 0px -65% 0px" });
    root.querySelectorAll(".card").forEach(function (c) { io.observe(c); });
  }
  function render() {
    var open = {}; root.querySelectorAll("details[open]").forEach(function (d) { var n = d.querySelector(".nm span"); if (n) open[n.textContent] = 1; });
    root.textContent = "";
    [providers(), options(), vm(), envCard(), account(), look(), about()].forEach(function (c) { root.appendChild(c); });
    root.querySelectorAll("details").forEach(function (d) { var n = d.querySelector(".nm span"); if (n && open[n.textContent]) d.open = true; });
    banner(); buildNav();
  }
  api("/api/settings").then(function (d) { D = d; render(); if (["installing", "provisioning", "updating"].indexOf(d.vm.state) >= 0) poll(); }).catch(function (e) { root.textContent = "Could not load settings: " + e.message; });
})();
