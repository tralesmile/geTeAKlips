/* Clip Studio — manage the clipping bot (github.com/tralesmile/geTeAKlips) from the web.
   No server: reads the repo's data files, writes studio.json and starts workflows
   through the GitHub API with your own token (kept only in this browser). */
const REPO = "tralesmile/geTeAKlips", BRANCH = "main", TZ = "Europe/Skopje";
const PLAT = { tiktok: ["TT", "tt"], instagram: ["IG", "ig"], youtube: ["YT", "yt"] };
const COLORS = ["#9aa8ff", "#43d19e", "#ff8fd6", "#ffbe5c", "#5cc8ff", "#c79bff", "#ff8a6b", "#8ad1c2", "#b8c0d4"];
const S = { token: localStorage.getItem("cs_token") || "", session: localStorage.getItem("cs_session") || "", apiUrl: "", data: null, assets: null, studioSha: null };

/* ---------- helpers ---------- */
const $ = (sel, el = document) => el.querySelector(sel);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = n => n >= 10000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1) + "K" : n >= 1000 ? (n / 1000).toFixed(1) + "K" : String(n || 0);
const now = () => Date.now() / 1000;
function toast(msg, ms = 2600) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), ms);
}
function localParts(ts) {
  const f = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
  const p = Object.fromEntries(f.formatToParts(new Date(ts * 1000)).map(x => [x.type, x.value]));
  return { day: `${p.year}-${p.month}-${p.day}`, hm: `${p.hour === "24" ? "00" : p.hour}:${p.minute}`, dm: `${p.day}.${p.month}.` };
}
const ago = ts => { const m = (now() - ts) / 60; return m < 60 ? `${m | 0} min ago` : m < 1440 ? `${(m / 60) | 0} h ago` : `${(m / 1440) | 0} d ago`; };

async function api(path, opts = {}) {
  const headers = Object.assign({ Accept: "application/vnd.github+json" }, opts.headers || {});
  let base = "https://api.github.com/";
  if (S.apiUrl && S.session) { base = S.apiUrl + "/gh/"; headers.Authorization = `Bearer ${S.session}`; }
  else if (S.token) headers.Authorization = `Bearer ${S.token}`;
  const r = await fetch(base + path, Object.assign({}, opts, { headers }));
  if (r.status === 401 && S.apiUrl && S.session) { logout(); throw new Error("signed out"); }
  if (!r.ok && r.status !== 204) throw new Error(`${r.status} ${(await r.text()).slice(0, 160)}`);
  return r.status === 204 ? null : r.json();
}
async function getFile(path, raw = true) {
  if (S.token) {
    const r = await fetch(`https://api.github.com/repos/${REPO}/contents/${path}?ref=${BRANCH}`,
      { headers: { Authorization: `Bearer ${S.token}`, Accept: "application/vnd.github.raw+json" }, cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    return r.text();
  }
  const r = await fetch(`https://raw.githubusercontent.com/${REPO}/${BRANCH}/${path}?t=${Date.now() / 60000 | 0}`);
  if (!r.ok) throw new Error(r.status);
  return r.text();
}
const getJSON = async (p, dflt) => { try { return JSON.parse(await getFile(p)); } catch { return dflt; } };

/* ---------- data model ---------- */
async function load() {
  const [cfgText, studio, stats, posts, queue, posting, memes, betting, errors, reports, analyses] = await Promise.all([
    getFile("config.yaml"), getJSON("studio.json", {}), getJSON("state/stats.json", { posts: [] }),
    getJSON("state/posts.json", []), getJSON("state/queue.json", null), getJSON("state/posting.json", {}),
    getJSON("state/memes.json", []), getJSON("state/betting.json", { tips: [] }), getJSON("state/errors.json", []),
    getJSON("state/reports/index.json", []), getJSON("state/analyses/index.json", [])]);
  const [suggested, test, radar, integrations] = await Promise.all([getJSON("state/suggested_times.json", null),
    getJSON("state/test.json", null), getJSON("state/radar.json", null), getJSON("state/integrations.json", {})]);
  const cfg = jsyaml.load(cfgText);
  const agents = typeof loadAgentData === "function" ? await loadAgentData() : null;   // docs/agents.js
  S.studioOrig = JSON.parse(JSON.stringify(studio));
  applyStudio(cfg, studio);
  const statsBy = Object.fromEntries((stats.posts || []).map(p => [p.name + "|" + p.posted_at, p]));
  const allPosts = (Array.isArray(posts) ? posts : posts.posts || []).map(p => Object.assign({}, p, statsBy[p.name + "|" + p.posted_at] || {}));
  S.data = { cfg, studio, stats, posts: allPosts, queue, posting, memes, betting, errors, reports, analyses, suggested, test, radar, integrations, agents, profiles: profilesOf(cfg) };
}
const STREAMER_KEYS = ["paused", "queue_target", "profile", "hashtags", "credit", "url", "youtube", "twitch", "kick", "focus", "language", "facecam", "tags", "tag", "notify", "whisper_model", "campaigns"];
function deepMerge(base, patch) {
  for (const [k, v] of Object.entries(patch || {})) {
    if (v === null) delete base[k];
    else if (v && typeof v === "object" && !Array.isArray(v) && base[k] && typeof base[k] === "object" && !Array.isArray(base[k])) deepMerge(base[k], v);
    else base[k] = JSON.parse(JSON.stringify(v));
  }
  return base;
}
function applyStudio(cfg, studio) {          // same rules as clipper/common.py apply_studio
  deepMerge(cfg, studio.config || {});
  const profs = cfg.posting.profiles;
  for (const [n, o] of Object.entries(studio.profiles || {}))
    if (profs[n]) for (const k of ["times", "platforms", "paused", "approval", "auto_times", "upload_user", "streamers"]) if (k in o) profs[n][k] = o[k];
  const known = new Set(cfg.streamers.map(s => s.name));
  for (const s of studio.streamers_new || []) if (s.name && !known.has(s.name)) cfg.streamers.push(Object.assign({}, s));
  for (const st of cfg.streamers) { const o = (studio.streamers || {})[st.name] || {}; for (const k of STREAMER_KEYS) if (k in o) st[k] = o[k]; }
}
function profilesOf(cfg) {
  const out = {}, posting = cfg.posting;
  for (const [n, p] of Object.entries(posting.profiles)) {
    out[n] = { name: n, kind: p.kind || "clips", paused: !!p.paused, platforms: p.platforms || posting.platforms || [],
      times: p.times || posting.times || [], streamers: [...(p.streamers || [])], mirror: p.mirror || null, user: p.upload_user || n,
      approval: p.approval || "auto", auto_times: !!p.auto_times };
  }
  const first = Object.keys(out).find(k => out[k].kind === "clips" && !out[k].streamers.length);
  for (const st of cfg.streamers) {
    if (st.paused) continue;
    const prof = out[st.profile] || out[first];
    if (prof && !prof.streamers.includes(st.name)) prof.streamers.push(st.name);
  }
  return out;
}
const label = p => (S.data.studio.labels || {})[p] || p;
function slotDist(hm, ts) {
  const lp = localParts(ts).hm, toMin = s => +s.slice(0, 2) * 60 + +s.slice(3, 5);
  const d = Math.abs(toMin(lp) - toMin(hm)); return Math.min(d, 1440 - d);
}
function accountFor(post, platform) {
  const P = S.data.profiles;
  if (post.mirror_of) return post.profile;          // named copy of another slot's post (e.g. plavimikimaus)
  if ((post.streamer || "").startsWith("top3-")) return "top3:" + post.streamer.slice(5);
  if (post.profile && P[post.profile]) {
    if (P[post.profile].platforms.includes(platform)) return post.profile;
    const m = P[post.profile].mirror; if (m && (m.platforms || []).includes(platform)) return m.profile;
    return post.profile;
  }
  const cands = Object.values(P).filter(p => p.streamers.includes(post.streamer) && p.platforms.includes(platform));
  const mir = Object.values(P).filter(p => p.streamers.includes(post.streamer) && p.mirror && (p.mirror.platforms || []).includes(platform)).map(p => P[p.mirror.profile]).filter(Boolean);
  const all = [...cands, ...mir];
  if (!all.length) return "other";
  if (all.length === 1) return all[0].name;
  all.sort((a, b) => Math.min(...a.times.map(t => slotDist(t, post.posted_at)), 999) - Math.min(...b.times.map(t => slotDist(t, post.posted_at)), 999));
  return all[0].name;
}
const accLabel = a => a.startsWith("top3:") ? `YouTube Top 3 (${label(a.slice(5))})` : a === "other" ? "Other" : label(a);
function rows(days = 9999) {   // one row per post+platform
  const out = [], since = now() - days * 86400;
  for (const p of S.data.posts) {
    if (p.posted_at < since) continue;
    const pp = p.per_platform || {};
    const plats = Object.keys(pp).length ? Object.keys(pp) : (p.platforms || []);
    for (const pl of plats) out.push({ post: p, platform: pl, account: accountFor(p, pl), views: (pp[pl] || {}).views || 0, likes: (pp[pl] || {}).likes || 0 });
  }
  return out;
}
function nextSlot(times) {
  const t = localParts(now()).hm, sorted = [...times].sort();
  return sorted.find(x => x > t) || (sorted[0] ? sorted[0] + " tmrw" : "—");
}
function queueFor(prof) { return (S.data.queue?.clips || []).filter(c => prof.streamers.includes(c.streamer)); }

/* ---------- views ---------- */
const views = {};
function upcoming(limit = 4) {             // next posting slots across all active accounts
  const cur = localParts(now()).hm, toMin = t => +t.slice(0, 2) * 60 + +t.slice(3, 5), out = [];
  for (const p of Object.values(S.data.profiles)) {
    if (p.paused) continue;
    for (const t of p.times) { let m = toMin(t) - toMin(cur); if (m <= 0) m += 1440; out.push({ p, t, m }); }
  }
  return out.sort((a, b) => a.m - b.m).slice(0, limit);
}
function onAir() {
  const sw = S.data.studio.switches || {}, list = upcoming();
  if (sw.posting === false) return `<div class="onair off"><span class="tally"></span><div><b>Posting is switched off</b><span>Nothing goes out until you switch it back on in Control.</span></div></div>`;
  if (!list.length) return "";
  const [n, ...rest] = list, mins = n.m < 60 ? `${n.m} min` : `${Math.floor(n.m / 60)} h ${n.m % 60} min`;
  const q = n.p.kind === "clips" ? queueFor(n.p).length : null;
  return `<div class="onair"><span class="tally"></span><div class="now"><span>Next on air in ${mins}</span><b>${esc(label(n.p.name))}</b>
    <em>${n.t} · ${n.p.platforms.map(platPill).join(" ")}${q === 0 ? ' <span class="warnword">no clip waiting</span>' : q != null ? ` · ${q} clip${q === 1 ? "" : "s"} ready` : ""}</em></div>
    <ol class="later">${rest.map(x => `<li><b>${x.t}</b> ${esc(label(x.p.name))}</li>`).join("")}</ol></div>`;
}
views.overview = () => {
  const r7 = rows(7), d = S.data, P = d.profiles;
  const total = r7.reduce((a, x) => a + x.views, 0), posts7 = new Set(r7.map(x => x.post.name + x.post.posted_at)).size;
  const best = [...r7].sort((a, b) => b.views - a.views)[0];
  const rT = r7.filter(x => localParts(x.post.posted_at).day === localParts(now()).day);
  const postsT = new Set(rT.map(x => x.post.name + x.post.posted_at)).size;
  // per-day stacked by account (14 days)
  const r14 = rows(14), days = [], byAcc = {};
  for (let i = 13; i >= 0; i--) days.push(localParts(now() - i * 86400).day);
  for (const x of r14) { const k = localParts(x.post.posted_at).day; (byAcc[x.account] ||= {})[k] = ((byAcc[x.account] || {})[k] || 0) + x.views; }
  let accs = Object.keys(byAcc).sort((a, b) => sum(byAcc[b]) - sum(byAcc[a]));
  if (accs.length > 7) {          // top 6 accounts + everything else as "Other", so colours don't repeat
    const other = {}; for (const a of accs.slice(6)) for (const [k, v] of Object.entries(byAcc[a])) other[k] = (other[k] || 0) + v;
    accs = [...accs.slice(0, 6), "_other"]; byAcc._other = other;
  }
  const memes = d.memes.slice(-7).filter(m => m.views != null), memeAvg = memes.length ? Math.round(memes.reduce((a, m) => a + m.views, 0) / memes.length) : 0;
  const tips = d.betting.tips.filter(t => t.won === true || t.won === false).slice(-15), won = tips.filter(t => t.won).length;
  return `
  <h1>Overview</h1><div class="sub">Last 7 days. Views updated ${d.stats.updated ? ago(d.stats.updated) : "—"}.</div>
  ${typeof agentStrip === "function" ? agentStrip() : ""}
  ${onAir()}
  ${problemsBanner()}
  ${!S.token && !S.session ? `<div class="banner">Read-only mode. Add your GitHub token in <a href="#settings">Control</a> to change schedules, delete clips and start runs.</div>` : ""}
  <div class="grid kpis">
    ${kpi(fmt(weekTotals(7).views), "views (7 days)", `<div class="today">today <b>${fmt(rT.reduce((a, x) => a + x.views, 0))}</b></div>`)}${kpi(weekTotals(7).posts, "posts (7 days)", `<div class="today">today <b>${postsT}</b></div>`)}${kpi(fmt(posts7 ? Math.round(total / posts7) : 0), "avg views / post", `<div class="today">clips waiting <b>${(d.queue?.clips || []).length}</b></div>`)}
    ${kpi(best ? fmt(best.views) : "—", "best post", best ? `<div class="muted t" style="font-size:12px">${esc(best.post.hook || "")}</div>` : "")}
  </div>
  <h2>Views per day</h2>
  <div class="card">${stackChart(days, accs, byAcc)}<div class="legend">${accs.map((a, i) => `<span><span class="dot" style="background:${a === "_other" ? "var(--muted)" : COLORS[i % COLORS.length]}"></span>${a === "_other" ? "All other accounts" : esc(accLabel(a))}</span>`).join("")}</div></div>
  <h2>Accounts</h2>
  <div class="grid cards acccards">
    ${Object.values(P).filter(p => !p.paused).map(accCard).join("")}
    ${Object.values(P).filter(p => !p.paused && p.mirror && p.mirror.name).map(p => accCard({ ...p, name: p.mirror.name, platforms: p.mirror.platforms || [] })).join("")}
    <div class="card"><b>yugoslovenko memes</b><div class="big" style="margin-top:6px">${fmt(memeAvg)}</div><div class="muted" style="font-size:12px">avg views, last ${memes.length} memes</div></div>
    <div class="card"><b>tipsterko record</b><div class="big" style="margin-top:6px">${won}/${tips.length}</div><div class="muted" style="font-size:12px">last ${tips.length} settled tips · ${tips.map(t => t.won ? "✅" : "❌").join("")}</div></div>
  </div>
  ${Object.values(P).some(p => p.paused) ? `<details class="fold"><summary>Paused accounts (${Object.values(P).filter(p => p.paused).length})</summary>
    <div class="grid cards acccards" style="margin-top:8px">${Object.values(P).filter(p => p.paused).map(accCard).join("")}</div></details>` : ""}
  <h2>Top posts (7 days)</h2>
  <div class="card list">${[...r7].sort((a, b) => b.views - a.views).slice(0, 8).map(postItem).join("") || '<p class="muted">No posts yet.</p>'}</div>`;
};
const sum = o => Object.values(o).reduce((a, b) => a + b, 0);
function accCard(p) {
  const mine = rows(7).filter(x => x.account === p.name), v = mine.reduce((a, x) => a + x.views, 0);
  return `<div class="card acc"><div class="spread" style="align-items:flex-start"><span class="nm">${esc(label(p.name))}</span><span class="pill ${p.paused ? "off" : "on"}">${p.paused ? "paused" : "active"}</span></div>
    <div class="row" style="margin-top:6px">${p.platforms.map(pl => platPill(pl)).join("")} <span class="muted" style="font-size:12px">${p.kind}</span></div>
    <div class="nums"><div><div class="big">${fmt(mine.length ? Math.round(v / mine.length) : 0)}</div><div class="muted" style="font-size:12px">avg views · ${mine.length} posts</div></div>
    <div class="right"><div><b>${nextSlot(p.times)}</b></div><div class="muted" style="font-size:12px">next${p.kind === "clips" ? ` · ${queueFor(p).length} waiting` : ""}</div></div></div></div>`;
}
const kpi = (v, l, extra = "") => `<div class="card kpi"><div class="v">${v}</div><div class="l">${l}</div>${extra}</div>`;
const platPill = pl => `<span class="pill ${(PLAT[pl] || [, ""])[1]}">${(PLAT[pl] || [pl])[0]}</span>`;
function stackChart(days, accs, byAcc) {
  const W = 700, H = 170, pad = 22, bw = (W - pad) / days.length;
  const tot = days.map(d => accs.reduce((a, k) => a + ((byAcc[k] || {})[d] || 0), 0)), max = Math.max(1, ...tot);
  let svg = `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">`;
  days.forEach((d, i) => {
    let y = H - pad;
    accs.forEach((k, j) => {
      const v = (byAcc[k] || {})[d] || 0; if (!v) return;
      const h = v / max * (H - pad - 14); y -= h;
      svg += `<rect x="${i * bw + 3}" y="${y}" width="${bw - 6}" height="${h}" fill="${k === "_other" ? "#8f99b3" : COLORS[j % COLORS.length]}" rx="2"><title>${k === "_other" ? "Other" : esc(accLabel(k))}: ${v}</title></rect>`;
    });
    if (tot[i]) svg += `<text x="${i * bw + bw / 2}" y="${y - 3}" style="fill:var(--muted)" font-size="10" text-anchor="middle">${fmt(tot[i])}</text>`;
    svg += `<text x="${i * bw + bw / 2}" y="${H - 6}" style="fill:var(--muted)" font-size="10" text-anchor="middle">${d.slice(8)}</text>`;
  });
  return svg + "</svg>";
}
function postItem(x) {
  const p = x.post, link = (p.links || {})[{ tiktok: "TikTok", instagram: "Instagram", youtube: "YouTube" }[x.platform]] || Object.values(p.links || {})[0];
  const lp = localParts(p.posted_at);
  return `<div class="item"><div class="main"><div class="t">${link ? `<a href="${esc(link)}" target="_blank">${esc(p.hook || p.name)}</a>` : esc(p.hook || p.name)}</div>
  <div class="muted" style="font-size:12px">${platPill(x.platform)} ${esc(accLabel(x.account))} · ${esc(p.streamer)} · ${lp.dm} ${lp.hm}</div></div>
  <div class="views">${fmt(x.views)}<div class="muted" style="font-size:11px;font-weight:400">❤ ${fmt(x.likes)}</div></div></div>`;
}

views.queue = () => {
  const q = S.data.queue, P = S.data.profiles;
  if (!q) return `<h1>Queue</h1><p class="muted">The queue list appears after the next posting run (the bot now writes it every hour).</p>`;
  const f = S.qf || (S.qf = { acc: "", st: "" });
  let clips = q.clips;
  if (f.acc) clips = clips.filter(c => P[f.acc].streamers.includes(c.streamer));
  if (f.st) clips = clips.filter(c => c.streamer === f.st);
  clips = [...clips].sort((a, b) => (b.made_at || 0) - (a.made_at || 0));
  const streamers = [...new Set(q.clips.map(c => c.streamer))].sort();
  const goes = c => Object.values(P).filter(p => !p.paused && p.streamers.includes(c.streamer));
  const manualAccs = Object.values(P).filter(p => p.approval === "manual" && !p.paused);
  return `<h1>Queue</h1><div class="sub">${q.clips.length} clips waiting · list updated ${ago(q.updated)}</div>
  ${manualAccs.length ? `<div class="banner">Approval needed for: ${manualAccs.map(p => esc(label(p.name))).join(", ")}. Approve clips below, then press Save. <button class="small primary" onclick="saveStudio()" ${S.dirty ? "" : "disabled"}>Save approvals</button></div>` : ""}
  <div class="filters">
    <select onchange="S.qf.acc=this.value;render()"><option value="">All accounts</option>${Object.values(P).filter(p => p.kind === "clips").map(p => `<option value="${p.name}" ${f.acc === p.name ? "selected" : ""}>${esc(label(p.name))}</option>`).join("")}</select>
    <select onchange="S.qf.st=this.value;render()"><option value="">All streamers</option>${streamers.map(s => `<option ${f.st === s ? "selected" : ""}>${s}</option>`).join("")}</select>
  </div>
  <div class="grid cards clips">${clips.slice(0, S.qmore || 12).map(c => `
    <div class="card clip"><video src="${esc(c.url)}" ${c.thumb ? `poster="${esc(c.thumb)}" preload="none"` : 'preload="metadata"'} controls playsinline></video>
      <div class="row pills">${approvedSet().has(c.name) ? '<span class="pill on">✅ approved</span>' : ""}${c.hook_style ? `<span class="pill">hook ${c.hook_style}</span>` : ""}${c.check ? `<span class="pill ${c.check.ai ? "on" : ""}" title="${esc((c.check.examples || []).join(" · "))}">${c.check.ai ? `✓ text checked${c.check.fixed || (c.check.texts_fixed || []).length ? ` · ${c.check.fixed || 0} fixes` : ""}` : "text: rules only"}</span>` : ""}${c.name.split("_")[1] === "r" ? '<span class="pill tt">♻ re-post of a winner</span>' : ""}</div>
      <div class="hook">${esc(c.hook || c.name)}</div>
      <div class="cap">${esc(c.caption || "")}</div>
      <div class="muted" style="font-size:12px">${esc(c.streamer)} · made ${c.made_at ? ago(c.made_at) : "?"}</div>
      <div class="posts">${goes(c).map(p => `<button class="small" title="Post now to ${esc(label(p.name))}" onclick="postClip('${esc(c.name)}','${p.name}')">▶ Post now → ${esc(label(p.name))}</button>`).join("")}</div>
      ${goes(c).some(p => p.approval === "manual") ? `<div class="row"><button class="small ${approvedSet().has(c.name) ? "" : "primary"}" onclick="toggleApprove('${esc(c.name)}')">${approvedSet().has(c.name) ? "↩ Un-approve" : "✅ Approve for posting"}</button></div>` : ""}
      <div class="tools"><button class="small" title="Post manually (TikTok/IG app)" onclick="shareClip('${esc(c.name)}')">📲<span class="lbl"> Manual</span></button>
      <button class="small" title="Copy caption" onclick="copyCap('${esc(c.name)}')">📋<span class="lbl"> Caption</span></button>
      <button class="small danger" title="Delete" onclick="delClip('${esc(c.name)}')">🗑<span class="lbl"> Delete</span></button></div>
    </div>`).join("")}</div>
  ${clips.length > (S.qmore || 12) ? `<p><button onclick="S.qmore=(S.qmore||12)+12;render()">Show more</button></p>` : ""}`;
};

views.schedule = () => {
  const P = S.data.profiles, cfg = S.data.cfg;
  const today = [];
  for (const p of Object.values(P)) if (!p.paused) for (const t of p.times) today.push({ t, p });
  today.sort((a, b) => a.t.localeCompare(b.t));
  const cur = localParts(now()).hm;
  return `<h1>Schedule</h1><div class="sub">All times are Skopje time. Changes apply from the next posting run.</div>
  <h2>Every day</h2>
  <div class="card list">${today.map(({ t, p }) => `<div class="item"><b style="min-width:52px;${t < cur ? "color:var(--muted)" : ""}">${t}</b><div class="main"><div class="t">${esc(label(p.name))}</div><div class="muted" style="font-size:12px">${p.platforms.map(platPill).join(" ")} ${p.kind}${p.kind === "clips" ? " · " + p.streamers.join(", ") : ""}</div></div></div>`).join("")}</div>
  <h2>Accounts</h2>
  <div class="grid cards">${Object.values(P).map(p => `
    <div class="card" data-prof="${p.name}">
      <div class="spread"><b>${esc(label(p.name))}</b>
        <label class="toggle"><input type="checkbox" ${p.paused ? "" : "checked"} onchange="editProf('${p.name}','paused',!this.checked)"> on</label></div>
      <div class="muted" style="font-size:12px;margin:4px 0 8px">${p.kind}${p.kind === "clips" ? " · " + esc(p.streamers.join(", ")) : ""}</div>
      <div class="chips">${[...p.times].sort().map(t => `<span class="chip">${t}<button onclick="editTime('${p.name}','${t}',false)">✕</button></span>`).join("")}</div>
      <div class="row" style="margin-top:8px"><input type="time" id="t_${p.name}" style="width:130px"><button class="small" onclick="editTime('${p.name}',$('#t_${p.name}').value,true)">+ Add time</button></div>
      <div class="row" style="margin-top:10px">${["tiktok", "instagram", "youtube"].map(pl => `<label class="toggle"><input type="checkbox" ${p.platforms.includes(pl) ? "checked" : ""} onchange="editPlat('${p.name}','${pl}',this.checked)"> ${PLAT[pl][0]}</label>`).join("")}</div>
      ${p.kind === "clips" ? `<div class="row" style="margin-top:10px;font-size:13px">
        <label>Posting: <select style="width:auto" onchange="editProf('${p.name}','approval',this.value)"><option value="auto">Automatic</option><option value="manual" ${p.approval === "manual" ? "selected" : ""}>Only clips I approve</option></select></label>
        <label class="toggle"><input type="checkbox" ${p.auto_times ? "checked" : ""} onchange="editProf('${p.name}','auto_times',this.checked)"> Auto best times</label></div>
        ${suggestBox(p)}` : ""}
    </div>`).join("")}</div>
  <h2>Streamers</h2>
  <div class="card list">${cfg.streamers.map(st => {
    const r = rows(7).filter(x => x.post.streamer === st.name), v = r.reduce((a, x) => a + x.views, 0);
    return `<div class="item"><div class="main"><b>${esc(st.credit || st.name)}</b> <span class="muted" style="font-size:12px">${esc(st.name)} → ${esc(label(st.profile || ""))}</span>
      <div class="muted" style="font-size:12px">${r.length} posts · ${fmt(r.length ? Math.round(v / r.length) : 0)} avg views (7 days)</div></div>
      <label class="toggle"><input type="checkbox" ${st.paused ? "" : "checked"} onchange="editStreamer('${st.name}',!this.checked)"> on</label></div>`;
  }).join("")}</div>
  <p><button class="primary" id="saveBtn" onclick="saveStudio()" ${S.dirty ? "" : "disabled"}>Save changes</button> <span class="muted">${S.dirty ? "Unsaved changes" : ""}</span></p>`;
};
function suggestBox(p) {
  const s = S.data.suggested?.accounts?.[p.name]; if (!s) return "";
  const same = s.suggested.join() === [...p.times].sort().join();
  return `<div class="muted" style="font-size:12px;margin-top:8px">Avg views by hour: ${Object.entries(s.avg_by_hour).map(([h, v]) => `${h.slice(0, 2)}h <b style="color:var(--text)">${fmt(v)}</b>`).join(" · ")}
    ${same ? "<br>✓ Current times match the suggestion" : `<br>Suggested: <b style="color:var(--accent)">${s.suggested.join(", ")}</b> <button class="small" onclick='applySuggestion("${p.name}")'>Apply</button>`}</div>`;
}
window.applySuggestion = n => { studioProf(n).times = [...S.data.suggested.accounts[n].suggested]; changed(); toast("Applied — press Save"); };
const approvedSet = () => new Set(S.data.studio.approved || []);
window.toggleApprove = name => {
  const st = S.data.studio, set = approvedSet();
  set.has(name) ? set.delete(name) : set.add(name);
  const live = new Set((S.data.queue?.clips || []).map(c => c.name));
  st.approved = [...set].filter(n => live.has(n)); S.dirty = true; render();
};
function studioProf(n) {
  const st = S.data.studio, p = S.data.profiles[n];
  st.profiles ||= {}; st.profiles[n] ||= {};
  st.profiles[n].times ??= [...p.times]; st.profiles[n].platforms ??= [...p.platforms];
  return st.profiles[n];
}
function changed() { S.dirty = true; applyStudio(S.data.cfg, S.data.studio); S.data.profiles = profilesOf(S.data.cfg); render(); }
window.editProf = (n, k, v) => { studioProf(n)[k] = v; changed(); };
window.editTime = (n, t, add) => {
  if (!t) return toast("Pick a time first");
  const o = studioProf(n); o.times = add ? [...new Set([...o.times, t])].sort() : o.times.filter(x => x !== t); changed();
};
window.editPlat = (n, pl, on) => { const o = studioProf(n); o.platforms = on ? [...new Set([...o.platforms, pl])] : o.platforms.filter(x => x !== pl); changed(); };
window.editStreamer = (n, paused) => { const st = S.data.studio; st.streamers ||= {}; st.streamers[n] = { paused }; changed(); };
window.saveStudio = async () => {
  if (!needToken()) return;
  try {
    const cur = await api(`repos/${REPO}/contents/studio.json?ref=${BRANCH}`).catch(() => null);
    // merge: keep changes the bot made meanwhile (radar, auto times), apply only what you changed here
    const server = cur ? JSON.parse(decodeURIComponent(escape(atob(cur.content.replace(/\n/g, ""))))) : {};
    const mine = S.data.studio, orig = S.studioOrig || {}, same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    const merged = Object.assign({}, server);
    for (const k of new Set([...Object.keys(mine), ...Object.keys(orig)])) {
      if (["profiles", "streamers"].includes(k)) {
        merged[k] = Object.assign({}, server[k] || {});
        for (const n of new Set([...Object.keys(mine[k] || {}), ...Object.keys(orig[k] || {})]))
          if (!same((mine[k] || {})[n], (orig[k] || {})[n])) merged[k][n] = Object.assign({}, (server[k] || {})[n] || {}, (mine[k] || {})[n] || {});
      } else if (!same(mine[k], orig[k])) merged[k] = mine[k];
    }
    const body = JSON.stringify(merged, null, 2) + "\n";
    await api(`repos/${REPO}/contents/studio.json`, { method: "PUT", body: JSON.stringify({
      message: "Clip Studio: schedule/settings change", branch: BRANCH, sha: cur?.sha,
      content: btoa(unescape(encodeURIComponent(body))) }) });
    S.data.studio = merged; S.studioOrig = JSON.parse(JSON.stringify(merged));
    S.dirty = false; toast("Saved ✓ Applies from the next run"); render();
  } catch (e) { toast("Save failed: " + e.message, 5000); }
};

views.posts = () => {
  const f = S.pf || (S.pf = { acc: "", pl: "", days: 7, sort: "new", q: "", st: "", min: 0 });
  let r = rows(+f.days);
  if (f.acc) r = r.filter(x => x.account === f.acc);
  if (f.st) r = r.filter(x => x.post.streamer === f.st);
  if (+f.min) r = r.filter(x => x.views >= +f.min);
  if (f.pl) r = r.filter(x => x.platform === f.pl);
  if (f.q) r = r.filter(x => ((x.post.hook || "") + x.post.streamer).toLowerCase().includes(f.q.toLowerCase()));
  r.sort(f.sort === "views" ? (a, b) => b.views - a.views : f.sort === "likes" ? (a, b) => b.likes - a.likes : (a, b) => b.post.posted_at - a.post.posted_at);
  const accs = [...new Set(rows(+f.days).map(x => x.account))];
  const tv = r.reduce((a, x) => a + x.views, 0);
  return `<h1>Posts</h1><div class="sub">${r.length} posts · ${fmt(tv)} views · ${fmt(r.length ? Math.round(tv / r.length) : 0)} avg</div>
  <div class="filters">
    <select onchange="S.pf.days=this.value;render()">${[1, 3, 7, 14, 30, 9999].map(d => `<option value="${d}" ${+f.days === d ? "selected" : ""}>${d === 9999 ? "All time" : d === 1 ? "Today" : "Last " + d + " days"}</option>`).join("")}</select>
    <select onchange="S.pf.acc=this.value;render()"><option value="">All accounts</option>${accs.map(a => `<option value="${esc(a)}" ${f.acc === a ? "selected" : ""}>${esc(accLabel(a))}</option>`).join("")}</select>
    <select onchange="S.pf.pl=this.value;render()"><option value="">All platforms</option>${Object.keys(PLAT).map(p => `<option value="${p}" ${f.pl === p ? "selected" : ""}>${p}</option>`).join("")}</select>
    <select onchange="S.pf.st=this.value;render()"><option value="">All streamers</option>${[...new Set(S.data.posts.map(p => p.streamer))].sort().map(x => `<option ${f.st === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
    <select onchange="S.pf.min=this.value;render()">${[0, 100, 500, 1000, 5000, 10000].map(v => `<option value="${v}" ${+f.min === v ? "selected" : ""}>${v ? "≥ " + fmt(v) + " views" : "Any views"}</option>`).join("")}</select>
    <select onchange="S.pf.sort=this.value;render()"><option value="new">Newest</option><option value="views" ${f.sort === "views" ? "selected" : ""}>Most views</option><option value="likes" ${f.sort === "likes" ? "selected" : ""}>Most likes</option></select>
    <input placeholder="Search…" value="${esc(f.q)}" onchange="S.pf.q=this.value;render()">
  </div>
  <div class="card list">${r.slice(0, 200).map(postItem).join("") || '<p class="muted">No posts.</p>'}</div>`;
};

const SWITCHES = [["posting", "Posting (all accounts)", "Master switch for every post"], ["clip_making", "Making new clips", "Downloads + AI picking of moments"],
  ["memes", "Yugoslovenko memes", ""], ["tips", "Tipsterko tips", ""], ["top3", "YouTube Top 3", ""], ["pinkove_zvezde", "Pinkove Zvezde clips", ""],
  ["recycle", "Re-post winners", "Clips with 5K+ views go to your other accounts"],
  ["investigator", "Investigator fixes problems itself", "Every hour it re-runs failed jobs once and starts clip makers for accounts running low; off = it only looks and reports"],
  ["kaggle_video", "Free AI moving shots (Kaggle)", "Stories are prepared overnight; their first picture really moves (Kaggle's free GPU)"],
  ["depth_motion", "3D motion on AI pictures", "AI pictures move like a camera shot (near things move more) instead of a flat zoom"],
  ["backup_repost", "Backup: re-post old winners", "No new clip for a slot → re-post its best clip from 21+ days ago, new title"], ["reports", "AI reports (Mon + Thu)", ""],
  ["radar", "Trend radar (daily)", ""], ["formats", "New formats (quiz, stories, would you rather)", "The test slots added 18 Dec"], ["reality", "Reality & Balkan viral clips", "Zadruga, Pinkove Zvezde, Zvezde Granda from TikTok pages"], ["radar_auto", "Radar may pause / boost streamers itself", "Off = only suggestions"], ["edit_style", "New edits on clips (A B E F G H)", "Backstory card, karaoke captions, zoom + shake, progress bar, loop ending, \"Ko je u pravu?\" card"], ["clip_safety", "AI safety + frame check on new clips", "Blurs casino ads, promo codes, QR codes, plates; skips unsafe clips; keeps the whole wide picture when needed"], ["create", "Create page", "Making single videos together with AI (planned posts still go out)"], ["agents", "AI agent team", "Gemini agents every morning 09:05–12:05 (see Agents)"],
  ["alerts", "Phone alerts for problems", "Missed post, failed post, AI job failing 3×, suggestions waiting (max once a day each)"], ["caption_check", "Check subtitles & captions (AI proofreading)", "Before every video: Serbian latinica, č/ć/š/ž/đ, misheard words, grammar"]];
const DEF_ON = { radar_auto: false };
const sw = k => (S.data.studio.switches || {})[k] ?? (DEF_ON[k] ?? true);
window.setSwitch = (k, v) => { S.data.studio.switches ||= {}; S.data.studio.switches[k] = v; S.dirty = true; render(); };
window.allSwitches = on => { S.data.studio.switches ||= {}; for (const [k] of SWITCHES) if (k !== "radar_auto") S.data.studio.switches[k] = on; S.dirty = true; render(); toast(on ? "Everything on — press Save" : "Everything paused — press Save"); };
function settingsSection() {
  const t = S.data.test;
  return `<h2>Settings</h2>
  <div class="card list">${SWITCHES.map(([k, name, hint]) => `<div class="item"><div class="main"><b>${name}</b>${hint ? `<div class="muted" style="font-size:12px">${hint}</div>` : ""}</div>
    <label class="toggle"><input type="checkbox" ${sw(k) ? "checked" : ""} onchange="setSwitch('${k}',this.checked)"> ${sw(k) ? "on" : "off"}</label></div>`).join("")}
    <div class="item"><div class="main"><b>Accounts</b><div class="muted" style="font-size:12px">Turn single accounts on/off, approval mode and auto times in <a href="#schedule">Schedule</a>.</div></div></div>
  </div>
  <div class="row" style="margin-top:10px"><button class="primary" onclick="saveStudio()" ${S.dirty ? "" : "disabled"}>Save settings</button>
    <button class="danger" onclick="allSwitches(false)">⛔ Pause everything</button><button onclick="allSwitches(true)">▶ Resume everything</button></div>
  <h2>Test run</h2>
  <div class="card"><p style="margin-top:0" class="muted">Shows what every account would post right now — nothing gets posted.</p>
    <button onclick='runWf("post.yml",{dry_run:"1"})'>🧪 Run a test</button>
    ${t ? `<div class="list" style="margin-top:8px"><div class="muted" style="font-size:12px">Last test ${ago(t.at)}${t.posting_switch === false ? " · posting is switched OFF" : ""}</div>${t.plan.map(x => `<div class="item"><div class="main"><b>${esc(label(x.profile))}</b><div class="muted" style="font-size:13px">${esc(x.what)}${x.hook ? ` — “${esc(x.hook)}”` : ""}</div></div></div>`).join("")}</div>` : ""}</div>`;
}
views.settings = () => `
  <h1>Control</h1><div class="sub">Settings, runs, problems and your keys.</div>
  ${S.me ? `<div class="card spread" style="margin-bottom:6px"><div class="row">${S.me.avatar ? `<img src="${esc(S.me.avatar)}" style="width:32px;height:32px;border-radius:50%">` : ""}<div>Signed in as <b>${esc(S.me.user)}</b></div></div><button class="small" onclick="logout()">Sign out</button></div>` : ""}
  ${settingsSection()}
  <h2>Run now</h2>
  <div class="grid cards">
    ${runBtn("post.yml", "📤 Post what's due now", {})}
    ${runBtn("make-clips.yml", "🎬 Make clips now", {})}
    ${runBtn("stats.yml", "📈 Refresh view stats", {})}
    ${runBtn("compile.yml", "🏆 YouTube Top 3 now", { force: "1" })}
    ${runBtn("meme-now.yml", "😂 Post a meme now", { mode: "relatable" })}
    ${runBtn("tip-now.yml", "⚽ Post a tip now", {})}
    ${runBtn("pink-now.yml", "⭐ Process Pinkove Zvezde", {})}
    ${runBtn("analysis.yml", "🧠 Write AI report now", {})}
    ${runBtn("radar.yml", "📡 Run trend radar now", {})}
  </div>
  <h2>Problems</h2><div class="card list">${problemsList(40)}</div>
  <p class="muted" style="font-size:13px">Pinkove Zvezde episodes: upload the video file <a href="https://github.com/${REPO}/releases/tag/pink-inbox" target="_blank">to the inbox</a>, then press “Process Pinkove Zvezde”.</p>
  <h2>Recent runs</h2><div class="card list" id="runs"><p class="muted">Loading…</p></div>
  <div ${S.apiUrl ? 'style="display:none"' : ""}><h2>GitHub token</h2>
  <div class="card">
    <p style="margin-top:0">Needed to change things (read-only works without it). It stays only in this browser.</p>
    <ol class="muted" style="font-size:13px;padding-left:18px">
      <li>Open <a href="https://github.com/settings/personal-access-tokens/new" target="_blank">GitHub → New fine-grained token</a></li>
      <li>Repository access: <b>Only select repositories → geTeAKlips</b></li>
      <li>Permissions: <b>Contents: Read and write</b>, <b>Actions: Read and write</b></li>
      <li>Generate, copy and paste it here</li></ol>
    <div class="row"><input id="tok" type="password" placeholder="github_pat_…" value="${S.token ? "••••••••" : ""}" style="flex:1;min-width:200px">
    <button class="primary" onclick="saveToken()">Save</button>${S.token ? `<button class="danger" onclick="clearToken()">Remove</button>` : ""}</div>
    <p class="muted" style="font-size:13px">${S.token ? "✓ Token saved on this device." : "No token on this device."}</p>
  </div></div>
  <h2>Gemini key (for “Ask AI”)</h2>
  <div class="card"><p class="muted" style="margin-top:0;font-size:13px">Free key from <a href="https://aistudio.google.com/apikey" target="_blank">aistudio.google.com</a>. ${S.session ? `Saved on the Clip Studio server, so it works on every device you sign in on. <span id="keyinfo"></span>` : "Stays only in this browser (sign in to keep it on the server)."}</p>
    <div class="row"><input id="gkey" type="password" placeholder="Paste the key (several: comma separated)" style="flex:1;min-width:200px">
    <button class="primary" onclick="saveGkey()">Save</button></div></div>`;
const runBtn = (wf, text, inputs) => `<button class="card" style="text-align:left" onclick='runWf("${wf}",${JSON.stringify(inputs)})'>${text}</button>`;
window.runWf = async (wf, inputs) => {
  if (!needToken()) return;
  try { await api(`repos/${REPO}/actions/workflows/${wf}/dispatches`, { method: "POST", body: JSON.stringify({ ref: BRANCH, inputs }) }); toast("Started ✓ (takes a few minutes)"); setTimeout(loadRuns, 4000); }
  catch (e) { toast("Failed: " + e.message, 5000); }
};
window.postClip = (name, profile) => runWf("post.yml", { force: true, profile, clip: name });
window.delClip = async (name, sure) => {
  if (!needToken() || (!sure && !confirm("Delete this clip from the queue?"))) return;
  try {
    const rel = await api(`repos/${REPO}/releases/tags/queue`);
    for (const a of rel.assets.filter(a => a.name === name || a.name === name.replace(/\.mp4$/, ".json")))
      await api(`repos/${REPO}/releases/assets/${a.id}`, { method: "DELETE" });
    S.data.queue.clips = S.data.queue.clips.filter(c => c.name !== name); toast("Deleted ✓"); render();
  } catch (e) { toast("Failed: " + e.message, 5000); }
};
async function loadRuns() {
  const el = $("#runs"); if (!el) return;
  try {
    const r = await api(`repos/${REPO}/actions/runs?per_page=12`);
    el.innerHTML = r.workflow_runs.map(w => `<div class="item"><span class="dot ${w.status !== "completed" ? "run" : w.conclusion === "success" ? "ok" : "fail"}"></span>
      <div class="main"><a href="${w.html_url}" target="_blank">${esc(w.name)}</a><div class="muted" style="font-size:12px">${w.event} · ${ago(Date.parse(w.created_at) / 1000)}</div></div>
      <span class="muted" style="font-size:12px">${w.status === "completed" ? w.conclusion : w.status}</span></div>`).join("");
  } catch (e) { el.innerHTML = `<p class="muted">Couldn't load runs (${esc(e.message)}).</p>`; }
}
window.saveToken = () => { const v = $("#tok").value.trim(); if (!v || v.startsWith("•")) return; localStorage.setItem("cs_token", v); S.token = v; toast("Token saved ✓"); boot(); };
window.clearToken = () => { localStorage.removeItem("cs_token"); S.token = ""; render(); };
function needToken() {
  if ((S.apiUrl && S.session) || S.token) return true;
  toast(S.apiUrl ? "Sign in first" : "Add your GitHub token in Control first"); location.hash = S.apiUrl ? "#overview" : "#settings"; return false;
}
async function cs(path, opts = {}) {            // Clip Studio API (accounts)
  const r = await fetch(S.apiUrl + path, Object.assign({}, opts, { headers: Object.assign({ Authorization: `Bearer ${S.session}`, "content-type": "application/json" }, opts.headers || {}) }));
  if (r.status === 401) { logout(); throw new Error("signed out"); }
  return r.json();
}
window.logout = () => { localStorage.removeItem("cs_session"); S.session = ""; S.me = null; toggleMore(false); render(); };
function loginScreen() {
  return `<div style="max-width:420px;margin:12vh auto;text-align:center"><h1 style="font-size:30px">Clip <span style="color:var(--accent)">Studio</span></h1>
    <p class="muted">Sign in to manage your accounts, posts and schedule.</p>
    <a href="${S.apiUrl}/auth/login"><button class="primary" style="padding:12px 22px;font-size:16px">Sign in with GitHub</button></a>
    <p class="muted" style="font-size:12px;margin-top:18px">Only the owner's GitHub account can sign in.</p></div>`;
}

/* ---------- accounts: connect + what goes where ---------- */
views.accounts = () => {
  if (!S.apiUrl) return `<h1>Accounts</h1><div class="banner">The Clip Studio API isn't set up yet (see the setup steps), so accounts can't be connected here.</div>`;
  const accs = S.accounts || [], P = S.data.profiles, direct = S.data.studio.direct || {};
  const err = new URLSearchParams(location.hash.split("&").slice(1).join("&")).get("error");
  const opt = (prof, pl) => {
    const cur = (direct[prof] || {})[pl] || "";
    const list = accs.filter(a => a.platform === pl);
    return `<select style="width:auto;min-width:150px" onchange="setDirect('${prof}','${pl}',this.value)"><option value="">Upload-Post</option>${list.map(a => `<option value="${esc(a.id)}" ${cur === a.id ? "selected" : ""}>${esc(a.name)} (direct)</option>`).join("")}</select>`;
  };
  return `<h1>Accounts</h1><div class="sub">Connect your accounts once, then choose what posts where.</div>
  ${err ? `<div class="banner" style="background:#2c1218;border-color:#5a1d28;color:#ffb3bf">Connecting failed: ${esc(err)}</div>` : ""}
  <h2>Connected</h2>
  <div class="card list">${accs.map(a => `<div class="item">${a.picture ? `<img src="${esc(a.picture)}" style="width:36px;height:36px;border-radius:50%">` : ""}
    <div class="main"><b>${esc(a.name)}</b> ${platPill(a.platform)}<div class="muted" style="font-size:12px">connected ${ago(a.connected_at)}${a.note ? " · " + esc(a.note) : ""}</div></div>
    <button class="small danger" onclick="disconnect('${esc(a.id)}')">Disconnect</button></div>`).join("") || '<p class="muted">Nothing connected yet.</p>'}
    <div class="row" style="margin-top:10px"><button class="primary" onclick="connectAcc('instagram')">+ Connect Instagram</button><button onclick="connectAcc('youtube')">+ Connect YouTube</button></div>
    <p class="muted" style="font-size:12px">TikTok: posting through your own TikTok app needs TikTok's approval first — until then TikTok goes through Upload-Post or the “Post manually” button.</p></div>
  <h2>What goes where</h2>
  <div class="card" style="overflow-x:auto"><table><tr><th>Posting slot</th><th>TikTok</th><th>Instagram</th><th>YouTube</th></tr>
    ${Object.values(P).map(p => `<tr><td><b>${esc(label(p.name))}</b><div class="muted" style="font-size:12px">${esc(p.streamers.join(", ") || p.kind)}</div></td>
      <td>${p.platforms.includes("tiktok") ? '<span class="muted">Upload-Post</span>' : '<span class="muted">—</span>'}</td>
      <td>${p.platforms.includes("instagram") ? opt(p.name, "instagram") : '<span class="muted">—</span>'}</td>
      <td>${p.platforms.includes("youtube") ? opt(p.name, "youtube") : '<span class="muted">—</span>'}</td></tr>`).join("")}</table>
    <p class="muted" style="font-size:12px">Turn platforms on/off per slot in <a href="#schedule">Schedule</a>. “Direct” posts skip Upload-Post; if a direct post fails, Upload-Post is used as backup.</p>
    <button class="primary" onclick="saveStudio()" ${S.dirty ? "" : "disabled"}>Save</button></div>`;
};
window.setDirect = (prof, pl, id) => { const st = S.data.studio; st.direct ||= {}; st.direct[prof] ||= {}; if (id) st.direct[prof][pl] = id; else delete st.direct[prof][pl]; S.dirty = true; render(); };
window.connectAcc = pl => { location.href = `${S.apiUrl}/connect/${pl}?session=${encodeURIComponent(S.session)}`; };
window.disconnect = async id => { if (!confirm("Disconnect this account?")) return; await cs(`/accounts/${encodeURIComponent(id)}`, { method: "DELETE" }); await loadAccounts(); render(); };
async function loadAccounts() { try { S.accounts = await cs("/accounts"); } catch { S.accounts = []; } }

/* ---------- problems ---------- */
function problemsBanner() {
  const e = (S.data.errors || []).filter(x => x.at > now() - 86400);
  if (!e.length) return "";
  const by = {}; for (const x of e) by[x.source] = (by[x.source] || 0) + 1;
  const top = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k, n]) => `${esc(k)} (${n})`).join(", ");
  const last = e[e.length - 1];
  return `<div class="banner bad"><b>⚠️ ${e.length} problem${e.length > 1 ? "s" : ""} in the last 24 h</b> · most from ${top}
    <div class="muted small" style="margin-top:4px">Latest ${localParts(last.at).hm}: ${esc(last.message.slice(0, 110))}${last.message.length > 110 ? "…" : ""} · <a href="#settings">see all</a></div></div>`;
}
function problemsList(n) {
  const e = [...(S.data.errors || [])].reverse().slice(0, n);
  if (!e.length) return '<p class="muted">No problems recorded. 🎉</p>';
  return e.map(x => `<div class="item"><span class="dot fail"></span><div class="main"><div><b>${esc(x.source)}</b>${x.count > 1 ? ` <span class="pill">×${x.count}</span>` : ""}</div>
    <div class="muted" style="font-size:13px;word-break:break-word">${esc(x.message)}</div></div>
    <div class="right muted" style="font-size:12px;min-width:70px">${ago(x.at)}${x.run ? `<br><a href="https://github.com/${REPO}/actions/runs/${x.run}" target="_blank">log</a>` : ""}</div></div>`).join("");
}

/* ---------- manual posting ---------- */
const clipBy = name => (S.data.queue?.clips || []).find(c => c.name === name) || {};
window.copyCap = async name => {
  const c = clipBy(name), st = S.data.cfg.streamers.find(s => s.name === c.streamer) || {};
  const text = [c.caption || c.hook || "", st.tags || st.hashtags || ""].join(" ").trim();
  try { await navigator.clipboard.writeText(text); toast("Caption copied ✓"); } catch { prompt("Copy the caption:", text); }
};
window.shareClip = async name => {
  const c = clipBy(name);
  await copyCap(name);
  try {
    toast("Preparing video…");
    const blob = await (await fetch(c.url)).blob();
    const file = new File([blob], "clip.mp4", { type: "video/mp4" });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      await navigator.share({ files: [file], text: c.caption || c.hook || "" });
      if (S.token && confirm("Posted it? Remove this clip from the queue so the bot doesn't post it again?")) delClip(name, true);
      return;
    }
    throw new Error("no share");
  } catch (e) {
    // fallback: open the video (long-press / ⋯ → save), then post from the app
    window.open(c.url, "_blank");
    toast("Video opened: save it, then post it in TikTok. Caption is copied.", 6000);
  }
};

/* ---------- insights: reports, video analysis, ask AI ---------- */
function md(t) {
  return esc(t).replace(/^### (.*)$/gm, "<h4>$1</h4>").replace(/^## (.*)$/gm, '<h3 style="margin:14px 0 6px">$1</h3>')
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/^\s*[-*] (.*)$/gm, "<li>$1</li>").replace(/(<li>.*<\/li>\n?)+/g, m => `<ul>${m}</ul>`)
    .replace(/\n{2,}/g, "<br>");
}
views.insights = () => {
  const reps = [...(S.data.reports || [])].reverse(), an = [...(S.data.analyses || [])].reverse();
  return `<h1>Insights</h1><div class="sub">AI reports every Monday and Thursday, video breakdowns and questions.</div>
  <h2>Ask AI about your accounts</h2>
  <div class="card"><b>The chat moved to its own tab</b><div class="muted" style="font-size:13px;margin:6px 0">It can now look at all your data and also do things (start jobs, pause slots, approve suggestions) after you confirm.</div><a href="#chat"><button class="small primary">Open Chat →</button></a></div>
  <h2>Analyze a video</h2>
  <div class="card"><div class="grid" style="gap:8px"><input id="vurl" placeholder="YouTube / TikTok / Instagram link"><input id="vq" placeholder="Question (optional): why did this go viral?">
    <div><button class="primary" onclick="analyzeVideo()">Analyze</button> <span class="muted" style="font-size:13px">Takes 1–3 minutes; result appears below.</span></div></div>
    <div class="list" style="margin-top:8px">${an.slice(0, 15).map(a => `<div class="item" style="display:block"><div class="spread"><a href="#" onclick="openAnalysis(${a.at});return false">${esc(a.url)}</a><span class="muted" style="font-size:12px">${ago(a.at)}</span></div>
      ${a.question ? `<div class="muted" style="font-size:13px">${esc(a.question)}</div>` : ""}<div id="an_${a.at}"></div></div>`).join("") || '<p class="muted">No analyses yet.</p>'}</div></div>
  <h2>Experiments</h2>
  <div class="grid cards">${hookAB()}
    <div class="card"><b>Trend radar</b><div class="muted" style="font-size:13px;margin:6px 0">${S.data.radar ? `Updated ${ago(S.data.radar.updated)} · ${S.data.radar.rows.filter(r => r.action).length} suggestions` : "First check runs today at 10:41."}</div><a href="radar.html"><button class="small">Open the radar →</button></a></div></div>
  <h2>AI reports</h2>
  <div class="card list">${reps.slice(0, 12).map((r, i) => `<div class="item" style="display:block"><div class="spread"><a href="#" onclick="openReport('${r.date}');return false"><b>${r.date}</b></a><span class="muted" style="font-size:12px">${fmt(r.views)} views · ${r.posts} posts</span></div><div id="rep_${r.date}"></div></div>`).join("") || '<p class="muted">The first report comes on Monday or Thursday morning (or press “Write AI report now” in Control).</p>'}</div>`;
};
function hookAB() {
  const by = {};
  for (const x of rows(14)) { const st = x.post.hook_style; if (!st) continue; (by[st] ||= []).push(x.views); }
  const cell = k => by[k] ? `<div><div class="big">${fmt(Math.round(by[k].reduce((a, b) => a + b, 0) / by[k].length))}</div><div class="muted" style="font-size:12px">${k === "A" ? "Statement hooks" : "Question hooks"} · ${by[k].length} posts</div></div>` : `<div class="muted" style="font-size:13px">${k}: no data yet</div>`;
  return `<div class="card"><b>Hook A/B test</b><div class="spread" style="margin-top:8px">${cell("A")}${cell("B")}</div></div>`;
}
window.openReport = async d => {
  const el = $("#rep_" + d); if (el.innerHTML) { el.innerHTML = ""; return; }
  const r = await getJSON(`state/reports/${d}.json`, null); el.innerHTML = r ? `<div style="font-size:14px">${md(r.text)}</div>` : "Not found";
};
window.openAnalysis = async at => {
  const el = $("#an_" + at); if (el.innerHTML) { el.innerHTML = ""; return; }
  const r = await getJSON(`state/analyses/${at}.json`, null); el.innerHTML = r ? `<div style="font-size:14px">${md(r.text)}</div>` : "Not found";
};
window.analyzeVideo = () => {
  const url = $("#vurl").value.trim(); if (!url) return toast("Paste a link first");
  runWf("analyze-video.yml", { url, question: $("#vq").value.trim() });
};
window.saveGkey = async () => {
  const v = $("#gkey").value.trim(); if (!v || v.startsWith("•")) return;
  if (S.session) {
    const r = await cs("/keys", { method: "PUT", body: JSON.stringify({ gemini: v }) });
    if (r.error) return toast(r.error, 5000);
    localStorage.removeItem("cs_gemini"); $("#gkey").value = ""; toast("Saved on the server ✓"); loadKeyInfo(); return;
  }
  localStorage.setItem("cs_gemini", v); toast("Gemini key saved ✓");
};
async function loadKeyInfo() {
  const el = $("#keyinfo"); if (!el || !S.session) return;
  try { const k = await cs("/keys"); el.textContent = k.gemini ? `✓ ${k.gemini} key${k.gemini > 1 ? "s" : ""} ready (includes the bot's keys).` : "No key yet."; } catch (e) { }
}
async function migrateKeys() {           // move keys saved in this browser to the server once signed in
  if (!S.session) return;
  const g = localStorage.getItem("cs_gemini");
  try {
    if (g) { const r = await cs("/keys", { method: "PUT", body: JSON.stringify({ gemini: g }) }); if (r.ok) localStorage.removeItem("cs_gemini"); }
    if (S.token) { const r = await cs("/keys", { method: "PUT", body: JSON.stringify({ github: S.token }) }); if (r.ok) { localStorage.removeItem("cs_token"); S.token = ""; } }
  } catch (e) { }
}
function aiContext() {
  const r7 = rows(7), by = {};
  for (const x of r7) { const k = accLabel(x.account) + " / " + x.platform; (by[k] ||= { posts: 0, views: 0 }); by[k].posts++; by[k].views += x.views; }
  const top = [...r7].sort((a, b) => b.views - a.views).slice(0, 15).map(x => ({ hook: x.post.hook, streamer: x.post.streamer, account: accLabel(x.account), platform: x.platform, views: x.views }));
  const sched = Object.values(S.data.profiles).map(p => ({ account: label(p.name), kind: p.kind, times: p.times, platforms: p.platforms, streamers: p.streamers, paused: p.paused }));
  return JSON.stringify({ last7days_by_account: by, top_posts: top, schedule: sched, recent_problems: (S.data.errors || []).slice(-10).map(e => `${e.source}: ${e.message.slice(0, 150)}`), queue_size: (S.data.queue?.clips || []).length });
}
window.askAI = async () => {
  const key = localStorage.getItem("cs_gemini"); if (!key && !S.session) { toast("Add your free Gemini key in Control first"); location.hash = "#settings"; return; }
  const q = $("#ask").value.trim(); if (!q) return;
  S.chat = [...(S.chat || []), { role: "user", text: q }]; render();
  const sys = "You are the assistant inside Clip Studio, a dashboard for an automated short-video business (clip accounts on TikTok/Instagram/YouTube, a Serbian meme Instagram, a football tips Instagram). Answer briefly and concretely using this live data:\n" + aiContext();
  const models = (S.data.cfg.llm || {}).gemini_models;
  const contents = [{ role: "user", parts: [{ text: sys }] }, { role: "model", parts: [{ text: "Got it." }] },
    ...S.chat.map(m => ({ role: m.role === "user" ? "user" : "model", parts: [{ text: m.text }] }))];
  if (S.session) {
    try { const d = await cs("/ai", { method: "POST", body: JSON.stringify({ contents, models }) });
      S.chat.push({ role: "ai", text: d.text || ("Sorry: " + (d.error || "no answer")) }); render(); $("#chat").scrollTop = 1e9; return; }
    catch (e) { S.chat.push({ role: "ai", text: "Sorry: " + e.message }); render(); return; }
  }
  for (const model of models || ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]) {
    try {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, { method: "POST", headers: { "content-type": "application/json", "x-goog-api-key": key }, body: JSON.stringify({ contents }) });
      if (!r.ok) continue;
      const d = await r.json(), text = (d.candidates?.[0]?.content?.parts || []).filter(p => !p.thought).map(p => p.text || "").join("");
      if (text) { S.chat.push({ role: "ai", text }); render(); $("#chat").scrollTop = 1e9; return; }
    } catch (e) { }
  }
  S.chat.push({ role: "ai", text: "Sorry, the AI didn't answer (key or quota problem). Try again in a minute." }); render();
};

/* ---------- router ---------- */
const TITLES = { create: "Create", chat: "Chat", reports: "Reports", agents: "AI team", tv: "TV", overview: "Overview", queue: "Queue", schedule: "Schedule", posts: "Posts", insights: "Insights & AI", accounts: "Accounts", setup: "Integrations", settings: "Control" };
const themeBtn = () => `<button class="small ghost themebtn" onclick="toggleTheme()">${document.documentElement.dataset.theme === "light" ? "☾ Dark mode" : "☀ Light mode"}</button>`;
window.toggleTheme = () => {
  const t = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = t; try { localStorage.setItem("cs_theme", t); } catch { }
  document.querySelector('meta[name="theme-color"]').content = t === "light" ? "#ffffff" : "#1a2030";
  toggleMore(false); render();
};
window.toggleMore = open => { const sh = $("#sheet"); sh.classList.toggle("open", open ?? !sh.classList.contains("open")); };
function render() {
  if (S.apiUrl && !S.session) { document.body.classList.add("out"); $("#view").innerHTML = loginScreen(); return; }
  document.body.classList.remove("out");
  const tab = (location.hash || "#overview").slice(1).split("&")[0];
  document.querySelectorAll(".tab[data-tab]").forEach(a => { const on = a.dataset.tab === tab; a.classList.toggle("on", on); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  $("#morebtn").classList.toggle("on", ["insights", "accounts", "setup", "settings", "schedule", "reports", "posts"].includes(tab));
  $("#mtitle").textContent = TITLES[tab] || "Clip Studio";
  const me = (S.me ? `<img src="${esc(S.me.avatar)}" alt=""><span>@${esc(S.me.user)}</span><button class="small ghost" onclick="logout()">Sign out</button>` : "") + themeBtn();
  $("#me").innerHTML = me; $("#mme").innerHTML = S.me ? `<img src="${esc(S.me.avatar)}" alt="@${esc(S.me.user)}">` : "";
  if (!S.data) return;
  try { $("#view").innerHTML = (views[tab] || views.overview)() + (S.dirty ? saveBar() : ""); }
  catch (e) { $("#view").innerHTML = `<p class="muted">Error: ${esc(e.message)}</p>`; console.error(e); }
  if (tab === "settings") { loadRuns(); loadKeyInfo(); }
}
async function boot() {
  try { const a = await (await fetch("api.json", { cache: "no-store" })).json(); S.apiUrl = a.login ? (a.url || "").replace(/\/$/, "") : ""; } catch { S.apiUrl = ""; }
  const m = location.hash.match(/login=([^&]+)/);
  if (m) { S.session = m[1]; localStorage.setItem("cs_session", S.session); history.replaceState(null, "", location.pathname + "#overview"); }
  if (S.apiUrl && !S.session) { document.body.classList.add("out"); $("#view").innerHTML = loginScreen(); return; }
  document.body.classList.remove("out");
  if (S.apiUrl) { try { S.me = await cs("/me"); } catch { return; } await migrateKeys(); await Promise.all([loadAccounts(), loadStatus()]); }
  try { await load(); } catch (e) { $("#view").innerHTML = `<p>Couldn't load data: ${esc(e.message)}</p>`; return; }
  render();
}
window.addEventListener("hashchange", render);
boot();

/* ---------- integrations + settings (everything editable, nothing hidden) ---------- */
const WF = "https://github.com/" + REPO + "/settings/secrets/actions";
function integrations() {
  const st = S.status || {}, sec = (S.data.integrations || {}).secrets || {}, accs = S.accounts || [];
  const has = n => sec[n] === true, known = n => n in sec;
  const secretRow = (n, what) => `<li><code>${n}</code> <span class="state ${known(n) ? (has(n) ? "ok" : "no") : "unk"}">${known(n) ? (has(n) ? "set" : "missing") : "not checked yet"}</span>${what ? ` <span class="muted">${what}</span>` : ""}</li>`;
  const igAccs = accs.filter(a => a.platform === "instagram"), ytAccs = accs.filter(a => a.platform === "youtube");
  const gemN = st.gemini_keys ?? ["GEMINI_API_KEY", "GEMINI_API_KEYS", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"].filter(has).length;
  return [
    { id: "github", name: "GitHub", role: "Runs every job on a schedule, stores clips, settings and stats, and signs you in.",
      ok: st.github_login !== false && st.github_token !== false, note: `Repository ${REPO}`,
      keys: [secretRow("CS_GITHUB_CLIENT_ID", "sign-in app"), secretRow("CS_GITHUB_CLIENT_SECRET"), secretRow("CS_GH_PAT", "lets the API change settings and start jobs")],
      used: "Every job", links: [["Secrets", WF], ["Jobs", `https://github.com/${REPO}/actions`], ["Sign-in app", "https://github.com/settings/developers"]],
      extra: st.callbacks ? `<p class="muted small">Sign-in callback: <code>${esc(st.callbacks.github)}</code></p>` : "" },
    { id: "api", name: "Clip Studio API", role: "Your private server on Cloudflare (free plan). Keeps account tokens and keys, signs you in and hands the bot fresh tokens.",
      ok: !!S.apiUrl && !!st.session_secret, note: S.apiUrl ? S.apiUrl.replace("https://", "") : "not set up",
      keys: [secretRow("CLOUDFLARE_API_TOKEN", "deploys it"), secretRow("CLOUDFLARE_ACCOUNT_ID"), secretRow("CS_SECRET", "shared secret between bot and API")],
      used: "Sign-in, Accounts, Ask AI, direct posting", links: [["Cloudflare", "https://dash.cloudflare.com/"]],
      action: `<button class="small" onclick='runWf("worker.yml",{})'>Redeploy API</button>` },
    { id: "instagram", name: "Instagram (direct)", role: "Posts Reels, photos, carousels and Stories straight from your own Meta app, and reads their views.",
      ok: !!st.instagram_app && igAccs.length > 0, note: `${igAccs.length} account${igAccs.length === 1 ? "" : "s"} connected · ${st.instagram_mode || ""}`,
      keys: [secretRow("IG_APP_SECRET", "Meta app secret"), `<li>App ID <code>${esc(st.ig_app_id || "—")}</code>, login configuration <code>${esc(st.ig_config_id || "—")}</code> <span class="muted">(in worker/wrangler.toml, not secret)</span></li>`,
        `<li>Account tokens <span class="state ok">kept on the API</span> <span class="muted">never expire (system-user tokens)</span></li>`],
      used: "Posting slots set to “direct” in Accounts", links: [["Meta app", `https://developers.facebook.com/apps/${st.ig_app_id || ""}`], ["Business settings", "https://business.facebook.com/latest/settings"]],
      action: `<a href="#accounts"><button class="small">Manage accounts</button></a>` },
    { id: "youtube", name: "YouTube (direct)", role: "Uploads Shorts from your own Google project. Uploads stay private until Google audits the project.",
      ok: !!st.google_app && ytAccs.length > 0, warn: !st.google_app, note: st.google_app ? `${ytAccs.length} channel${ytAccs.length === 1 ? "" : "s"} connected` : "not set up — YouTube goes through Upload-Post",
      keys: [secretRow("GOOGLE_CLIENT_ID"), secretRow("GOOGLE_CLIENT_SECRET")], used: "Slots set to “direct” for YouTube",
      links: [["Google Cloud", "https://console.cloud.google.com/apis/credentials"]],
      extra: st.callbacks ? `<p class="muted small">Redirect URI for Google: <code>${esc(st.callbacks.youtube)}</code></p>` : "" },
    { id: "uploadpost", name: "Upload-Post", role: "Posts to TikTok, and to Instagram or YouTube where a slot isn't set to direct. Also the backup if a direct post fails.",
      ok: has("UPLOAD_POST_API_KEY") || !known("UPLOAD_POST_API_KEY"), note: "Paid service",
      keys: [secretRow("UPLOAD_POST_API_KEY")], used: "Posting, memes, tips, Top 3, stats", links: [["Upload-Post", "https://app.upload-post.com/"]] },
    { id: "gemini", name: "Gemini (AI)", role: "Free AI that picks moments, writes hooks, memes, tips, reports and answers Ask AI. Switches key when one runs out of quota.",
      ok: gemN > 0, note: `${gemN} key${gemN === 1 ? "" : "s"} · models ${esc(((S.data.cfg.llm || {}).gemini_models || ["default list"]).join(", "))}`,
      keys: [secretRow("GEMINI_API_KEY"), secretRow("GEMINI_API_KEYS", "several, comma separated"), secretRow("GEMINI_API_KEY_2"), secretRow("GEMINI_API_KEY_3"),
        `<li>Keys saved in this app <span class="state ${st.gemini_saved_in_app ? "ok" : "unk"}">${st.gemini_saved_in_app || 0}</span> <span class="muted">used by Ask AI</span></li>`],
      used: "Clip making, memes, tips, reports, radar, Ask AI", links: [["Get a free key", "https://aistudio.google.com/apikey"]],
      action: `<button class="small" onclick='runWf("ai-check.yml",{})'>Test AI keys</button>` },
    { id: "claude", name: "Claude (backup AI)", role: "Used only if every Gemini key fails.", ok: true, warn: !has("ANTHROPIC_API_KEY"), note: has("ANTHROPIC_API_KEY") ? "ready as backup" : "no key — fine while Gemini works",
      keys: [secretRow("ANTHROPIC_API_KEY")], used: "Same jobs as Gemini, as backup", links: [["Console", "https://console.anthropic.com/"]] },
    { id: "sources", name: "Stream sources", role: "Downloads streams from Kick, Twitch and YouTube. YouTube needs browser cookies and often blocks GitHub anyway.",
      ok: true, warn: !has("YTDLP_COOKIES"), note: "Kick and Twitch need no key", keys: [secretRow("YTDLP_COOKIES", "only for YouTube streams")], used: "Clip making, radar" },
    { id: "alerts", name: "Phone alerts", role: "Push notifications (ntfy) and email for reports and problems.", ok: has("NTFY_TOPIC") || !known("NTFY_TOPIC"),
      note: "", keys: [secretRow("NTFY_TOPIC"), secretRow("ALERT_EMAIL")], used: "Health check, reports, stats" },
  ];
}
views.setup = () => {
  const list = integrations(), d = S.data, cfg = d.cfg, st = S.status || {};
  const card = i => `<details class="integ ${i.ok ? (i.warn ? "warn" : "ok") : "bad"}" ${S.openInteg === i.id ? "open" : ""} ontoggle="if(this.open)S.openInteg='${i.id}'">
    <summary><span class="lamp"></span><span class="iname">${esc(i.name)}</span><span class="inote">${i.note || ""}</span></summary>
    <div class="ibody"><p>${i.role}</p><div class="ikeys"><div class="muted small">Keys and where they live</div><ul>${i.keys.join("")}</ul></div>
      <p class="small"><span class="muted">Used by:</span> ${esc(i.used || "")}</p>${i.extra || ""}
      <div class="row">${(i.links || []).map(([t, u]) => `<a class="btnlink" href="${u}" target="_blank" rel="noopener">${t} ↗</a>`).join("")}${i.action || ""}</div></div></details>`;
  const P = d.profiles, studio = d.studio, streamers = cfg.streamers || [];
  const slotOpts = cur => Object.values(P).filter(p => p.kind === "clips").map(p => `<option value="${p.name}" ${cur === p.name ? "selected" : ""}>${esc(label(p.name))}</option>`).join("");
  const src = s => /kick\.com/.test(s.url || "") ? "Kick" : /twitch/.test(s.url || "") ? "Twitch" : /youtube/.test(s.url || "") ? "YouTube" : s.url ? "Link" : s.name === "pink" ? "Inbox" : "—";
  const isNew = n => (studio.streamers_new || []).some(x => x.name === n);
  const num = (path, lbl, step = 1, hint = "") => { const v = path.split(".").reduce((o, k) => (o || {})[k], cfg);
    return `<label class="field"><span>${lbl}</span><input type="number" step="${step}" value="${v ?? ""}" onchange="setCfg('${path}', this.value === '' ? null : +this.value)">${hint ? `<em>${hint}</em>` : ""}</label>`; };
  const llm = cfg.llm || {};
  return `<header class="page"><h1>Integrations & settings</h1><p class="sub">Every connection the bot uses, where its keys live, and every setting you can change. Secret values are never shown, only whether they're set.</p></header>
  <section><h2>Connections</h2><div class="integs">${list.map(card).join("")}</div>
    <p class="muted small">Secrets are added in GitHub → Settings → Secrets → Actions. After changing an API secret, press “Redeploy API”. The secret check refreshes at the next posting run.</p></section>

  <section><h2>Who can sign in</h2><div class="panel">
    <div class="chips">${(st.users || []).map(u => `<span class="chip">@${esc(u)}${(st.users_fixed || []).map(x => x.toLowerCase()).includes(u) ? ' <span class="muted small">owner</span>' : `<button aria-label="Remove ${esc(u)}" onclick="setUsers((S.status.users||[]).filter(x=>x!=='${esc(u)}'))">×</button>`}</span>`).join("") || '<span class="muted">Sign-in is off.</span>'}</div>
    ${S.apiUrl ? `<div class="row" style="margin-top:10px"><input id="newuser" placeholder="GitHub username" style="max-width:240px"><button onclick="setUsers([...(S.status.users||[]), $('#newuser').value])">Add person</button></div><p class="muted small">They sign in with their own GitHub account and get full control.</p>` : ""}</div></section>

  <section><h2>Streamers</h2><div class="panel tablewrap"><table class="edit"><tr><th>Streamer</th><th>Source</th><th>Posts to</th><th>Name in captions</th><th>Hashtags</th><th>Keep ready</th><th>On</th></tr>
    ${streamers.map(s => `<tr><td><b>${esc(s.name)}</b>${isNew(s.name) ? ' <span class="pill">added here</span>' : ""}<div class="muted small"><input class="inline" value="${esc(s.url || "")}" placeholder="channel link" onchange="setStreamer('${s.name}','url',this.value)"></div></td>
      <td>${src(s)}</td>
      <td><select onchange="setStreamer('${s.name}','profile',this.value)">${slotOpts(s.profile)}</select></td>
      <td><input value="${esc(s.credit || "")}" onchange="setStreamer('${s.name}','credit',this.value)"></td>
      <td><input value="${esc(s.tags ?? s.hashtags ?? "")}" onchange="setStreamer('${s.name}','${"tags" in s ? "tags" : "hashtags"}',this.value)"></td>
      <td><input type="number" min="0" max="12" style="width:70px" value="${s.queue_target ?? ""}" placeholder="3" onchange="setStreamer('${s.name}','queue_target',this.value===''?null:+this.value)"></td>
      <td><label class="switch"><input type="checkbox" ${s.paused ? "" : "checked"} onchange="setStreamer('${s.name}','paused',!this.checked)"><span></span></label></td></tr>`).join("")}</table>
    <details class="add"><summary>Add a streamer</summary><div class="grid3">
      <label class="field"><span>Short name</span><input id="ns_name" placeholder="e.g. galaksy"></label>
      <label class="field"><span>Channel link</span><input id="ns_url" placeholder="https://kick.com/galaksy/videos"></label>
      <label class="field"><span>Posts to</span><select id="ns_prof">${slotOpts("gta")}</select></label>
      <label class="field"><span>Name in captions</span><input id="ns_credit" placeholder="Galaksy"></label>
      <label class="field"><span>Language</span><select id="ns_lang"><option value="sr">Serbian / Balkan</option><option value="en">English</option></select></label>
      <label class="field"><span>Hashtags</span><input id="ns_tags" placeholder="#balkan #kick"></label></div>
      <button class="primary" onclick="addStreamer()">Add streamer</button> <span class="muted small">Then press Save. The next clip run starts clipping them.</span></details></div></section>

  <section><h2>Posting slots</h2><div class="panel tablewrap"><table class="edit"><tr><th>Slot</th><th>Name shown here</th><th>Upload-Post profile</th><th>What it posts</th></tr>
    ${Object.values(P).map(p => `<tr><td><code>${p.name}</code></td><td><input value="${esc(label(p.name))}" onchange="setLabel('${p.name}',this.value)"></td>
      <td><input value="${esc(p.user)}" onchange="setProfile('${p.name}','upload_user',this.value)" style="max-width:140px"></td>
      <td class="small">${p.kind === "clips" ? esc(p.streamers.join(", ")) || "—" : p.kind}</td></tr>`).join("")}</table>
    <p class="muted small">Times, platforms, pause and approval are in <a href="#schedule">Schedule</a>; direct posting per platform in <a href="#accounts">Accounts</a>.</p></div></section>

  <section><h2>AI</h2><div class="panel grid3">
    <label class="field"><span>Order to try</span><select onchange="setCfg('llm.order', this.value.split(','))">${["gemini,groq,claude", "gemini,claude", "gemini", "claude,gemini"].map(o => `<option ${String(llm.order || ["gemini", "groq", "claude"]) === o ? "selected" : ""} value="${o}">${o.replace(",", " → ")}</option>`).join("")}</select></label>
    <label class="field" style="grid-column:span 2"><span>Gemini models, best first</span><input value="${esc((llm.gemini_models || ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]).join(", "))}" onchange="setCfg('llm.gemini_models', this.value.split(',').map(x=>x.trim()).filter(Boolean))"><em>Change these when Google releases new models.</em></label>
  </div></section>

  <section><h2>Clips</h2><div class="panel grid3">
    ${num("clip_min_seconds", "Shortest clip (s)")}${num("clip_max_seconds", "Longest clip (s)", 1, "Shorter clips get watched to the end more.")}${num("clips_per_vod", "Clips per stream")}
    ${num("max_clip_age_hours", "Drop clips older than (h)")}${num("hook_ab_share", "Share using hook B", 0.1, "0 = never, 1 = always")}${num("posting.window_minutes", "Posting window (min)", 5, "How late a run may still post a slot.")}
    ${num("recycle.min_views", "Re-post winners from (views)", 500)}${num("recycle.after_hours", "Re-post after (h)")}${num("recycle.max_per_day", "Re-posts per day")}
  </div></section>

  <section><h2>Advanced</h2><div class="panel">
    <p class="small">Everything above is saved in <code>studio.json</code> and wins over the base file <code>config.yaml</code>. You can also edit the base file directly.</p>
    <div class="row"><button onclick="openYaml()">Edit config.yaml</button><a class="btnlink" href="https://github.com/${REPO}/blob/${BRANCH}/studio.json" target="_blank" rel="noopener">View studio.json ↗</a><a class="btnlink" href="https://github.com/${REPO}" target="_blank" rel="noopener">Code ↗</a></div>
    <div id="yaml"></div></div></section>`;
};
const saveBar = () => `<div class="savebar"><span>You have unsaved changes.</span><button class="primary" onclick="saveStudio()">Save changes</button><button onclick="S.dirty=false;boot()">Discard</button></div>`;
window.setCfg = (path, v) => {
  const st = S.data.studio; st.config ||= {}; const ks = path.split("."); let o = st.config;
  ks.slice(0, -1).forEach(k => { o = (o[k] ||= {}); }); o[ks.at(-1)] = v;
  let c = S.data.cfg; ks.slice(0, -1).forEach(k => { c = (c[k] ||= {}); }); if (v === null) delete c[ks.at(-1)]; else c[ks.at(-1)] = v;
  S.dirty = true; render();
};
window.setStreamer = (n, k, v) => {
  const st = S.data.studio, nw = (st.streamers_new || []).find(x => x.name === n);
  if (nw) { if (v === null) delete nw[k]; else nw[k] = v; }
  else { st.streamers ||= {}; (st.streamers[n] ||= {})[k] = v; }
  const s = S.data.cfg.streamers.find(x => x.name === n); if (s) s[k] = v;
  S.data.profiles = profilesOf(S.data.cfg); S.dirty = true; render();
};
window.setProfile = (n, k, v) => { const st = S.data.studio; st.profiles ||= {}; (st.profiles[n] ||= {})[k] = v; S.data.cfg.posting.profiles[n][k] = v; S.data.profiles = profilesOf(S.data.cfg); S.dirty = true; render(); };
window.setLabel = (n, v) => { const st = S.data.studio; st.labels ||= {}; st.labels[n] = v.trim() || n; S.dirty = true; render(); };
window.addStreamer = () => {
  const name = $("#ns_name").value.trim().toLowerCase().replace(/[^a-z0-9_]/g, ""), url = $("#ns_url").value.trim();
  if (!name || !url) return toast("Add a short name and the channel link");
  if (S.data.cfg.streamers.some(s => s.name === name)) return toast("That name is already used");
  const lang = $("#ns_lang").value, s = { name, url, profile: $("#ns_prof").value, credit: $("#ns_credit").value.trim() || name,
    queue_target: 3, notify: false, ...(lang === "sr" ? { language: "sr", whisper_model: "base", tag: "", tags: $("#ns_tags").value.trim(), focus: "(any game, IRL or just chatting)" } : { hashtags: $("#ns_tags").value.trim() }) };
  const st = S.data.studio; (st.streamers_new ||= []).push(s); S.data.cfg.streamers.push(Object.assign({}, s));
  S.data.profiles = profilesOf(S.data.cfg); S.dirty = true; toast("Added. Press Save changes."); render();
};
window.setUsers = async list => {
  const r = await cs("/users", { method: "PUT", body: JSON.stringify({ users: list.filter(Boolean) }) });
  if (r.error) return toast(r.error, 4000); S.status.users = r.users; toast("Saved"); render();
};
window.openYaml = async () => {
  const el = $("#yaml"); el.innerHTML = '<p class="muted">Loading…</p>';
  const cur = await api(`repos/${REPO}/contents/config.yaml?ref=${BRANCH}`);
  S.yamlSha = cur.sha; const text = decodeURIComponent(escape(atob(cur.content.replace(/\n/g, ""))));
  el.innerHTML = `<textarea id="yamltext" spellcheck="false">${esc(text)}</textarea><div class="row"><button class="primary" onclick="saveYaml()">Save config.yaml</button><span id="yamlmsg" class="muted small"></span></div>`;
};
window.saveYaml = async () => {
  const text = $("#yamltext").value;
  try { jsyaml.load(text); } catch (e) { $("#yamlmsg").textContent = "Not saved: " + e.message.split("\n")[0]; return; }
  try {
    await api(`repos/${REPO}/contents/config.yaml`, { method: "PUT", body: JSON.stringify({ message: "Clip Studio: edit config.yaml", branch: BRANCH, sha: S.yamlSha,
      content: btoa(unescape(encodeURIComponent(text))) }) });
    toast("config.yaml saved"); boot();
  } catch (e) { $("#yamlmsg").textContent = "Not saved: " + e.message; }
};
async function loadStatus() { if (!S.apiUrl || !S.session) return; try { S.status = await cs("/status"); } catch { S.status = {}; } }
