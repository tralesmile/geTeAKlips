/* Create page storage (Clip Studio → Create).
 *
 * One Durable Object keeps every video project: private, instant on every device, and one writer at a time, so
 * the website (your answers, your posting plan) and the bot (its results) can never overwrite each other.
 * The preview videos themselves are files on the public `create` GitHub release.
 *
 * Website (signed in):
 *   GET  /create                          {projects, styles, prefs}
 *   GET  /create/p/<id>                   one project
 *   PUT  /create/p/<id>                   {start?, draft?, name?, brief?} your side of a project (creates it; brief only from a saved style)
 *   POST /create/p/<id>/run               {step, data} start a job for it (create.yml)
 *   POST /create/p/<id>/posts             {items:[{clip,v,target,at,title,caption}]} post now or plan
 *   DELETE /create/p/<id>/posts/<key>     take a planned post back
 *   DELETE /create/p/<id>                 delete the project and its files
 *   PUT  /create/styles                   {styles}
 *   POST /create/upload/<file name>       video file from the phone (≤ 95 MB per part)
 * Bot (X-Bot-Secret): GET /bot/create, GET /bot/create/<id>, POST /bot/create/<id> {set, clip, post, claim},
 *   POST /bot/create {prefs}; /bot/create/site/… = the website routes for the bot (create-test.yml)
 */
const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });
const T = () => Math.floor(Date.now() / 1000);
const ID = /^[a-z0-9]{6,20}$/;
const STEPS = { start: 25, script: 20, make: 100, change: 60, render: 90, post: 60 };   // minutes until a silent job counts as lost
const MAX_PROJECTS = 80;
const TAG = "create";

export class CreateStore {
  constructor(ctx) { this.s = ctx.storage; }
  async fetch(req) {
    const url = new URL(req.url), path = url.pathname, m = req.method;
    const body = m === "GET" || m === "DELETE" ? null : await req.json().catch(() => ({}));
    const id = path.split("/")[2] || "";
    if (path === "/all") return json({ projects: await this.list(), styles: (await this.s.get("styles")) || [], prefs: (await this.s.get("prefs")) || {} });
    if (path === "/styles") { const st = (body.styles || []).slice(-40); await this.s.put("styles", st); return json({ ok: true, styles: st }); }
    if (path === "/prefs") { const p = Object.assign((await this.s.get("prefs")) || {}, body.prefs || {}); await this.s.put("prefs", p); return json({ ok: true }); }
    if (path === "/due") return json(await this.due(+url.searchParams.get("at") || T()));
    if (!ID.test(id)) return json({ error: "bad project" }, 400);
    const key = "p:" + id, p = await this.s.get(key), save = async x => { x.updated = T(); await this.s.put(key, x); return json(x); };
    if (path.startsWith("/p/")) {                                             // website
      const sub = path.split("/")[3] || "";
      if (m === "GET") return p ? json(this.fresh(p)) : json({ error: "This video project doesn't exist any more" }, 404);
      if (m === "DELETE" && !sub) { await this.s.delete(key); return json({ ok: true, files: true }); }
      if (m === "PUT") {
        const x = p || { id, at: T(), name: "New video", clips: [], posts: [] };
        if (!p && (await this.s.list({ prefix: "p:" })).size >= MAX_PROJECTS) return json({ error: `You have ${MAX_PROJECTS} projects. Delete an old one first.` }, 409);
        for (const k of ["start", "draft"]) if (body[k] !== undefined) x[k] = body[k];
        if (body.brief && !x.brief) x.brief = body.brief;                      // a new video from a saved style
        if (body.name) x.name = String(body.name).slice(0, 80);
        return save(x);
      }
      if (!p) return json({ error: "This video project doesn't exist any more" }, 404);
      if (sub === "run") {
        if (!STEPS[body.step] || body.step === "post") return json({ error: "unknown step" }, 400);
        if (this.fresh(p).busy) return json({ error: "Still working on the last step. One moment." }, 409);
        p.job = { step: body.step, data: body.data || {}, at: T() };
        p.busy = { step: body.step, since: T(), text: "Starting (about a minute)", pct: 2 }; p.error = null;
        return save(p);
      }
      if (sub === "posts" && m === "POST") {
        const add = [];
        for (const i of (body.items || []).slice(0, 20)) {
          const clip = (p.clips || []).find(c => c.n === +i.clip), v = clip && (clip.versions || []).find(x => x.v === +i.v);
          if (!v || !/^[a-z0-9_-]+\/(tiktok|instagram|youtube)$/i.test(String(i.target))) return json({ error: "That video or account isn't available" }, 400);
          const same = (p.posts || []).find(x => x.clip === clip.n && x.target === i.target && ["planned", "posting", "posted"].includes(x.status));
          if (same) return json({ error: same.status === "posted" ? "This clip is already posted on that account" : "This clip is already planned for that account" }, 409);
          const at = Math.max(T(), Math.floor(+i.at || T()));
          if (at > T() + 30 * 86400) return json({ error: "Plan at most 30 days ahead" }, 400);
          add.push({ key: `${clip.n}-${v.v}-${String(i.target).replace("/", "_")}-${at}`, clip: clip.n, v: v.v, target: i.target, at, status: "planned",
            title: String(i.title || "").slice(0, 200), caption: String(i.caption || "").slice(0, 2000), added: T() });
        }
        p.posts = [...(p.posts || []), ...add];
        await save(p);
        return json({ project: p, now: add.some(x => x.at <= T() + 60) });
      }
      if (sub === "posts" && m === "DELETE") {
        const k = decodeURIComponent(path.split("/")[4] || ""), x = (p.posts || []).find(q => q.key === k);
        if (!x) return json({ error: "Not found" }, 404);
        if (x.status === "posting" || x.status === "posted") return json({ error: "Too late, it is already going out" }, 409);
        p.posts = p.posts.filter(q => q.key !== k);
        return save(p);
      }
      return json({ error: "not found" }, 404);
    }
    if (path.startsWith("/b/")) {                                             // bot
      if (!p) return json({ error: "gone" }, 404);
      if (m === "GET") return json(p);
      if (body.job_at && (!p.job || p.job.at !== body.job_at)) return json({ error: "older job" }, 409);   // a newer job owns the project
      if (body.claim) {                                                       // exactly one run may post it
        const x = (p.posts || []).find(q => q.key === body.claim);
        if (!x || x.status !== "planned") return json({ ok: false });
        x.status = "posting"; x.started = T(); await save(p); return json({ ok: true, post: x });
      }
      for (const [k, v] of Object.entries(body.set || {})) if (!["id", "at", "draft", "posts", "job"].includes(k)) { if (v === null) delete p[k]; else p[k] = v; }
      if (body.clip) {
        const i = (p.clips ||= []).findIndex(c => c.n === body.clip.n);
        if (i < 0) p.clips.push(body.clip); else Object.assign(p.clips[i], body.clip);
        p.clips.sort((a, b) => a.n - b.n);
      }
      if (body.post) { const x = (p.posts || []).find(q => q.key === body.post.key); if (x) Object.assign(x, body.post); }
      return save(p);
    }
    return json({ error: "not found" }, 404);
  }
  fresh(p) {                          // a job that stopped without a word must not block the project forever
    if (p.busy && T() - p.busy.since > (STEPS[p.busy.step] || 60) * 60) { p.busy = null; p.error = { text: "The last step stopped without an answer. Press Try again.", at: T() }; }
    return p;
  }
  async list() {
    const out = [];
    for (const [, p] of await this.s.list({ prefix: "p:" })) {
      this.fresh(p);
      const last = (p.clips || []).map(c => (c.versions || []).at(-1)).filter(Boolean)[0] || {};
      out.push({ id: p.id, name: p.name, at: p.at, updated: p.updated, busy: p.busy || null, error: !!p.error, clips: (p.clips || []).length,
        thumb: last.thumb || null, script: !!p.script, link: p.start?.url || "", screen: p.draft?.screen || "",
        posts: (p.posts || []).map(x => ({ key: x.key, target: x.target, at: x.at, status: x.status, link: x.link })) });
    }
    return out.sort((a, b) => b.updated - a.updated);
  }
  async due(at) {                     // projects with a planned post whose time has come (each asked for once per 20 min)
    const out = [];
    for (const [key, p] of await this.s.list({ prefix: "p:" })) {
      const x = (p.posts || []).filter(q => q.status === "planned" && q.at <= at + 30 && !(q.sent > at - 1200));
      if (x.length) { for (const q of x) q.sent = at; await this.s.put(key, p); out.push(p.id); }
    }
    return out;
  }
}

const store = env => env.CREATE.get(env.CREATE.idFromName("projects"));
const call = (env, path, method = "GET", body) => store(env).fetch("https://create" + path, { method, ...(body === undefined ? {} : { body: typeof body === "string" ? body : JSON.stringify(body) }) });

/* bot routes; the caller has checked X-Bot-Secret */
export async function createBot(req, env, path) {
  const id = path.split("/")[3] || "";
  if (!id) return req.method === "POST" ? call(env, "/prefs", "POST", await req.text()) : call(env, "/all");
  return call(env, `/b/${id}`, req.method, req.method === "POST" ? await req.text() : undefined);
}

/* start planned posts (Cloudflare timer, every 10 minutes) */
export async function createDue(env, startJob, token, date) {
  const ids = await (await call(env, `/due?at=${Math.floor(date.getTime() / 1000)}`)).json(), bad = [];
  for (const id of ids) { const r = await startJob(env, token, `create.yml?project=${id}&step=post`); if (r !== "started") bad.push(`${id}: ${r}`); }
  if (bad.length) throw new Error("create posts: " + bad.join(" | "));
}

const gh = (env, token, path, opts = {}) => fetch(path.startsWith("http") ? path : `https://api.github.com/repos/${env.REPO}/${path}`, Object.assign({}, opts,
  { headers: Object.assign({ Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "User-Agent": "clipstudio" }, opts.headers || {}) }));

async function release(env, token) {
  const r = await gh(env, token, `releases/tags/${TAG}`);
  if (r.ok) return r.json();
  const n = await gh(env, token, "releases", { method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ tag_name: TAG, name: "Create page files", body: "Previews and uploads of the Create page in Clip Studio. Deleted after about 3 weeks.", prerelease: true }) });
  if (!n.ok) throw new Error(`GitHub ${n.status}: can't make the storage`);
  return n.json();
}

/* website routes; the caller has checked the session */
export async function createSite(req, env, path, startJob, token) {
  const parts = path.split("/"), m = req.method;                               // "", "create", ...
  if (path === "/create") return call(env, "/all");
  if (path === "/create/styles" && m === "PUT") return call(env, "/styles", "PUT", await req.text());
  if (parts[2] === "upload" && m === "POST") {
    const name = decodeURIComponent(parts[3] || ""), size = Number(req.headers.get("content-length") || 0);
    if (!/^cr_[a-z0-9]{6,20}_(ref|src)[0-9a-z]*(\.part\d\d)?\.(mp4|mov|webm|mkv|m4v)$/.test(name)) return json({ error: "file name" }, 400);
    if (!size || size > 99e6) return json({ error: "This piece is too big" }, 413);
    const rel = await release(env, token), { readable, writable } = new FixedLengthStream(size);
    const pipe = req.body.pipeTo(writable);
    const r = await gh(env, token, `https://uploads.github.com/repos/${env.REPO}/releases/${rel.id}/assets?name=${encodeURIComponent(name)}`,
      { method: "POST", body: readable, headers: { "content-type": "video/mp4", "content-length": String(size) } });
    await pipe.catch(() => {});
    if (!r.ok) return json({ error: `Upload failed (GitHub ${r.status})` }, 502);
    return json({ ok: true, name });
  }
  if (parts[2] === "p" && ID.test(parts[3] || "")) {
    const id = parts[3], sub = parts.slice(4).join("/");
    const r = await call(env, `/p/${id}${sub ? "/" + sub : ""}`, m, m === "GET" || m === "DELETE" ? undefined : await req.text());
    if (!r.ok) return r;
    const d = await r.json();
    if (sub === "run" && m === "POST") {
      const heavy = d.job.step === "render" && d.job.data?.make === "dub" ? "&dub=1" : "";
      const s = await startJob(env, token, `create.yml?project=${id}&step=${d.job.step}${heavy}`);
      if (s !== "started") { await call(env, `/b/${id}`, "POST", { set: { busy: null, error: { text: `The job could not start (${s})`, at: T() } } }); return json({ error: `The job could not start: ${s}` }, 502); }
    }
    if (sub === "posts" && m === "POST") {
      if (d.now) { const s = await startJob(env, token, `create.yml?project=${id}&step=post`); if (s !== "started") return json({ ...d.project, warning: "Saved. It goes out within 10 minutes." }); }
      return json(d.project);
    }
    if (m === "DELETE" && !sub) {                                              // its files too
      let left = 0;
      for (let page = 1; page < 4; page++) {
        const rel = await gh(env, token, `releases/tags/${TAG}`); if (!rel.ok) break;
        const as = await (await gh(env, token, `releases/${(await rel.json()).id}/assets?per_page=100&page=${page}`)).json();
        if (!Array.isArray(as)) break;
        for (const a of as.filter(a => a.name.startsWith(`cr_${id}_`))) { if (left++ > 35) break; await gh(env, token, `releases/assets/${a.id}`, { method: "DELETE" }); }
        if (as.length < 100) break;
      }
    }
    return json(d);
  }
  return json({ error: "not found" }, 404);
}
