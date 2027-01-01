/* Clip Studio API (Cloudflare Worker, free plan).
 *
 *  /auth/login, /auth/callback   Sign in with GitHub (only ALLOWED_USERS)
 *  /me                           who is signed in
 *  /gh/<path>                    GitHub API for the signed-in owner (start runs, save settings, delete clips)
 *  /accounts                     connected Instagram / YouTube accounts (no tokens shown)
 *  /connect/instagram|youtube    connect an account (official OAuth); callbacks store tokens in KV
 *  /bot/token/<id>               fresh access token for the posting bot (X-Bot-Secret)
 *  /bot/keys                     Gemini keys saved in the app, for the AI agents (X-Bot-Secret)
 *  /bot/live                     AI agents report what they're doing right now (live board, Durable Object)
 *  /live                         the live board for the AI team page (signed in; page asks every few seconds)
 *  /bot/image                    free AI picture from Workers AI (FLUX schnell) for story videos (X-Bot-Secret)
 *  /keys                         keys saved from the app (Gemini, GitHub) — kept on the server, never sent back
 *  /ai                           Ask AI through the saved Gemini keys (rotates on quota)
 *  /status                       what is configured (booleans, ids, callback URLs, users) — never secret values
 *  /users                        who may sign in (added to ALLOWED_USERS, kept in KV)
 *  /create/…, /bot/create/…       Create page: video projects, uploads, planned posts (src/create.js)
 *  (cron, every 10 min)          starts planned posts of the Create page
 *  (cron, hourly at :08)         posting timer: starts post / make-clips / compile on GitHub
 *
 * Full documentation: ARCHITECTURE.md §8 in the repo.
 *
 * Secrets (wrangler secret put): GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, SESSION_SECRET, GH_PAT,
 *   BOT_SECRET, IG_APP_SECRET, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GEMINI_KEYS
 * Vars (wrangler.toml): REPO, APP_URL, ALLOWED_USERS, IG_APP_ID, IG_CONFIG_ID
 */
import { CreateStore, createBot, createDue, createSite } from "./create.js";   // Create page (projects, uploads, planned posts)
export { CreateStore };

const IG_SCOPES = "instagram_business_basic,instagram_business_content_publish,instagram_business_manage_comments";
const YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/youtube.force-ssl";

const enc = new TextEncoder();
const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const b64uStr = s => b64u(enc.encode(s));
const unb64u = s => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0)));

async function hmac(secret, data) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64u(await crypto.subtle.sign("HMAC", key, enc.encode(data)));
}
async function sign(env, payload) {
  const body = b64uStr(JSON.stringify(payload));
  return `${body}.${await hmac(env.SESSION_SECRET, body)}`;
}
async function verify(env, token) {
  if (!token || !token.includes(".")) return null;
  const [body, sig] = token.split(".");
  if (sig !== await hmac(env.SESSION_SECRET, body)) return null;
  const p = JSON.parse(unb64u(body));
  return p.exp && p.exp > Date.now() / 1000 ? p : null;
}

function cors(env, res) {
  const h = new Headers(res.headers);
  h.set("Access-Control-Allow-Origin", new URL(env.APP_URL).origin);
  h.set("Access-Control-Allow-Headers", "Authorization, Content-Type");
  h.set("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS");
  return new Response(res.body, { status: res.status, headers: h });
}
const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });
const redirect = url => Response.redirect(url, 302);

async function session(env, req) {
  const t = (req.headers.get("Authorization") || "").replace(/^Bearer /, "");
  const s = await verify(env, t);
  return s && s.kind === "session" ? s : null;
}

/* ---------- connected accounts (KV) ---------- */
async function listAccounts(env) {
  const out = [];
  const list = await env.TOKENS.list({ prefix: "acct:" });
  for (const k of list.keys) {
    const a = await env.TOKENS.get(k.name, "json");
    if (a) out.push({ id: a.id, platform: a.platform, name: a.name, picture: a.picture || null, connected_at: a.connected_at, expires: a.expires || null, note: a.note || "" });
  }
  return out;
}
async function saveAccount(env, a) { await env.TOKENS.put(`acct:${a.id}`, JSON.stringify(a)); }

/* ---------- who may sign in: ALLOWED_USERS (wrangler.toml) + people added in the app ---------- */
async function allowedUsers(env) {
  const extra = (await env.TOKENS.get("cfg:users", "json")) || [];
  return [...new Set([...String(env.ALLOWED_USERS || "").split(","), ...extra].map(s => s.trim().toLowerCase()).filter(Boolean))];
}

/* ---------- keys saved from the app (KV, never returned) ---------- */
async function geminiKeys(env) {
  const saved = (await env.TOKENS.get("cfg:gemini", "json")) || [];
  const fromEnv = String(env.GEMINI_KEYS || "").split(/[\s,]+/).filter(Boolean);
  return [...new Set([...saved, ...fromEnv])];
}
async function ghToken(env) { return env.GH_PAT || await env.TOKENS.get("cfg:github"); }
async function askGemini(env, body) {
  const keys = await geminiKeys(env);
  if (!keys.length) return json({ error: "No Gemini key saved yet" }, 400);
  const models = (Array.isArray(body.models) && body.models.length) ? body.models : ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"];
  delete body.models;
  for (const model of models)
    for (const key of keys) {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
        { method: "POST", headers: { "content-type": "application/json", "x-goog-api-key": key }, body: JSON.stringify(body) });
      if (r.status === 429 || r.status === 403 || r.status === 400) continue;   // quota / bad key: try the next one
      if (!r.ok) break;                                                          // model problem: try the next model
      const d = await r.json();
      const text = (d.candidates?.[0]?.content?.parts || []).filter(p => !p.thought).map(p => p.text || "").join("");
      if (text) return json({ text, model });
    }
  return json({ error: "All Gemini keys are out of quota or invalid" }, 502);
}

/* ---------- Chat (docs/chat.js): AI that answers about the data and proposes actions ----------
 * The browser runs the tools (it already has the data and does the GitHub saves); this part only
 * calls the model the owner picked in Chat admin, adds his rules, and keeps a daily limit.
 * Settings live in KV cfg:chat (private, instant); the action history in KV cfg:chatlog. */
const CHAT_DEFAULTS = { model: "gemini-3.8-flash", backup: true, rules: "", daily_limit: 300, perms: {} };
const CHAT_MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"];
async function chatSettings(env) { return Object.assign({}, CHAT_DEFAULTS, (await env.TOKENS.get("cfg:chat", "json")) || {}); }
const skopjeDay = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Skopje" }).format(new Date());
async function chatGemini(env, model, body) {
  let last = "no Gemini key";
  for (const key of await geminiKeys(env)) {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
      { method: "POST", headers: { "content-type": "application/json", "x-goog-api-key": key }, body: JSON.stringify(body) });
    if (r.ok) {
      const d = await r.json(), parts = (d.candidates?.[0]?.content?.parts || []).filter(p => !p.thought);
      if (parts.length) return { parts };
      last = "empty answer (" + (d.candidates?.[0]?.finishReason || d.promptFeedback?.blockReason || "?") + ")"; break;
    }
    last = `Gemini ${r.status}: ${(await r.text()).slice(0, 200)}`;
    if (r.status === 429 || r.status === 403 || (r.status === 400 && /api.key/i.test(last))) continue;   // quota / bad key: next key
    break;                                                                                                 // real problem: next model
  }
  return { error: last };
}
async function chatClaude(env, model, sys, contents, decls) {
  if (!env.ANTHROPIC_API_KEY) return { error: "no Claude key on the server" };
  const messages = [];
  for (const c of contents) {
    const role = c.role === "model" ? "assistant" : "user", content = [];
    for (const p of c.parts || []) {
      if (p.text) content.push({ type: "text", text: p.text });
      if (p.functionCall) content.push({ type: "tool_use", id: p.functionCall.id, name: p.functionCall.name, input: p.functionCall.args || {} });
      if (p.functionResponse) content.push({ type: "tool_result", tool_use_id: p.functionResponse.id, content: JSON.stringify(p.functionResponse.response).slice(0, 60000) });
    }
    if (!content.length) continue;
    if (messages.length && messages.at(-1).role === role) messages.at(-1).content.push(...content); else messages.push({ role, content });
  }
  const r = await fetch("https://api.anthropic.com/v1/messages", { method: "POST",
    headers: { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" },
    body: JSON.stringify({ model, max_tokens: 4000, system: sys, messages,
      tools: decls.map(d => ({ name: d.name, description: d.description, input_schema: d.parameters || { type: "object", properties: {} } })) }) });
  if (!r.ok) return { error: `Claude ${r.status}: ${(await r.text()).slice(0, 200)}` };
  const d = await r.json(), parts = [];
  for (const b of d.content || []) {
    if (b.type === "text" && b.text) parts.push({ text: b.text });
    if (b.type === "tool_use") parts.push({ functionCall: { id: b.id, name: b.name, args: b.input || {} } });
  }
  return parts.length ? { parts } : { error: "empty Claude answer" };
}
async function chat(env, b) {
  const cfg = await chatSettings(env), day = skopjeDay(), ck = `chat:n:${day}`;
  const used = Number(await env.TOKENS.get(ck) || 0);
  if (used >= cfg.daily_limit) return json({ error: `Daily chat limit reached (${cfg.daily_limit}). Raise it in Chat admin.` }, 429);
  await env.TOKENS.put(ck, String(used + 1), { expirationTtl: 172800 });
  const decls = Array.isArray(b.tools) ? b.tools : [], contents = Array.isArray(b.contents) ? b.contents.slice(-60) : [];
  const sys = String(b.system || "") + (cfg.rules.trim() ? "\n\nTHE OWNER'S RULES (always follow them):\n" + cfg.rules.trim() : "");
  const isClaude = m => m.startsWith("claude");
  let order = [cfg.model];
  if (cfg.backup) order = isClaude(cfg.model) ? [cfg.model, "gemini-3.8-flash", "gemini-3.6-flash"]
    : [...new Set([cfg.model, ...CHAT_MODELS.filter(m => !isClaude(m))]), "claude-sonnet-5-5"];
  const errors = [];
  for (const model of order) {
    // a tool call written by Claude (backup) has no Gemini signature: Gemini accepts this placeholder
    const gContents = contents.map(c => c.role !== "model" ? c : { ...c, parts: (c.parts || []).map(p =>
      p.functionCall && !p.thoughtSignature ? { ...p, thoughtSignature: "skip_thought_signature_validator" } : p) });
    const r = isClaude(model) ? await chatClaude(env, model, sys, contents, decls)
      : await chatGemini(env, model, { systemInstruction: { parts: [{ text: sys }] }, contents: gContents,
          ...(decls.length ? { tools: [{ functionDeclarations: decls }] } : {}) });
    if (r.parts) return json({ parts: r.parts, model, used: used + 1, limit: cfg.daily_limit });
    errors.push(`${model}: ${r.error}`);
  }
  return json({ error: "No AI answered. " + errors.join(" | ").slice(0, 600) }, 502);
}

async function freshToken(env, id) {
  const a = await env.TOKENS.get(`acct:${id}`, "json");
  if (!a) return null;
  const now = Date.now() / 1000;
  if (a.platform === "instagram") {
    if (a.api) return { token: a.token, user_id: a.user_id, platform: a.platform, name: a.name, api: a.api };
    if (a.expires && a.expires - now < 20 * 86400) {     // long-lived tokens last 60 days: refresh early
      const r = await fetch(`https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token=${a.token}`);
      const d = await r.json();
      if (d.access_token) { a.token = d.access_token; a.expires = now + (d.expires_in || 5184000); await saveAccount(env, a); }
    }
    return { token: a.token, user_id: a.user_id, platform: a.platform, name: a.name };
  }
  if (a.platform === "youtube") {
    if (!a.access || (a.access_exp || 0) - now < 300) {
      const r = await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ client_id: env.GOOGLE_CLIENT_ID, client_secret: env.GOOGLE_CLIENT_SECRET, refresh_token: a.refresh, grant_type: "refresh_token" }) });
      const d = await r.json();
      if (!d.access_token) return { error: d.error_description || d.error || "refresh failed" };
      a.access = d.access_token; a.access_exp = now + (d.expires_in || 3600); await saveAccount(env, a);
    }
    return { token: a.access, channel_id: a.channel_id, platform: a.platform, name: a.name };
  }
  return null;
}

/* ---------- routes ---------- */
async function handle(req, env) {
  const url = new URL(req.url), path = url.pathname;
  const self = `${url.origin}`;

  // --- GitHub login ---
  if (path === "/auth/login") {
    const state = await sign(env, { kind: "state", exp: Date.now() / 1000 + 600 });
    return redirect(`https://github.com/login/oauth/authorize?client_id=${env.GITHUB_CLIENT_ID}&redirect_uri=${encodeURIComponent(self + "/auth/callback")}&scope=read:user&state=${state}`);
  }
  if (path === "/auth/callback") {
    if (!await verify(env, url.searchParams.get("state"))) return new Response("Login expired, try again.", { status: 400 });
    const t = await (await fetch("https://github.com/login/oauth/access_token", { method: "POST", headers: { accept: "application/json", "content-type": "application/json" },
      body: JSON.stringify({ client_id: env.GITHUB_CLIENT_ID, client_secret: env.GITHUB_CLIENT_SECRET, code: url.searchParams.get("code") }) })).json();
    const u = await (await fetch("https://api.github.com/user", { headers: { Authorization: `Bearer ${t.access_token}`, "User-Agent": "clipstudio" } })).json();
    const allowed = await allowedUsers(env);
    if (!u.login || !allowed.includes(u.login.toLowerCase())) return new Response(`Sorry, ${u.login || "this account"} has no access to Clip Studio.`, { status: 403 });
    const s = await sign(env, { kind: "session", user: u.login, avatar: u.avatar_url, exp: Date.now() / 1000 + 30 * 86400 });
    return redirect(`${env.APP_URL}#login=${s}`);
  }

  // --- bot (GitHub Actions) ---
  if (path.startsWith("/bot/")) {
    if (req.headers.get("X-Bot-Secret") !== env.BOT_SECRET) return json({ error: "forbidden" }, 403);
    if (path === "/bot/accounts") return json(await listAccounts(env));
    if (path === "/bot/keys") return json({ gemini: (await env.TOKENS.get("cfg:gemini", "json")) || [] });   // AI agents use the keys saved in the app
    if (path === "/bot/create" || path.startsWith("/bot/create/")) return path.startsWith("/bot/create/site/")
      ? createSite(req, env, "/create/" + path.slice(17), startJob, await ghToken(env)) : createBot(req, env, path);
    if (path === "/bot/image" && req.method === "POST") {      // free AI pictures (Workers AI, FLUX)
      const b = await req.json();
      const model = b.model || "@cf/black-forest-labs/flux-1-schnell";
      try {
        const out = await env.AI.run(model, { prompt: String(b.prompt || "").slice(0, 2000), steps: Math.min(+b.steps || 6, 8),
          ...(b.width ? { width: b.width, height: b.height } : {}), ...(b.seed ? { seed: b.seed } : {}) });
        if (out && out.image) return json({ image: out.image, model });
        return json({ error: "no image returned" }, 502);
      } catch (e) { return json({ error: String(e.message || e) }, 502); }
    }
    if (path === "/bot/live" && req.method === "POST") return liveBoard(env).fetch("https://live/", { method: "POST", body: await req.text() });
    const m = path.match(/^\/bot\/token\/(.+)$/);
    if (m) return json(await freshToken(env, decodeURIComponent(m[1])) || { error: "unknown account" });
    return json({ error: "not found" }, 404);
  }

  // --- OAuth callbacks for connecting accounts (state carries the signed session) ---
  if (path === "/connect/instagram/callback" || path === "/connect/youtube/callback") {
    const st = await verify(env, url.searchParams.get("state"));
    if (!st || st.kind !== "connect") return new Response("Link expired — start again from Clip Studio.", { status: 400 });
    const code = url.searchParams.get("code");
    if (!code) return redirect(`${env.APP_URL}#accounts&error=${encodeURIComponent(url.searchParams.get("error_description") || "cancelled")}`);
    try {
      if (path.includes("instagram") && env.IG_CONFIG_ID) {
        const FB = "https://graph.facebook.com/v23.0";
        const t = await (await fetch(`${FB}/oauth/access_token?` + new URLSearchParams({ client_id: env.IG_APP_ID, client_secret: env.IG_APP_SECRET,
          redirect_uri: self + "/connect/instagram/callback", code }))).json();
        if (!t.access_token) throw new Error(t.error?.message || JSON.stringify(t));
        const list = await (await fetch(`${FB}/me/assigned_instagram_accounts?fields=id,username,profile_picture_url&access_token=${t.access_token}`)).json();
        const accs = list.data || [];
        if (!accs.length) throw new Error(list.error?.message || "No Instagram account was shared. Connect again and tick your Instagram account.");
        for (const ig of accs)
          await saveAccount(env, { id: `ig:${ig.id}`, platform: "instagram", name: "@" + (ig.username || ig.id), picture: ig.profile_picture_url || null,
            user_id: String(ig.id), token: t.access_token, api: FB, connected_at: Date.now() / 1000 });
      } else if (path.includes("instagram")) {
        const short = await (await fetch("https://api.instagram.com/oauth/access_token", { method: "POST",
          body: new URLSearchParams({ client_id: env.IG_APP_ID, client_secret: env.IG_APP_SECRET, grant_type: "authorization_code", redirect_uri: self + "/connect/instagram/callback", code }) })).json();
        if (!short.access_token) throw new Error(short.error_message || JSON.stringify(short));
        const long = await (await fetch(`https://graph.instagram.com/access_token?grant_type=ig_exchange_token&client_secret=${env.IG_APP_SECRET}&access_token=${short.access_token}`)).json();
        const token = long.access_token || short.access_token;
        const me = await (await fetch(`https://graph.instagram.com/me?fields=user_id,username,profile_picture_url&access_token=${token}`)).json();
        const id = `ig:${me.user_id || short.user_id}`;
        await saveAccount(env, { id, platform: "instagram", name: "@" + (me.username || "instagram"), picture: me.profile_picture_url, user_id: String(me.user_id || short.user_id),
          token, expires: Date.now() / 1000 + (long.expires_in || 3600), connected_at: Date.now() / 1000 });
      } else {
        const t = await (await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" },
          body: new URLSearchParams({ client_id: env.GOOGLE_CLIENT_ID, client_secret: env.GOOGLE_CLIENT_SECRET, code, grant_type: "authorization_code", redirect_uri: self + "/connect/youtube/callback" }) })).json();
        if (!t.refresh_token) throw new Error(t.error_description || "no refresh token (remove the app in your Google account and connect again)");
        const ch = await (await fetch("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", { headers: { Authorization: `Bearer ${t.access_token}` } })).json();
        const c = (ch.items || [])[0] || {};
        await saveAccount(env, { id: `yt:${c.id}`, platform: "youtube", name: c.snippet?.title || "YouTube channel", picture: c.snippet?.thumbnails?.default?.url,
          channel_id: c.id, refresh: t.refresh_token, access: t.access_token, access_exp: Date.now() / 1000 + (t.expires_in || 3600), connected_at: Date.now() / 1000,
          note: "Uploads stay private until Google audits the API project" });
      }
      return redirect(`${env.APP_URL}#accounts&connected=1`);
    } catch (e) {
      return redirect(`${env.APP_URL}#accounts&error=${encodeURIComponent(String(e.message || e).slice(0, 200))}`);
    }
  }

  // --- everything below needs a signed-in owner ---
  const s = await session(env, req);
  const connectToken = url.searchParams.get("session");
  if (path === "/connect/instagram" || path === "/connect/youtube") {
    const ss = await verify(env, connectToken);       // opened as a page, so the session comes in the URL
    if (!ss || ss.kind !== "session") return new Response("Please sign in to Clip Studio first.", { status: 401 });
    const state = await sign(env, { kind: "connect", user: ss.user, exp: Date.now() / 1000 + 900 });
    if (path === "/connect/instagram" && env.IG_CONFIG_ID)        // Unified login (Facebook Login for Business)
      return redirect(`https://www.facebook.com/v23.0/dialog/oauth?client_id=${env.IG_APP_ID}&redirect_uri=${encodeURIComponent(self + "/connect/instagram/callback")}&config_id=${env.IG_CONFIG_ID}&response_type=code&state=${state}`);
    if (path === "/connect/instagram")
      return redirect(`https://www.instagram.com/oauth/authorize?enable_fb_login=0&force_authentication=1&client_id=${env.IG_APP_ID}&redirect_uri=${encodeURIComponent(self + "/connect/instagram/callback")}&response_type=code&scope=${IG_SCOPES}&state=${state}`);
    return redirect(`https://accounts.google.com/o/oauth2/v2/auth?client_id=${env.GOOGLE_CLIENT_ID}&redirect_uri=${encodeURIComponent(self + "/connect/youtube/callback")}&response_type=code&scope=${encodeURIComponent(YT_SCOPES)}&access_type=offline&prompt=consent%20select_account&state=${state}`);
  }
  if (!s) return json({ error: "not signed in" }, 401);
  if (path === "/me") return json({ user: s.user, avatar: s.avatar });
  if (path === "/live") return liveBoard(env).fetch("https://live/");
  if (path === "/accounts" && req.method === "GET") return json(await listAccounts(env));
  const del = path.match(/^\/accounts\/(.+)$/);
  if (del && req.method === "DELETE") { await env.TOKENS.delete(`acct:${decodeURIComponent(del[1])}`); return json({ ok: true }); }
  if (path === "/keys" && req.method === "GET") {
    const saved = (await env.TOKENS.get("cfg:gemini", "json")) || [];
    return json({ gemini: (await geminiKeys(env)).length, gemini_saved: saved.length, github: !!(await ghToken(env)) });
  }
  if (path === "/keys" && req.method === "PUT") {
    const b = await req.json();
    if (b.gemini) {
      const saved = (await env.TOKENS.get("cfg:gemini", "json")) || [];
      // Google's key formats change, so ask Google instead of checking how the key looks
      const cand = String(b.gemini).split(/[\s,;]+/).map(k => k.replace(/^["'`]+|["'`]+$/g, "").trim()).filter(k => k.length >= 20);
      const add = [], why = [];
      for (const k of cand) {
        const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models?pageSize=1&key=${encodeURIComponent(k)}`);
        if (r.ok || r.status === 429) add.push(k);          // 429 = valid key, just busy right now
        else why.push(((await r.json().catch(() => ({}))).error || {}).message || `HTTP ${r.status}`);
      }
      if (!add.length) return json({ error: cand.length ? `Google did not accept this key: ${String(why[0]).slice(0, 140)}` : "Paste the whole key from aistudio.google.com/apikey" }, 400);
      await env.TOKENS.put("cfg:gemini", JSON.stringify([...new Set([...saved, ...add])]));
    }
    if (b.clear_gemini) await env.TOKENS.delete("cfg:gemini");
    if (b.github) await env.TOKENS.put("cfg:github", String(b.github).trim());
    return json({ ok: true });
  }
  if (path === "/status") {                         // what the API has set up (never the values)
    const saved = (await env.TOKENS.get("cfg:gemini", "json")) || [];
    const has = k => !!env[k];
    return json({
      github_login: has("GITHUB_CLIENT_ID") && has("GITHUB_CLIENT_SECRET"), github_token: !!(await ghToken(env)),
      github_token_from: env.GH_PAT ? "secret CS_GH_PAT" : (await env.TOKENS.get("cfg:github")) ? "saved in the app" : null,
      session_secret: has("SESSION_SECRET"), bot_secret: has("BOT_SECRET"),
      instagram_app: has("IG_APP_ID") && has("IG_APP_SECRET"), instagram_mode: env.IG_CONFIG_ID ? "Unified login (Facebook Login for Business)" : "Instagram login",
      ig_app_id: env.IG_APP_ID || null, ig_config_id: env.IG_CONFIG_ID || null,
      google_app: has("GOOGLE_CLIENT_ID") && has("GOOGLE_CLIENT_SECRET"),
      gemini_keys: (await geminiKeys(env)).length, gemini_saved_in_app: saved.length, gemini_from_github: String(env.GEMINI_KEYS || "").split(/[\s,]+/).filter(Boolean).length,
      users: await allowedUsers(env), users_fixed: String(env.ALLOWED_USERS || "").split(",").map(s => s.trim()).filter(Boolean),
      timer: await env.TOKENS.get("cfg:timer", "json"),   // last hourly start: time + result per job
      repo: env.REPO, app_url: env.APP_URL, accounts: (await listAccounts(env)).length,
      callbacks: { github: self + "/auth/callback", instagram: self + "/connect/instagram/callback", youtube: self + "/connect/youtube/callback" },
    });
  }
  if (path === "/users" && req.method === "PUT") {   // add / remove people who may sign in
    const b = await req.json();
    const list = [...new Set((b.users || []).map(u => String(u).trim().toLowerCase()).filter(u => /^[a-z0-9-]+$/.test(u)))];
    if (!list.includes(s.user.toLowerCase()) && !String(env.ALLOWED_USERS).toLowerCase().split(",").includes(s.user.toLowerCase()))
      return json({ error: "You can't remove yourself" }, 400);
    await env.TOKENS.put("cfg:users", JSON.stringify(list));
    return json({ ok: true, users: await allowedUsers(env) });
  }
  if (path === "/ai" && req.method === "POST") return askGemini(env, await req.json());
  if (path === "/chat" && req.method === "POST") return chat(env, await req.json());
  if (path === "/chat/settings" && req.method === "GET")
    return json({ ...(await chatSettings(env)), models: CHAT_MODELS, claude: !!env.ANTHROPIC_API_KEY, used: Number(await env.TOKENS.get(`chat:n:${skopjeDay()}`) || 0) });
  if (path === "/chat/settings" && req.method === "PUT") {
    const b = await req.json(), cur = await chatSettings(env);
    if (b.model !== undefined && CHAT_MODELS.includes(b.model)) cur.model = b.model;
    if (b.backup !== undefined) cur.backup = !!b.backup;
    if (b.rules !== undefined) cur.rules = String(b.rules).slice(0, 4000);
    if (b.daily_limit !== undefined) cur.daily_limit = Math.max(10, Math.min(700, Number(b.daily_limit) || 300));
    if (b.perms && typeof b.perms === "object")
      for (const [k, v] of Object.entries(b.perms)) if (/^[a-z_]+$/.test(k) && ["auto", "confirm", "off"].includes(v)) cur.perms[k] = v;
    await env.TOKENS.put("cfg:chat", JSON.stringify(cur));
    return json({ ok: true, ...cur });
  }
  if (path === "/chat/log" && req.method === "GET") return json((await env.TOKENS.get("cfg:chatlog", "json")) || []);
  if (path === "/chat/log" && req.method === "POST") {      // one line per action the chat ran (or you cancelled)
    const b = await req.json(), list = (await env.TOKENS.get("cfg:chatlog", "json")) || [];
    list.push({ at: Math.floor(Date.now() / 1000), user: s.user, action: String(b.action || "").slice(0, 40),
      what: String(b.what || "").slice(0, 300), result: String(b.result || "").slice(0, 300) });
    await env.TOKENS.put("cfg:chatlog", JSON.stringify(list.slice(-150)));
    return json({ ok: true });
  }
  if (path === "/create" || path.startsWith("/create/")) return createSite(req, env, path, startJob, await ghToken(env));
  if (path.startsWith("/gh/")) {
    const ghPath = path.slice(4) + url.search;
    if (!ghPath.startsWith(`repos/${env.REPO}/`)) return json({ error: "only this repo" }, 403);
    const r = await fetch(`https://api.github.com/${ghPath}`, { method: req.method,
      headers: { Authorization: `Bearer ${await ghToken(env)}`, Accept: req.headers.get("Accept") || "application/vnd.github+json", "User-Agent": "clipstudio", "content-type": "application/json" },
      body: ["GET", "HEAD"].includes(req.method) ? undefined : await req.text() });
    return new Response(r.body, { status: r.status, headers: { "content-type": r.headers.get("content-type") || "application/json" } });
  }
  return json({ error: "not found" }, 404);
}

/* ---------- live board for the AI team page ----------
 * One Durable Object keeps what every agent is doing right now plus the last 80 feed lines.
 * Unlike KV it is instant everywhere and has no 1,000-writes-a-day limit (free plan: SQLite storage). */
const liveBoard = env => env.LIVE.get(env.LIVE.idFromName("agents"));
const LIVE_KEYS = ["state", "task", "job", "step", "pct", "summary", "engine"];
export class LiveBoard {
  constructor(ctx) { this.ctx = ctx; }
  async fetch(req) {
    const board = (await this.ctx.storage.get("board")) || { agents: {}, feed: [], updated: 0 };
    if (req.method !== "POST") return json(board);
    let b;
    try { b = await req.json(); } catch { return json({ error: "bad json" }, 400); }
    const id = String(b.agent || "").slice(0, 40), t = Math.floor(Date.now() / 1000);
    if (!/^[a-z0-9_]+$/.test(id)) return json({ error: "agent?" }, 400);
    const a = board.agents[id] || {};
    for (const k of LIVE_KEYS) if (b[k] !== undefined) a[k] = typeof b[k] === "string" ? b[k].slice(0, 300) : b[k];
    if (b.state === "working" && a.state_was !== "working") { a.started_at = t; a.pct = b.pct ?? 0; }
    if (b.state && b.state !== "working") { a.finished_at = t; a.step = ""; a.pct = b.state === "done" ? 100 : a.pct; }
    a.state_was = a.state; a.seen = t; board.agents[id] = a;
    if (b.line) board.feed = [...board.feed, { at: t, agent: id, kind: String(b.kind || "info").slice(0, 10), text: String(b.line).slice(0, 300) }].slice(-80);
    board.updated = t;
    await this.ctx.storage.put("board", board);
    return json({ ok: true });
  }
}

/* ---------- posting timer (GitHub often skips its own schedules) ----------
 * Runs every hour at :08 and starts the jobs that may be due. The jobs check their own
 * posting times, so an extra start is harmless. Hours are Skopje time (summer time included). */
const TIMER_CRON = "8 * * * *";           // must match wrangler.toml
const CREATE_CRON = "*/10 * * * *";       // planned posts of the Create page
function jobsFor(date) {
  const h = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Skopje", hour: "2-digit", hourCycle: "h23" }).format(date));
  const sunday = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Skopje", weekday: "short" }).format(date) === "Sun";
  // cartoon dubs at 10:08, after the free Gemini quota resets (~09:00); GitHub's own cron for them never fired (27 Dec)
  if (h >= 9 && h <= 12 && date.getUTCMinutes() < 30) return [...(h === 12 ? ["post.yml"] : []), ...(h === 10 ? ["dubs.yml"] : []), ...(h === 11 ? ["komentar.yml"] : []), "agents.yml", "investigator.yml"];   // AI agent team (morning)
  if (h > 1 && h < 12) return [];                // nothing is posted 02:00-11:59
  return ["post.yml", "investigator.yml", ...(h % 2 ? ["make-clips.yml"] : []), ...(h >= 21 ? ["compile.yml"] : []),
          ...(sunday && h === 19 ? ["dubs.yml?mode=weekly"] : []),
          ...([14, 17, 20].includes(h) ? ["komentar.yml"] : []),
          ...(h === 0 ? ["stories.yml"] : [])];   // overnight stories with Kaggle moving shots (28 Dec)   // Instagram commentator versions (27 Dec)   // Sunday: the week's cartoons as one video
}
async function startJob(env, token, job) {
  const [file, query] = job.split("?"), inputs = Object.fromEntries(new URLSearchParams(query || ""));
  let last = "";
  for (let i = 0; i < 2; i++) {
    try {
      const r = await fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/${file}/dispatches`, { method: "POST",
        headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "User-Agent": "clipstudio", "content-type": "application/json" },
        body: JSON.stringify(Object.keys(inputs).length ? { ref: "main", inputs } : { ref: "main" }) });
      if (r.ok) return "started";
      last = `GitHub ${r.status}: ${(await r.text()).slice(0, 150)}`;
      if (r.status < 500) break;                 // wrong token etc.: trying again won't help
    } catch (e) { last = String(e.message || e); }
  }
  return last;
}
async function runTimer(env, date) {
  const files = jobsFor(date);
  if (!files.length) return;
  const token = await ghToken(env), jobs = {};
  for (const f of files) jobs[f] = token ? await startJob(env, token, f) : "no GitHub token";
  await env.TOKENS.put("cfg:timer", JSON.stringify({ at: date.toISOString(), jobs }));
  const bad = Object.entries(jobs).filter(([, v]) => v !== "started");
  if (bad.length) throw new Error("timer: " + bad.map(([f, v]) => `${f}: ${v}`).join(" | "));   // shows as a failed cron in Cloudflare
}

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return cors(env, new Response(null, { status: 204 }));
    try { return cors(env, await handle(req, env)); }
    catch (e) { return cors(env, json({ error: String(e.message || e) }, 500)); }
  },
  async scheduled(event, env) {
    if (event.cron === CREATE_CRON) return createDue(env, startJob, await ghToken(env), new Date(event.scheduledTime));
    if (event.cron === TIMER_CRON) return runTimer(env, new Date(event.scheduledTime));
    for (const a of await listAccounts(env)) if (a.platform === "instagram") await freshToken(env, a.id);   // keep Instagram tokens alive
  },
};
