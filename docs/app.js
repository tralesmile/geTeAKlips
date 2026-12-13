/* Clip Studio — manage the clipping bot (github.com/tralesmile/geTeAKlips) from the web.
   No server: reads the repo's data files, writes studio.json and starts workflows
   through the GitHub API with your own token (kept only in this browser). */
const REPO = "tralesmile/geTeAKlips", BRANCH = "main", TZ = "Europe/Skopje";
const PLAT = { tiktok: ["TT", "tt"], instagram: ["IG", "ig"], youtube: ["YT", "yt"] };
const COLORS = ["#ffd60a", "#4cc9f0", "#ff7ad9", "#3ddc97", "#ffb347", "#a78bfa", "#ff6b6b", "#8ad1c2", "#c0c0c0"];
const S = { token: localStorage.getItem("cs_token") || "", data: null, assets: null, studioSha: null };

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
  if (S.token) headers.Authorization = `Bearer ${S.token}`;
  const r = await fetch(`https://api.github.com/${path}`, Object.assign({}, opts, { headers }));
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
  const [cfgText, studio, stats, posts, queue, posting, memes, betting] = await Promise.all([
    getFile("config.yaml"), getJSON("studio.json", {}), getJSON("state/stats.json", { posts: [] }),
    getJSON("state/posts.json", []), getJSON("state/queue.json", null), getJSON("state/posting.json", {}),
    getJSON("state/memes.json", []), getJSON("state/betting.json", { tips: [] })]);
  const cfg = jsyaml.load(cfgText);
  applyStudio(cfg, studio);
  const statsBy = Object.fromEntries((stats.posts || []).map(p => [p.name + "|" + p.posted_at, p]));
  const allPosts = (Array.isArray(posts) ? posts : posts.posts || []).map(p => Object.assign({}, p, statsBy[p.name + "|" + p.posted_at] || {}));
  S.data = { cfg, studio, stats, posts: allPosts, queue, posting, memes, betting, profiles: profilesOf(cfg) };
}
function applyStudio(cfg, studio) {
  const profs = cfg.posting.profiles;
  for (const [n, o] of Object.entries(studio.profiles || {}))
    if (profs[n]) for (const k of ["times", "platforms", "paused"]) if (k in o) profs[n][k] = o[k];
  for (const st of cfg.streamers) { const o = (studio.streamers || {})[st.name]; if (o && "paused" in o) st.paused = o.paused; }
}
function profilesOf(cfg) {
  const out = {}, posting = cfg.posting;
  for (const [n, p] of Object.entries(posting.profiles)) {
    out[n] = { name: n, kind: p.kind || "clips", paused: !!p.paused, platforms: p.platforms || posting.platforms || [],
      times: p.times || posting.times || [], streamers: [...(p.streamers || [])], mirror: p.mirror || null, user: p.upload_user || n };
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
views.overview = () => {
  const r7 = rows(7), d = S.data, P = d.profiles;
  const total = r7.reduce((a, x) => a + x.views, 0), posts7 = new Set(r7.map(x => x.post.name + x.post.posted_at)).size;
  const best = [...r7].sort((a, b) => b.views - a.views)[0];
  // per-day stacked by account (14 days)
  const r14 = rows(14), days = [], byAcc = {};
  for (let i = 13; i >= 0; i--) days.push(localParts(now() - i * 86400).day);
  for (const x of r14) { const k = localParts(x.post.posted_at).day; (byAcc[x.account] ||= {})[k] = ((byAcc[x.account] || {})[k] || 0) + x.views; }
  const accs = Object.keys(byAcc).sort((a, b) => sum(byAcc[b]) - sum(byAcc[a]));
  const memes = d.memes.slice(-7).filter(m => m.views != null), memeAvg = memes.length ? Math.round(memes.reduce((a, m) => a + m.views, 0) / memes.length) : 0;
  const tips = d.betting.tips.filter(t => t.won === true || t.won === false).slice(-15), won = tips.filter(t => t.won).length;
  return `
  <h1>Overview</h1><div class="sub">Last 7 days · data updated ${d.stats.updated ? ago(d.stats.updated) : "—"}</div>
  ${!S.token ? `<div class="banner">Read-only mode. Add your GitHub token in <a href="#settings">Control</a> to change schedules, delete clips and start runs.</div>` : ""}
  <div class="grid kpis">
    ${kpi(fmt(total), "views (7 days)")}${kpi(posts7, "posts (7 days)")}${kpi(fmt(posts7 ? Math.round(total / posts7) : 0), "avg views / post")}
    ${kpi(best ? fmt(best.views) : "—", "best post", best ? `<div class="muted t" style="font-size:12px">${esc(best.post.hook || "")}</div>` : "")}
  </div>
  <h2>Views per day</h2>
  <div class="card">${stackChart(days, accs, byAcc)}<div class="row" style="margin-top:8px">${accs.map((a, i) => `<span class="row" style="gap:4px;font-size:12px"><span class="dot" style="background:${COLORS[i % COLORS.length]}"></span>${esc(accLabel(a))}</span>`).join("")}</div></div>
  <h2>Accounts</h2>
  <div class="grid cards">
    ${Object.values(P).map(p => {
      const mine = r7.filter(x => x.account === p.name), v = mine.reduce((a, x) => a + x.views, 0);
      return `<div class="card"><div class="spread"><b>${esc(label(p.name))}</b><span class="pill ${p.paused ? "off" : "on"}">${p.paused ? "paused" : "active"}</span></div>
      <div class="row" style="margin:6px 0">${p.platforms.map(pl => platPill(pl)).join("")} <span class="muted" style="font-size:12px">${p.kind}</span></div>
      <div class="spread"><div><div class="big">${fmt(mine.length ? Math.round(v / mine.length) : 0)}</div><div class="muted" style="font-size:12px">avg views · ${mine.length} posts</div></div>
      <div class="right"><div><b>${nextSlot(p.times)}</b></div><div class="muted" style="font-size:12px">next post${p.kind === "clips" ? ` · ${queueFor(p).length} queued` : ""}</div></div></div></div>`;
    }).join("")}
    <div class="card"><b>yugoslovenko memes</b><div class="big" style="margin-top:6px">${fmt(memeAvg)}</div><div class="muted" style="font-size:12px">avg views, last ${memes.length} memes</div></div>
    <div class="card"><b>tipsterko record</b><div class="big" style="margin-top:6px">${won}/${tips.length}</div><div class="muted" style="font-size:12px">last ${tips.length} settled tips · ${tips.map(t => t.won ? "✅" : "❌").join("")}</div></div>
  </div>
  <h2>Top posts (7 days)</h2>
  <div class="card list">${[...r7].sort((a, b) => b.views - a.views).slice(0, 8).map(postItem).join("") || '<p class="muted">No posts yet.</p>'}</div>`;
};
const sum = o => Object.values(o).reduce((a, b) => a + b, 0);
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
      svg += `<rect x="${i * bw + 3}" y="${y}" width="${bw - 6}" height="${h}" fill="${COLORS[j % COLORS.length]}" rx="2"><title>${esc(accLabel(k))}: ${v}</title></rect>`;
    });
    if (tot[i]) svg += `<text x="${i * bw + bw / 2}" y="${y - 3}" fill="#8a93a8" font-size="10" text-anchor="middle">${fmt(tot[i])}</text>`;
    svg += `<text x="${i * bw + bw / 2}" y="${H - 6}" fill="#8a93a8" font-size="10" text-anchor="middle">${d.slice(8)}</text>`;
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
  return `<h1>Queue</h1><div class="sub">${q.clips.length} clips waiting · list updated ${ago(q.updated)}</div>
  <div class="filters">
    <select onchange="S.qf.acc=this.value;render()"><option value="">All accounts</option>${Object.values(P).filter(p => p.kind === "clips").map(p => `<option value="${p.name}" ${f.acc === p.name ? "selected" : ""}>${esc(label(p.name))}</option>`).join("")}</select>
    <select onchange="S.qf.st=this.value;render()"><option value="">All streamers</option>${streamers.map(s => `<option ${f.st === s ? "selected" : ""}>${s}</option>`).join("")}</select>
  </div>
  <div class="grid cards">${clips.slice(0, S.qmore || 12).map(c => `
    <div class="card clip"><video src="${esc(c.url)}" preload="metadata" controls playsinline></video>
      <div class="hook">${esc(c.hook || c.name)}</div>
      <div class="muted" style="font-size:13px">${esc(c.caption || "")}</div>
      <div class="muted" style="font-size:12px">${esc(c.streamer)} · made ${c.made_at ? ago(c.made_at) : "?"}</div>
      <div class="row">${goes(c).map(p => `<button class="small" onclick="postClip('${esc(c.name)}','${p.name}')">▶ Post now → ${esc(label(p.name))}</button>`).join("")}
      <button class="small danger" onclick="delClip('${esc(c.name)}')">🗑 Delete</button></div>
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
    const body = JSON.stringify(S.data.studio, null, 2) + "\n";
    await api(`repos/${REPO}/contents/studio.json`, { method: "PUT", body: JSON.stringify({
      message: "Clip Studio: schedule/settings change", branch: BRANCH, sha: cur?.sha,
      content: btoa(unescape(encodeURIComponent(body))) }) });
    S.dirty = false; toast("Saved ✓ Applies from the next run"); render();
  } catch (e) { toast("Save failed: " + e.message, 5000); }
};

views.posts = () => {
  const f = S.pf || (S.pf = { acc: "", pl: "", days: 7, sort: "new", q: "" });
  let r = rows(+f.days);
  if (f.acc) r = r.filter(x => x.account === f.acc);
  if (f.pl) r = r.filter(x => x.platform === f.pl);
  if (f.q) r = r.filter(x => ((x.post.hook || "") + x.post.streamer).toLowerCase().includes(f.q.toLowerCase()));
  r.sort(f.sort === "views" ? (a, b) => b.views - a.views : (a, b) => b.post.posted_at - a.post.posted_at);
  const accs = [...new Set(rows(+f.days).map(x => x.account))];
  const tv = r.reduce((a, x) => a + x.views, 0);
  return `<h1>Posts</h1><div class="sub">${r.length} posts · ${fmt(tv)} views · ${fmt(r.length ? Math.round(tv / r.length) : 0)} avg</div>
  <div class="filters">
    <select onchange="S.pf.days=this.value;render()">${[1, 3, 7, 14, 30, 9999].map(d => `<option value="${d}" ${+f.days === d ? "selected" : ""}>${d === 9999 ? "All time" : d === 1 ? "Today" : "Last " + d + " days"}</option>`).join("")}</select>
    <select onchange="S.pf.acc=this.value;render()"><option value="">All accounts</option>${accs.map(a => `<option value="${esc(a)}" ${f.acc === a ? "selected" : ""}>${esc(accLabel(a))}</option>`).join("")}</select>
    <select onchange="S.pf.pl=this.value;render()"><option value="">All platforms</option>${Object.keys(PLAT).map(p => `<option value="${p}" ${f.pl === p ? "selected" : ""}>${p}</option>`).join("")}</select>
    <select onchange="S.pf.sort=this.value;render()"><option value="new">Newest</option><option value="views" ${f.sort === "views" ? "selected" : ""}>Most views</option></select>
    <input placeholder="Search…" value="${esc(f.q)}" onchange="S.pf.q=this.value;render()">
  </div>
  <div class="card list">${r.slice(0, 200).map(postItem).join("") || '<p class="muted">No posts.</p>'}</div>`;
};

views.settings = () => `
  <h1>Control</h1><div class="sub">Start runs and connect your GitHub token.</div>
  <h2>Run now</h2>
  <div class="grid cards">
    ${runBtn("post.yml", "📤 Post what's due now", {})}
    ${runBtn("make-clips.yml", "🎬 Make clips now", {})}
    ${runBtn("stats.yml", "📈 Refresh view stats", {})}
    ${runBtn("compile.yml", "🏆 YouTube Top 3 now", { force: "1" })}
    ${runBtn("meme-now.yml", "😂 Post a meme now", { mode: "relatable" })}
    ${runBtn("tip-now.yml", "⚽ Post a tip now", {})}
    ${runBtn("pink-now.yml", "⭐ Process Pinkove Zvezde", {})}
  </div>
  <p class="muted" style="font-size:13px">Pinkove Zvezde episodes: upload the video file <a href="https://github.com/${REPO}/releases/tag/pink-inbox" target="_blank">to the inbox</a>, then press “Process Pinkove Zvezde”.</p>
  <h2>Recent runs</h2><div class="card list" id="runs"><p class="muted">Loading…</p></div>
  <h2>GitHub token</h2>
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
  </div>`;
const runBtn = (wf, text, inputs) => `<button class="card" style="text-align:left" onclick='runWf("${wf}",${JSON.stringify(inputs)})'>${text}</button>`;
window.runWf = async (wf, inputs) => {
  if (!needToken()) return;
  try { await api(`repos/${REPO}/actions/workflows/${wf}/dispatches`, { method: "POST", body: JSON.stringify({ ref: BRANCH, inputs }) }); toast("Started ✓ (takes a few minutes)"); setTimeout(loadRuns, 4000); }
  catch (e) { toast("Failed: " + e.message, 5000); }
};
window.postClip = (name, profile) => runWf("post.yml", { force: true, profile, clip: name });
window.delClip = async name => {
  if (!needToken() || !confirm("Delete this clip from the queue?")) return;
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
function needToken() { if (S.token) return true; toast("Add your GitHub token in Control first"); location.hash = "#settings"; return false; }

/* ---------- router ---------- */
function render() {
  const tab = (location.hash || "#overview").slice(1);
  document.querySelectorAll("a.tab").forEach(a => a.classList.toggle("on", a.dataset.tab === tab));
  if (!S.data) return;
  try { $("#view").innerHTML = (views[tab] || views.overview)(); }
  catch (e) { $("#view").innerHTML = `<p class="muted">Error: ${esc(e.message)}</p>`; console.error(e); }
  if (tab === "settings") loadRuns();
}
async function boot() {
  try { await load(); } catch (e) { $("#view").innerHTML = `<p>Couldn't load data: ${esc(e.message)}</p>`; return; }
  render();
}
window.addEventListener("hashchange", render);
boot();
