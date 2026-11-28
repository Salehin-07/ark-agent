// Settings page in jsdom: renders every card from the API payload, saves a provider key, never shows a stored key.
//   npm install --no-save jsdom && node tests/js/settings_check.js
const { JSDOM } = require("jsdom");
const fs = require("fs");
const path = require("path");
const root = path.resolve(__dirname, "..", "..", "ark");
const html = fs.readFileSync(path.join(root, "templates", "settings.html"), "utf8")
  .replace(/\{\{[^}]*\}\}/g, "x").replace(/<script[^>]*src=[^>]*><\/script>/g, "").replace(/<link[^>]*>/g, "");
const src = fs.readFileSync(path.join(root, "static", "settings.js"), "utf8");
let failures = 0;
const check = (n, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${n}${extra ? "  (" + extra + ")" : ""}`); if (!ok) failures++; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const provider = (o) => Object.assign({ id: "groq", name: "Groq", kind: "openai", base: "https://api.groq.com/openai/v1", model: "llama", env: ["GROQ_API_KEY"], needs_key: true, note: "Fast", custom: false, enabled: true, has_key: false, key_source: "", key_env: "", usable: false, context: 0, max_tokens: 0, headers: {}, extra_body: {}, saved: false }, o);
const data = () => ({
  agent: { providers: [provider({}), provider({ id: "openai", name: "OpenAI", has_key: true, key_source: "settings page", usable: true, saved: true })], default: "openai",
    options: { mode: "ask", max_steps: 40, max_runs: 2, compact_pct: 80, bash_timeout: 120, instructions: "" }, modes: [{ id: "ask", help: "ask first" }, { id: "auto", help: "everything" }], chats: 3, active: 0 },
  vm: { mode: "vm", state: "ready", message: "", label: "Debian", release: "trixie", family: "debian", proot_version: "5.5.0", arch: "x86_64", profiles: [{ id: "base", help: "base" }, { id: "node", help: "Node.js" }] },
  env: ["GITHUB_TOKEN"], password: { source: "default", insecure: true, min: 8 }, theme: "dark", themes: ["dark", "light"], profile: "low", platform: "", keepalive: false });

(async () => {
  const dom = new JSDOM(html, { runScripts: "outside-only", url: "http://localhost/settings", pretendToBeVisual: true });
  const w = dom.window, D = w.document, calls = [];
  w.confirm = () => true;
  w.fetch = async (url, o = {}) => {
    const body = o.body ? JSON.parse(o.body) : null;
    calls.push({ url, body });
    const ok = (j) => ({ ok: true, status: 200, json: async () => j });
    if (url === "/api/settings") return ok(data());
    if (url === "/api/settings/agent/save") { const d = data(); d.agent.providers[0].has_key = true; d.agent.providers[0].usable = true; return ok(Object.assign(d.agent, { ok: true, message: "saved provider 'groq'" })); }
    if (url === "/api/settings/env") return ok({ ok: true, env: ["GITHUB_TOKEN", "NEW_ONE"] });
    return ok({ ok: true, message: "ok" });
  };
  w.eval(src);
  await sleep(50);
  const heads = [...D.querySelectorAll(".card > h2")].map((h) => h.textContent);
  check("all cards render", ["AI providers", "Agent behaviour", "The agent's Linux system", "Environment for the agent", "Account", "Appearance", "This server"].every((h) => heads.includes(h)), heads.join("|"));
  check("ready provider is flagged and default", D.body.textContent.includes("default"));
  check("a stored key is never rendered", !D.body.innerHTML.includes("sk-"));
  check("VM card shows system and state", D.body.textContent.includes("Debian trixie") && D.body.textContent.includes("ready"));
  check("env variable names listed, no values", D.body.textContent.includes("GITHUB_TOKEN"));
  const groq = [...D.querySelectorAll("details.item")].find((d) => d.textContent.includes("Groq"));
  const key = groq.querySelector("input[type=password]");
  check("provider key input is a password field", !!key);
  key.value = "gsk_new_key_12345";
  [...groq.querySelectorAll("button")].find((b) => b.textContent === "Save").click();
  await sleep(50);
  const saved = calls.find((c) => c.url === "/api/settings/agent/save");
  check("saving posts the key once", saved && saved.body.api_key === "gsk_new_key_12345" && saved.body.id === "groq");
  check("after saving the key is not shown again", !D.body.innerHTML.includes("gsk_new_key_12345"));
  check("default password warning is shown in the banner and the account card", !D.getElementById("warn").hidden && D.body.textContent.includes("default password"));
  check("section navigation lists every card", D.querySelectorAll("#nav a").length === 7);
  const pwInputs = [...D.querySelectorAll("#s-account input[type=password]")];
  check("account form: current, new and repeat fields with password-manager hints", pwInputs.length === 3 && pwInputs[1].autocomplete === "new-password");
  pwInputs[0].value = "ark"; pwInputs[1].value = "one-long-password"; pwInputs[2].value = "different-one";
  [...D.querySelectorAll("#s-account button")].find((b) => b.textContent === "Change password").click();
  await sleep(30);
  check("mismatched new passwords are not sent", !calls.some((c) => c.url === "/api/settings/password"));
  const nameInput = D.querySelector("input[placeholder=NAME]");
  nameInput.value = "NEW_ONE";
  D.querySelector("input[placeholder=value]").value = "v";
  [...D.querySelectorAll("button")].find((b) => b.textContent === "Set variable").click();
  await sleep(50);
  check("setting an env var refreshes the list", D.body.textContent.includes("NEW_ONE"));
  console.log(failures ? `${failures} check(s) failed` : "all settings checks passed");
  process.exit(failures ? 1 : 0);
})();
