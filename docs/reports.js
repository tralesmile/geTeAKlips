/* Clip Studio → Reports: dashboards over the long-term history (clipper/history.py, clipper/periodic.py).
   Pages: Growth · Accounts · Content · Timing · Production · Health · Audience · AI team · Tests · Tips · Goals · Reports.
   Data: state/history/* (daily.json, posts-YYYY-MM.json, accounts.json, audience.json, alerts.json, reports/),
   plus data the app already loads (queue, posts, betting, agents). All numbers are computed here in the browser. */

const RP_PAGES = [["growth", "Growth"], ["accounts", "Accounts"], ["content", "Content"], ["timing", "Timing"],
  ["production", "Production"], ["health", "Health"], ["audience", "Audience"], ["team", "AI team"],
  ["tests", "Tests"], ["tips", "Tips"], ["goals", "Goals"], ["reports", "Reports"]];
const RP = { page: "growth", days: 30, acc: "", rep: null, data: null, loading: false };
const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

async function loadReportData() {
  const months = [], d = new Date();
  for (let i = 0; i < 4; i++) { const m = new Date(d.getFullYear(), d.getMonth() - i, 1); months.push(`${m.getFullYear()}-${String(m.getMonth() + 1).padStart(2, "0")}`); }
  const [daily, accs, audience, alerts, index, digest, ...posts] = await Promise.all([
    getJSON("state/history/daily.json", []), getJSON("state/history/accounts.json", { accounts: {} }),
    getJSON("state/history/audience.json", {}), getJSON("state/history/alerts.json", []),
    getJSON("state/history/reports/index.json", []), getJSON("state/agents/digest.json", {}),
    ...months.map(m => getJSON(`state/history/posts-${m}.json`, []))]);
  const archive = posts.flat();
  /* the archive is saved once or twice a day; add the newest view counts and posts the app already loaded */
  const byId = Object.fromEntries(archive.map(r => [r.id, r]));
  for (const p of S.data.posts) {
    const id = p.request_id || `${p.name}@${p.posted_at}`, r = byId[id];
    if (r) { if ((p.views || 0) > (r.views || 0)) Object.assign(r, { views: p.views, likes: p.likes, comments: p.comments, shares: p.shares, per_platform: p.per_platform || r.per_platform }); }
    else { const k = S.data.profiles[p.profile]?.kind; archive.push({ id, at: p.posted_at, slot: p.profile, user: p.user, kind: !k || k === "clips" ? "clip" : k, streamer: p.streamer, hook: p.hook || p.title || "", hook_style: p.hook_style, layout: p.layout, source: p.source, recycled: !!p.recycled_from, platforms: p.platforms || [], per_platform: p.per_platform || {}, views: p.views || 0, likes: p.likes || 0, comments: p.comments || 0, shares: p.shares || 0 }); }
  }
  for (const m of S.data.memes || []) {
    const id = m.request_id || `meme@${m.posted_at}`, r = byId[id];
    if (r) r.views = Math.max(r.views || 0, m.views || 0);
    else if (m.posted_at) archive.push({ id, at: m.posted_at, slot: m.profile || "tips", user: m.user || "tips", kind: `meme:${m.format || "meme"}`, hook: m.topic || m.title || "", platforms: m.platforms || ["instagram"], per_platform: {}, views: m.views || 0, likes: m.likes || 0, comments: 0, shares: 0 });
  }
  archive.sort((a, b) => a.at - b.at);
  return { daily, accounts: accs.accounts || {}, audience, alerts, index, digest, archive, loaded: now() };
}
async function rpEnsure() {
  if (RP.data || RP.loading) return;
  RP.loading = true;
  try { RP.data = await loadReportData(); } catch (e) { RP.data = { error: String(e) }; }
  RP.loading = false; render();
}

/* ---------- small helpers ---------- */
const med = xs => { if (!xs.length) return 0; const s = [...xs].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : Math.round((s[m - 1] + s[m]) / 2); };
const tot = xs => xs.reduce((a, b) => a + (b || 0), 0);
const pct = (a, b) => !b ? (a ? "new" : "—") : `${a >= b ? "+" : ""}${Math.round(100 * (a - b) / b)}%`;
const trendCls = (a, b) => !b ? "" : a > b * 1.15 ? "up" : a < b * 0.85 ? "down" : "";
const accName = k => (RP.data.accounts[k] || {}).name || k;
const accKeys = () => Object.keys(RP.data.accounts).sort((a, b) => accName(a).localeCompare(accName(b)));
const pv = (r, pl) => +(((r.per_platform || {})[pl] || {}).views ?? ((r.platforms || []).length <= 1 ? r.views : 0)) || 0;
const eng = r => (r.likes || 0) + (r.comments || 0) + (r.shares || 0);
const inDays = (days, from = 0) => RP.data.archive.filter(r => r.at >= now() - (days + from) * 86400 && r.at < now() - from * 86400);
/* one row per (post, platform) so every number belongs to exactly one account */
const perAcc = rows => rows.flatMap(r => (r.platforms || []).map(pl => ({ ...r, acc: `${r.user || r.slot}/${pl}`, pl, v: pv(r, pl) })));

function bars(rows, opt = {}) {      // rows: [{label, value, sub, color}]
  const max = Math.max(1, ...rows.map(r => r.value));
  return `<div class="rbars">${rows.map((r, i) => `<div class="rbar"><div class="rl">${r.label}</div>
    <div class="rt"><div class="rf" style="width:${Math.max(1, 100 * r.value / max)}%;background:${r.color || COLORS[(opt.color ?? i) % COLORS.length]}"></div></div>
    <div class="rv">${opt.fmt ? opt.fmt(r.value) : fmt(r.value)}${r.sub ? `<span class="muted"> ${r.sub}</span>` : ""}</div></div>`).join("") || '<p class="muted">No data yet.</p>'}</div>`;
}

function lineChart(series, labels) {   // series: [{name, values[], color}]
  const W = Math.max(300, Math.min(700, innerWidth - 66)), H = 190, P = 34, all = series.flatMap(s => s.values.filter(v => v != null));
  if (!all.length || labels.length < 2) return '<p class="muted">Not enough days yet. The history started on 21 Dec 2026; this fills in day by day.</p>';
  const max = Math.max(...all), min = Math.min(0, ...all), x = i => P + (W - P - 6) * i / (labels.length - 1), y = v => H - P - (H - P - 8) * (v - min) / Math.max(1, max - min);
  let svg = `<svg class="chart" viewBox="0 0 ${W} ${H}" style="height:auto">`;
  [0, .5, 1].forEach(t => { const v = min + (max - min) * t; svg += `<line x1="${P}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="2" y="${y(v) + 4}" font-size="10" fill="var(--muted)">${fmt(Math.round(v))}</text>`; });
  series.forEach((s, j) => {
    const pts = s.values.map((v, i) => v == null ? null : `${x(i)},${y(v)}`).filter(Boolean);
    if (pts.length) svg += `<polyline fill="none" stroke="${s.color || COLORS[j % COLORS.length]}" stroke-width="2" points="${pts.join(" ")}"/>`;
  });
  const step = Math.ceil(labels.length / (W < 500 ? 5 : 8));
  labels.forEach((l, i) => { if (i % step === 0) svg += `<text x="${x(i)}" y="${H - 8}" font-size="10" text-anchor="middle" fill="var(--muted)">${esc(l.slice(5))}</text>`; });
  svg += "</svg>";
  const legend = series.length > 1 ? `<div class="row" style="margin-top:6px;flex-wrap:wrap">${series.map((s, j) => `<span class="row" style="gap:4px;font-size:12px"><span class="dot" style="background:${s.color || COLORS[j % COLORS.length]}"></span>${esc(s.name)}</span>`).join("")}</div>` : "";
  return svg + legend;
}

let RP_TABLES = {};
function table(id, cols, rows) {     // cols: [[key, title, fmtFn?]], rows: objects; with CSV download
  RP_TABLES[id] = { cols, rows };
  return `<div class="rtable"><table><thead><tr>${cols.map(c => `<th>${c[1]}</th>`).join("")}</tr></thead><tbody>
    ${rows.map(r => `<tr>${cols.map(c => `<td>${c[2] ? c[2](r[c[0]], r) : esc(r[c[0]] ?? "")}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="${cols.length}" class="muted">No data yet.</td></tr>`}
    </tbody></table></div><div class="right" style="margin-top:6px"><button class="small ghost" onclick="rpCSV('${id}')">⬇ Download CSV</button></div>`;
}
window.rpCSV = id => {
  const t = RP_TABLES[id]; if (!t) return;
  const cell = v => { const s = typeof v === "object" && v ? JSON.stringify(v) : String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const csv = [t.cols.map(c => cell(c[1])).join(","), ...t.rows.map(r => t.cols.map(c => cell(r[c[0]])).join(","))].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" }));
  a.download = `clipstudio-${id}-${localParts(now()).day}.csv`; a.click();
};

const periodPicker = () => `<div class="rpnav">${[7, 30, 90].map(d => `<button class="rpchip ${RP.days === d ? "on" : ""}" onclick="rpSet('days',${d})">${d} days</button>`).join("")}</div>`;
const accPicker = (allLabel = "All accounts") => `<select onchange="rpSet('acc',this.value)"><option value="">${allLabel}</option>${accKeys().map(k => `<option value="${k}" ${RP.acc === k ? "selected" : ""}>${esc(accName(k))}</option>`).join("")}</select>`;
window.rpSet = (k, v) => { RP[k] = v; render(); };
window.rpPage = p => { RP.page = p; RP.rep = null; render(); window.scrollTo(0, 0); };
window.rpReload = async () => { RP.data = null; await rpEnsure(); };

/* ---------- pages ---------- */
const RPV = {};

function platformSeries() {          // 30 days of daily views/reach per account, straight from the platforms
  const A = RP.data.audience, keys = accKeys().filter(k => (A[k]?.timeseries?.points || []).some(p => +p.value));
  if (!keys.length) return "";
  const dates = [...new Set(keys.flatMap(k => A[k].timeseries.points.map(p => p.date)))].sort();
  const val = (k, d) => { const p = A[k].timeseries.points.find(x => x.date === d); return p ? +p.value : null; };
  const totals = keys.map(k => ({ k, t: tot(A[k].timeseries.points.map(p => +p.value)) })).sort((a, b) => b.t - a.t);
  return `<h2>Daily views / reach per account (30 days, from the platforms)</h2><div class="card">${lineChart(totals.slice(0, 8).map(x => ({ name: accName(x.k) + (A[x.k].timeseries.metric === "reach" ? " (reach)" : ""), values: dates.map(d => val(x.k, d)) })), dates)}
    <details><summary class="muted">30-day totals</summary>${bars(totals.map(x => ({ label: esc(accName(x.k)), value: x.t, sub: A[x.k].timeseries.metric })))}</details></div>`;
}

RPV.growth = () => {
  const D = RP.data, days = D.daily.slice(-90), labels = days.map(d => d.date);
  const last = days[days.length - 1] || {}, wk = days[days.length - 8], mo = days[days.length - 31];
  const fol = d => d ? tot(Object.values(d.accounts || {}).map(a => a.followers)) : 0;
  const keys = accKeys().filter(k => days.some(d => (d.accounts || {})[k]?.followers != null));
  /* views earned by posts, by posting day (from the archive, all months loaded) */
  const byDay = {};
  for (const r of D.archive) { const k = localParts(r.at).day; byDay[k] = (byDay[k] || 0) + r.views; }
  const vDays = Object.keys(byDay).sort().slice(-RP.days), v7 = tot(inDays(7).map(r => r.views)), v7p = tot(inDays(7, 7).map(r => r.views));
  return `<div class="grid kpis">
    ${kpi(fmt(fol(last)), "followers now (all accounts)", wk ? `<div class="muted" style="font-size:12px">${pct(fol(last), fol(wk))} in 7 days</div>` : "")}
    ${kpi(fmt(v7), "views on last 7 days' posts", `<div class="muted" style="font-size:12px">${pct(v7, v7p)} vs the week before</div>`)}
    ${kpi(inDays(7).length, "posts in 7 days", `<div class="muted" style="font-size:12px">${inDays(7, 7).length} the week before</div>`)}
    ${kpi(mo ? (fol(last) - fol(mo) >= 0 ? "+" : "") + fmt(fol(last) - fol(mo)) : "—", "followers in 30 days")}
  </div>
  <h2>Views per day ${periodPicker()}</h2><div class="card">${lineChart([{ name: "views", values: vDays.map(d => byDay[d]) }], vDays)}
    <div class="muted" style="font-size:12px;margin-top:6px">Views that posts made on each day have got so far.</div></div>
  ${platformSeries()}
  <h2>Followers per account</h2><div class="card">${lineChart(keys.map(k => ({ name: accName(k), values: days.map(d => (d.accounts || {})[k]?.followers ?? null) })), labels)}</div>
  <h2>Followers table</h2><div class="card">${table("followers", [["name", "Account"], ["now", "Followers", fmt], ["d1", "1 day", v => v == null ? "—" : (v >= 0 ? "+" : "") + v], ["d7", "7 days", v => v == null ? "—" : (v >= 0 ? "+" : "") + v], ["d30", "30 days", v => v == null ? "—" : (v >= 0 ? "+" : "") + v], ["views", "Profile views (30 d)", fmt]],
    accKeys().map(k => { const f = d => d ? (d.accounts || {})[k]?.followers : null, n = f(last); const diff = d => n != null && f(d) != null ? n - f(d) : null;
      return { name: accName(k), now: n ?? "—", d1: diff(days[days.length - 2]), d7: diff(wk), d30: diff(mo), views: (last.accounts || {})[k]?.views ?? "—" }; }).filter(r => r.now !== "—").sort((a, b) => b.now - a.now))}</div>`;
};

function scoreRows(days) {
  const cur = perAcc(inDays(days)), prev = perAcc(inDays(days, days)), D = RP.data, lastDay = D.daily[D.daily.length - 1] || {};
  return accKeys().map(k => {
    const a = D.accounts[k], c = cur.filter(r => r.acc === k), p = prev.filter(r => r.acc === k);
    const m = med(c.map(r => r.v)), pm = med(p.map(r => r.v)), views = tot(c.map(r => r.v));
    const best = c.sort((x, y) => y.v - x.v)[0];
    const verdict = !c.length ? (a.active ? "no posts" : "paused") : !p.length ? "new" : m > pm * 1.15 ? "growing" : m < pm * 0.85 ? "falling" : "flat";
    return { key: k, name: a.name, slots: a.slots.join(", "), active: a.active, posts: c.length, views, median: m, prev_median: pm,
      eng: views ? +(100 * tot(c.map(eng)) / views).toFixed(2) : 0, followers: (lastDay.accounts || {})[k]?.followers ?? "—",
      best: best ? `${best.hook || ""} (${fmt(best.v)})` : "", verdict };
  }).sort((a, b) => b.views - a.views);
}
const VERDICT = { growing: "on", flat: "", falling: "off", new: "", "no posts": "off", paused: "" };

RPV.accounts = () => {
  const rows = scoreRows(RP.days);
  return `<h2>Account scorecards ${periodPicker()}</h2><div class="muted" style="font-size:13px;margin-bottom:8px">Each account vs the ${RP.days} days before. Growing / falling = median views up or down more than 15%.</div>
  <div class="grid cards">${rows.map(r => `<div class="card"><div class="spread"><b>${esc(r.name)}</b><span class="pill ${VERDICT[r.verdict]}">${r.verdict}</span></div>
    <div class="muted" style="font-size:12px">${esc(r.slots)}</div>
    <div class="grid" style="grid-template-columns:repeat(3,1fr);gap:6px;margin-top:8px;font-size:13px">
      <div><div class="big" style="font-size:18px">${fmt(r.views)}</div><span class="muted">views</span></div>
      <div><div class="big" style="font-size:18px">${fmt(r.median)}</div><span class="muted">median${r.prev_median ? ` <span class="${trendCls(r.median, r.prev_median)}">${pct(r.median, r.prev_median)}</span>` : ""}</span></div>
      <div><div class="big" style="font-size:18px">${r.followers === "—" ? "—" : fmt(r.followers)}</div><span class="muted">followers</span></div></div>
    <div style="font-size:13px;margin-top:6px">${r.posts} posts · ${r.eng}% engagement</div>
    ${r.best ? `<div class="muted" style="font-size:12px;margin-top:4px">🏆 ${esc(r.best)}</div>` : ""}</div>`).join("")}</div>
  <h2>All accounts</h2><div class="card">${table("accounts", [["name", "Account"], ["posts", "Posts"], ["views", "Views", fmt], ["median", "Median", fmt], ["prev_median", "Median before", fmt], ["eng", "Engagement %"], ["followers", "Followers"], ["verdict", "Verdict"], ["best", "Best post"]], rows)}</div>`;
};

function groupStats(rows, keyFn) {
  const g = {};
  for (const r of rows) { const k = keyFn(r); if (k == null || k === "") continue; (g[k] ||= []).push(r); }
  return Object.entries(g).map(([k, xs]) => ({ k, posts: xs.length, median: med(xs.map(r => r.v ?? r.views)), views: tot(xs.map(r => r.v ?? r.views)), eng: +(100 * tot(xs.map(eng)) / Math.max(1, tot(xs.map(r => r.views)))).toFixed(2) }))
    .sort((a, b) => b.median - a.median);
}

RPV.content = () => {
  let rows = perAcc(inDays(RP.days));
  if (RP.acc) rows = rows.filter(r => r.acc === RP.acc);
  const KIND = { clip: "Clips", toon: "Cartoons", quiz: "Quizzes", wyr: "Would you rather", betting: "Tips" };
  const kn = k => k.startsWith("meme:") ? `Meme (${k.slice(5)})` : KIND[k] || k;
  const g = (title, id, list, fmtK = k => esc(k)) => `<h2>${title}</h2><div class="card">${bars(list.slice(0, 12).map(x => ({ label: fmtK(x.k), value: x.median, sub: `median · ${x.posts} posts` })))}
    <details><summary class="muted">Table</summary>${table(id, [["k", title], ["posts", "Posts"], ["median", "Median views", fmt], ["views", "Total views", fmt], ["eng", "Engagement %"]], list)}</details></div>`;
  const sorted = [...rows].sort((a, b) => b.v - a.v), postCols = [["hook", "Post"], ["acc", "Account", v => esc(accName(v))], ["kind", "Type"], ["v", "Views", fmt], ["likes", "Likes", fmt], ["at", "Posted", v => localParts(v).dm + " " + localParts(v).hm]];
  return `<div class="row" style="flex-wrap:wrap">${periodPicker()}${accPicker()}</div>
  <div class="muted" style="font-size:13px;margin:8px 0">${rows.length} posts. Ranked by median views, so one lucky post doesn't win a whole group.</div>
  ${g("By type", "type", groupStats(rows, r => r.kind || "clip"), kn)}
  ${g("By streamer", "streamer", groupStats(rows.filter(r => r.streamer), r => r.streamer))}
  ${g("By hook style (A/B test)", "hook", groupStats(rows.filter(r => r.hook_style), r => `${r.hook_style} · ${r.pl}`))}
  ${g("By layout", "layout", groupStats(rows.filter(r => r.layout), r => r.layout))}
  ${g("By source", "source", groupStats(rows.filter(r => r.source), r => r.source))}
  ${g("New vs reposted", "recycled", groupStats(rows.filter(r => (r.kind || "clip") === "clip"), r => r.recycled ? "reposted" : "new"))}
  <h2>Top 10 posts</h2><div class="card">${table("top", postCols, sorted.slice(0, 10))}</div>
  <h2>Bottom 10 posts</h2><div class="card">${table("bottom", postCols, sorted.filter(r => r.at < now() - 86400 * 2).slice(-10).reverse())}</div>`;
};

RPV.timing = () => {
  let rows = perAcc(inDays(RP.days)).filter(r => r.at < now() - 86400);
  if (RP.acc) rows = rows.filter(r => r.acc === RP.acc);
  const grid = {}, fmtHour = h => String(h).padStart(2, "0");
  for (const r of rows) {
    const d = new Date(new Date(r.at * 1000).toLocaleString("en-US", { timeZone: TZ }));
    const k = `${(d.getDay() + 6) % 7}|${d.getHours()}`; (grid[k] ||= []).push(r.v);
  }
  const hours = [...new Set(Object.keys(grid).map(k => +k.split("|")[1]))].sort((a, b) => ((a + 21) % 24) - ((b + 21) % 24));
  const cells = Object.values(grid).map(med), max = Math.max(1, ...cells);
  const byHour = groupStats(rows, r => fmtHour(localParts(r.at).hm.slice(0, 2)) + ":00").sort((a, b) => b.median - a.median);
  const aud = RP.acc && RP.data.audience[RP.acc]?.online_hours;
  return `<div class="row" style="flex-wrap:wrap">${periodPicker()}${accPicker()}</div>
  <h2>When posts do best (median views, Skopje time)</h2>
  <div class="card"><div class="heat" style="grid-template-columns:48px repeat(${hours.length},1fr)"><div></div>${hours.map(h => `<div class="hh">${fmtHour(h)}</div>`).join("")}
    ${DOW.map((dn, di) => `<div class="hd">${dn}</div>${hours.map(h => { const xs = grid[`${di}|${h}`]; const m = xs ? med(xs) : null;
      return `<div class="hc" title="${dn} ${fmtHour(h)}:00 · ${xs ? xs.length + " posts, median " + m : "no posts"}" style="background:${m == null ? "transparent" : `rgba(67,209,158,${0.12 + 0.88 * m / max})`}">${m == null ? "" : fmt(m)}</div>`; }).join("")}`).join("")}
  </div><div class="muted" style="font-size:12px;margin-top:6px">Darker = more views. Posts from the last 24 h are left out (still growing).</div></div>
  <h2>Best hours</h2><div class="card">${bars(byHour.slice(0, 10).map(x => ({ label: x.k, value: x.median, sub: `${x.posts} posts` })))}</div>
  ${aud && aud.length ? `<h2>When ${esc(accName(RP.acc))} followers are online (TikTok)</h2><div class="card">${bars(aud.map(h => ({ label: fmtHour(h.hour) + ":00", value: +h.followers_online || 0 })), { color: 4 })}</div>` : ""}`;
};

RPV.production = () => {
  const D = RP.data, dg = D.digest || {}, slots = dg.slots || {}, days = D.daily.slice(-30);
  const clipSlots = Object.entries(slots).filter(([, s]) => s.kind === "clips" && !s.paused);
  const log = S.data.posts.filter(p => p.posted_at >= now() - 14 * 86400), perDay = {};
  for (const p of log) { const d = localParts(p.posted_at).day; perDay[d] = (perDay[d] || 0) + 1; }
  const pd = Object.keys(perDay).sort();
  return `<div class="grid kpis">${kpi(dg.totals?.queue ?? "—", "clips waiting")}${kpi(dg.totals?.posts_24h ?? "—", "posts in 24 h")}
    ${kpi(clipSlots.filter(([, s]) => s.waiting_clips === 0).length, "clip slots with nothing waiting")}${kpi(dg.made_local ? dg.made_local.slice(11) : "—", "numbers from (today)")}</div>
  <h2>Clips waiting per account</h2><div class="card">${table("queue", [["slot", "Slot", v => esc(label(v))], ["waiting", "Waiting"], ["perday", "Posts / day"], ["left", "Days left", v => v === "∞" ? v : `<span class="${v < 1 ? "down" : ""}">${v}</span>`], ["posted", "Posted 24 h"], ["streamers", "Streamers"]],
    clipSlots.map(([k, s]) => ({ slot: k, waiting: s.waiting_clips, perday: (s.times || []).length, left: (s.times || []).length ? +(s.waiting_clips / s.times.length).toFixed(1) : "∞", posted: s.posted_24h, streamers: (s.streamers || []).join(", ") })).sort((a, b) => a.left - b.left))}</div>
  <h2>Posts per day (14 days)</h2><div class="card">${bars(pd.map(d => ({ label: d.slice(5), value: perDay[d] })), { color: 1 })}</div>
  <h2>Queue size per day</h2><div class="card">${lineChart([{ name: "queue", values: days.map(d => d.totals?.queue ?? null) }], days.map(d => d.date))}</div>
  <h2>All slots today</h2><div class="card">${table("slots", [["slot", "Slot", v => esc(label(v))], ["kind", "Type"], ["times", "Times"], ["posted", "Posted 24 h"], ["paused", "Paused"]],
    Object.entries(slots).map(([k, s]) => ({ slot: k, kind: s.kind, times: (s.times || []).join(" "), posted: s.posted_24h, paused: s.paused ? "yes" : "" })))}</div>`;
};

RPV.health = () => {
  const D = RP.data, days = D.daily.slice(-30), last = days[days.length - 1] || {};
  const jobs = Object.entries(last.jobs || {}).filter(([n]) => n !== "pages build and deployment")
    .map(([n, j]) => ({ job: n, ok: j.ok, failed: j.failed, rate: j.ok + j.failed ? Math.round(100 * j.ok / (j.ok + j.failed)) : 100, last: j.last })).sort((a, b) => b.failed - a.failed || a.job.localeCompare(b.job));
  const errs = Object.entries(last.errors || {}).sort((a, b) => b[1] - a[1]);
  return `<div class="grid kpis">${kpi(jobs.length ? Math.round(tot(jobs.map(j => j.rate)) / jobs.length) + "%" : "—", "jobs OK (24 h)")}${kpi(tot(jobs.map(j => j.failed)), "failed runs (24 h)")}
    ${kpi(last.totals?.errors ?? "—", "problems (24 h)")}${kpi(last.totals?.ai_quota_errors ?? "—", "AI quota errors (24 h)")}</div>
  <h2>Jobs, last 24 hours</h2><div class="card">${table("jobs", [["job", "Job"], ["ok", "OK"], ["failed", "Failed", v => v ? `<b class="down">${v}</b>` : 0], ["rate", "Success %"], ["last", "Last run", v => v ? `<a href="${esc(v.url)}" target="_blank">${esc(v.result || "")}</a> ${ago(Date.parse(v.at) / 1000)}` : "—"]], jobs)}</div>
  <h2>Problems by source (24 h)</h2><div class="card">${bars(errs.map(([k, v]) => ({ label: esc(k), value: v })), { color: 6 })}</div>
  <h2>Problems and AI quota per day</h2><div class="card">${lineChart([{ name: "problems", values: days.map(d => d.totals?.errors ?? null), color: COLORS[6] }, { name: "AI quota errors", values: days.map(d => d.totals?.ai_quota_errors ?? null), color: COLORS[3] }], days.map(d => d.date))}</div>
  <h2>Alerts sent</h2><div class="card list">${D.alerts.slice(-30).reverse().map(a => `<div class="item"><div class="main" style="font-size:13px">${esc(a.text)}</div><span class="muted" style="font-size:12px;white-space:nowrap">${ago(a.at)}</span></div>`).join("") || '<p class="muted">No alerts yet. You get a phone alert (once a day each) when an account\'s views halve, a clip slot runs empty, a job fails 3×, the AI quota runs out, or an account loses followers.</p>'}</div>`;
};

function demo(title, list, key) {           // list: [{<key>, percentage}] or {segment: count}
  let rows = Array.isArray(list) ? list.map(x => ({ label: esc(x[key]), value: Math.round(1000 * (+x.percentage || 0)) / 10 }))
    : Object.entries(list || {}).map(([k, v]) => ({ label: esc(k), value: +v || 0 }));
  if (!rows.length) return "";
  const total = Array.isArray(list) ? 100 : tot(rows.map(r => r.value));
  rows = rows.sort((a, b) => b.value - a.value).slice(0, 8).map(r => ({ ...r, value: Array.isArray(list) ? r.value : Math.round(1000 * r.value / Math.max(1, total)) / 10 }));
  return `<div><b style="font-size:13px">${title}</b>${bars(rows, { fmt: v => v + "%" })}</div>`;
}

RPV.audience = () => {
  const A = RP.data.audience, notes = S.data.studio.audience_notes || {};
  const keys = accKeys().filter(k => RP.data.accounts[k].active || A[k]);
  return `<div class="muted" style="font-size:13px;margin-bottom:8px">Who watches each account. TikTok comes from Upload-Post's audience data, Instagram from follower demographics (needs 100+ followers), YouTube adds watch time. Updated every evening and morning.</div>
  <div class="grid cards">${keys.map(k => { const a = A[k] || {}, f = a.followers || {}, m = (RP.data.daily[RP.data.daily.length - 1]?.accounts || {})[k] || {};
    const fd = (a.followers_daily || []).filter(x => x.new != null || x.lost != null).slice(-14);
    const g = f.gender ? Object.fromEntries(Object.entries(f.gender).map(([k, v]) => [{ F: "Female", M: "Male", U: "Unknown" }[k] || k, v])) : null;
    const has = (a.countries || []).length || Object.values(f).some(v => Object.keys(v || {}).length) || (a.online_hours || []).some(h => +h.followers_online);
    return `<div class="card"><div class="spread"><b>${esc(accName(k))}</b>${a.updated ? `<span class="muted" style="font-size:12px">${ago(a.updated)}</span>` : ""}</div>
    ${m.watch_min != null ? `<div style="font-size:13px;margin:6px 0">⏱ ${fmt(m.watch_min)} min watched · avg ${m.avg_view_s ?? "—"} s per view</div>` : ""}
    ${has ? `<div class="grid" style="gap:10px;margin-top:8px">${demo("Countries", a.countries, "country")}${demo("Age", a.ages, "age")}${demo("Gender", a.genders, "gender")}
      ${demo("Countries", f.country)}${demo("Age", f.age)}${demo("Gender", g)}${demo("Cities", (a.cities || []).length ? a.cities : f.city, "city")}</div>` : '<p class="muted" style="font-size:13px">No audience data yet.</p>'}
    ${(a.online_hours || []).some(h => +h.followers_online) ? `<div style="margin-top:8px"><b style="font-size:13px">When followers are online (hour)</b>${bars([...a.online_hours].sort((x, y) => y.followers_online - x.followers_online).slice(0, 6).map(h => ({ label: String(h.hour).padStart(2, "0") + ":00", value: +h.followers_online })), { color: 4 })}</div>` : ""}
    ${fd.some(x => x.new || x.lost) ? `<div style="font-size:13px;margin-top:8px"><b>Followers gained / lost (14 days)</b><div class="muted">${fd.map(x => `${x.date.slice(5)}: +${x.new ?? 0}/−${x.lost ?? 0}`).join(" · ")}</div></div>` : ""}
    <textarea placeholder="Your notes about this audience (what you see in the app, comments …)" style="margin-top:8px;width:100%" rows="2" onchange="rpNote('${k}',this.value)">${esc(notes[k] || "")}</textarea></div>`; }).join("")}</div>`;
};
window.rpNote = async (k, v) => { if (!needToken()) return; const st = S.data.studio; st.audience_notes = Object.assign({}, st.audience_notes || {}, { [k]: v }); await saveStudio(); };

RPV.team = () => {
  const A = S.data.agents || { proposals: [], log: [], ideas: [] }, team = (S.data.cfg.agents || {}).team || [];
  const week = now() - 7 * 86400;
  const rows = team.map(t => { const p = A.proposals.filter(x => x.by === t.id), l = A.log.filter(x => x.agent === t.id && x.at >= week);
    const ok = l.filter(x => x.kind === "done").length, fail = l.filter(x => x.kind === "fail").length;
    return { agent: `${t.emoji} ${t.name}`, runs: ok + fail, ok, fail, rate: ok + fail ? Math.round(100 * ok / (ok + fail)) : null, made: p.length,
      approved: p.filter(x => ["approved", "applied", "done"].includes(x.status)).length, rejected: p.filter(x => x.status === "rejected").length }; });
  const P = A.proposals, dec = P.filter(x => ["approved", "applied", "done", "rejected"].includes(x.status));
  return `<div class="grid kpis">${kpi(P.length, "suggestions made")}${kpi(dec.length ? Math.round(100 * P.filter(x => ["approved", "applied", "done"].includes(x.status)).length / dec.length) + "%" : "—", "approved by you")}
    ${kpi(P.filter(x => ["applied", "done"].includes(x.status)).length, "applied or built")}${kpi(A.ideas.length, "ideas in the bank")}</div>
  <h2>Each agent (last 7 days)</h2><div class="card">${table("agents", [["agent", "Agent"], ["runs", "Runs"], ["rate", "Success %", v => v == null ? "—" : v], ["fail", "Failed"], ["made", "Suggestions"], ["approved", "Approved"], ["rejected", "Rejected"]], rows)}</div>
  <h2>Applied and built</h2><div class="card list">${P.filter(x => ["applied", "done"].includes(x.status)).reverse().map(x => `<div class="item"><div class="main"><b>${esc(x.title)}</b><div class="muted" style="font-size:12px">${esc(x.result || x.why || "")}</div></div><span class="muted" style="font-size:12px">${x.done_at ? ago(x.done_at) : ""}</span></div>`).join("") || '<p class="muted">Nothing yet.</p>'}</div>
  <div class="right" style="margin-top:8px"><a href="#agents">Open the AI team →</a></div>`;
};

RPV.tests = () => {
  const exps = (S.data.cfg.reports || {}).experiments || [];
  const all = perAcc(RP.data.archive);
  const cards = exps.map(e => {
    const start = Date.parse(e.start) / 1000, mine = all.filter(r => (e.slots || []).includes(r.slot));
    const after = mine.filter(r => r.at >= start && r.at < now() - 86400), before = all.filter(r => r.acc === e.account && r.at < start && r.at >= start - 14 * 86400);
    const n14 = !e.judge_on && after.length >= 14;
    const m = med(after.map(r => r.v)), b = med(before.map(r => r.v)), left = e.judge_on ? Math.ceil((Date.parse(e.judge_on) / 1000 - now()) / 86400) : null;
    const goal = e.target_median ? (m >= e.target_median ? "on track" : "below target") : "";
    return `<div class="card"><div class="spread"><b>${esc(e.name)}</b>${left != null ? `<span class="pill ${left <= 0 ? "on" : ""}">${left <= 0 ? "judge now" : `judge in ${left} d`}</span>` : `<span class="pill ${n14 ? "on" : ""}">${n14 ? "judge now" : `${after.length}/14 posts`}</span>`}</div>
      <div class="muted" style="font-size:12px">${esc(e.note || "")}</div>
      <div class="grid" style="grid-template-columns:repeat(3,1fr);gap:6px;margin-top:8px;font-size:13px">
        <div><div class="big" style="font-size:18px">${after.length}</div><span class="muted">posts</span></div>
        <div><div class="big" style="font-size:18px">${fmt(m)}</div><span class="muted">median</span></div>
        <div><div class="big" style="font-size:18px">${before.length ? fmt(b) : "—"}</div><span class="muted">before (account)</span></div></div>
      ${goal ? `<div style="font-size:13px;margin-top:6px">${e.target_median ? `Target median ${fmt(e.target_median)}: <b class="${goal === "on track" ? "up" : "down"}">${goal}</b>` : ""}</div>` : ""}</div>`;
  });
  const hook = groupStats(perAcc(inDays(30)).filter(r => r.hook_style), r => `Hook ${r.hook_style} · ${r.pl}`);
  return `<div class="muted" style="font-size:13px;margin-bottom:8px">Running tests and when to judge them. Add or change tests in config.yaml → reports.experiments.</div>
  <div class="grid cards">${cards.join("") || '<p class="muted">No tests listed.</p>'}</div>
  <h2>Hook A/B test (30 days)</h2><div class="card">${bars(hook.map(x => ({ label: esc(x.k), value: x.median, sub: `${x.posts} posts` })))}</div>`;
};

RPV.tips = () => {
  const tips = (S.data.betting.tips || []).filter(t => t.won === true || t.won === false).sort((a, b) => String(a.date).localeCompare(String(b.date)));
  const rate = xs => xs.length ? Math.round(100 * xs.filter(t => t.won).length / xs.length) : 0;
  let streak = 0; for (let i = tips.length - 1; i >= 0 && tips[i].won === tips[tips.length - 1]?.won; i--) streak++;
  const last30 = tips.filter(t => String(t.date) >= localParts(now() - 30 * 86400).day);
  const by = (fn) => Object.entries(tips.reduce((g, t) => ((g[fn(t)] ||= []).push(t), g), {})).map(([k, xs]) => ({ label: esc(k), value: rate(xs), sub: `${xs.filter(t => t.won).length}/${xs.length}` })).sort((a, b) => b.value - a.value);
  return `<div class="grid kpis">${kpi(rate(tips) + "%", `won (${tips.filter(t => t.won).length}/${tips.length})`)}${kpi(rate(last30) + "%", "won, last 30 days")}
    ${kpi((tips[tips.length - 1]?.won ? "✅ " : "❌ ") + streak, "current streak")}${kpi((S.data.betting.tips || []).filter(t => t.won == null).length, "open tips")}</div>
  <h2>By confidence</h2><div class="card">${bars(by(t => `confidence ${t.confidence ?? "?"}`), { fmt: v => v + "%" })}</div>
  <h2>By league</h2><div class="card">${bars(by(t => t.league || "?").slice(0, 12), { fmt: v => v + "%" })}</div>
  <h2>By bet type</h2><div class="card">${bars(by(t => t.tip_name || t.tip || "?").slice(0, 12), { fmt: v => v + "%" })}</div>
  <h2>All settled tips</h2><div class="card">${table("tips", [["date", "Date"], ["league", "League"], ["home", "Home"], ["away", "Away"], ["tip_name", "Tip"], ["confidence", "Conf."], ["score", "Score"], ["won", "Result", v => v ? "✅" : "❌"]], [...tips].reverse())}</div>`;
};

const GOAL_METRICS = { followers: "Followers", views_week: "Views per week", median_views: "Median views per post (7 d)", posts_week: "Posts per week" };
function goalCurrent(g) {
  const D = RP.data, last = D.daily[D.daily.length - 1] || {}, pl = (g.account || "").split("/")[1];
  const mine = perAcc(inDays(7)).filter(r => r.acc === g.account).map(r => r.v);
  return { followers: (last.accounts || {})[g.account]?.followers ?? null, views_week: tot(mine), median_views: med(mine), posts_week: mine.length }[g.metric || "followers"];
}
RPV.goals = () => {
  const goals = S.data.studio.goals || [];
  return `<div class="muted" style="font-size:13px;margin-bottom:8px">Set a target per account. Progress shows here, in the weekly and monthly reports and in the daily brief.</div>
  <div class="grid cards">${goals.map((g, i) => { const cur = goalCurrent(g), p = cur != null && g.target ? Math.min(100, Math.round(100 * cur / g.target)) : 0;
    const daysLeft = g.by ? Math.ceil((Date.parse(g.by) / 1000 - now()) / 86400) : null;
    return `<div class="card"><div class="spread"><b>${esc(accName(g.account))}</b><button class="small ghost" onclick="rpGoalDel(${i})">✕</button></div>
      <div style="font-size:13px">${GOAL_METRICS[g.metric] || g.metric}: <b>${cur == null ? "—" : fmt(cur)}</b> of ${fmt(g.target)}${g.by ? ` by ${esc(g.by)}` : ""}</div>
      <div class="rt" style="margin-top:8px;height:10px"><div class="rf" style="width:${p}%;background:${p >= 100 ? "var(--ok,#43d19e)" : COLORS[0]}"></div></div>
      <div class="muted" style="font-size:12px;margin-top:4px">${p}%${daysLeft != null ? ` · ${daysLeft > 0 ? daysLeft + " days left" : "deadline passed"}` : ""}${g.note ? " · " + esc(g.note) : ""}</div></div>`; }).join("") || '<p class="muted">No goals yet.</p>'}</div>
  <h2>Add a goal</h2><div class="card"><div class="grid" style="gap:8px">
    <label>Account ${accPicker("Choose …").replace("rpSet('acc',this.value)", "void 0").replace("<select", '<select id="g_acc"')}</label>
    <label>What <select id="g_metric">${Object.entries(GOAL_METRICS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
    <label>Target <input id="g_target" type="number" min="1" placeholder="e.g. 20000"></label>
    <label>By (date) <input id="g_by" type="date"></label>
    <label>Note <input id="g_note" placeholder="optional"></label>
    <button class="primary" onclick="rpGoalAdd()">Add goal</button></div></div>`;
};
window.rpGoalAdd = async () => {
  if (!needToken()) return;
  const g = { account: $("#g_acc").value, metric: $("#g_metric").value, target: +$("#g_target").value, by: $("#g_by").value || null, note: $("#g_note").value || "" };
  if (!g.account || !g.target) return toast("Choose an account and a target");
  S.data.studio.goals = [...(S.data.studio.goals || []), g]; await saveStudio();
};
window.rpGoalDel = async i => { if (!needToken()) return; S.data.studio.goals = (S.data.studio.goals || []).filter((_, j) => j !== i); await saveStudio(); };

RPV.reports = () => {
  if (RP.rep) return reportView(RP.rep);
  const idx = [...RP.data.index].reverse();
  return `<div class="muted" style="font-size:13px;margin-bottom:8px">A weekly report every Monday at 11:50 and a monthly one on the 1st at 11:55, also sent to your phone. Your AI team's daily brief is on the AI team page.</div>
  <div class="card list">${idx.map(r => `<div class="item" style="cursor:pointer" onclick="rpOpen('${r.id}')"><span class="pill ${r.kind === "month" ? "on" : ""}">${r.kind === "month" ? "Month" : "Week"}</span><div class="main"><b>${esc(r.title)}</b><div class="muted" style="font-size:12px">${r.posts} posts · ${fmt(r.views)} views</div></div><span class="muted">›</span></div>`).join("") || '<p class="muted">No reports yet.</p>'}</div>
  <div class="row" style="margin-top:10px"><button onclick="runWf('agents.yml',{agent:'reporter',job:'weekly'})">Make last week's report now</button><button class="ghost" onclick="runWf('agents.yml',{agent:'reporter',job:'monthly'})">Last month's</button></div>`;
};
window.rpOpen = async id => { RP.rep = await getJSON(`state/history/reports/${id}.json`, null); render(); window.scrollTo(0, 0); };

function reportView(r) {
  const t = r.totals, accs = Object.entries(r.accounts || {}).map(([k, a]) => ({ ...a, key: k })).sort((a, b) => b.views - a.views);
  return `<button class="small ghost" onclick="RP.rep=null;render()">‹ All reports</button><h2>${esc(r.title)}</h2>
  <div class="grid kpis">${kpi(fmt(t.views), "views", `<div class="muted" style="font-size:12px">${pct(t.views, t.prev_views)} vs before</div>`)}${kpi(t.posts, "posts", `<div class="muted" style="font-size:12px">${t.prev_posts} before</div>`)}
    ${kpi((t.followers_change >= 0 ? "+" : "") + fmt(t.followers_change), "followers")}${kpi(r.tips.settled ? `${r.tips.won}/${r.tips.settled}` : "—", "tips won")}</div>
  ${r.comment ? `<div class="card brief" style="white-space:pre-line;font-size:14px">${esc(r.comment.replace(/\*\*|`/g, ""))}</div>` : ""}
  <h2>Accounts</h2><div class="card">${table("rep_acc", [["name", "Account"], ["posts", "Posts"], ["views", "Views", fmt], ["prev_views", "Before", fmt], ["median", "Median", fmt], ["engagement", "Eng. %"], ["followers", "Followers", v => v ? `${fmt(v.end)} (${v.change >= 0 ? "+" : ""}${v.change})` : "—"], ["trend", "Trend"]], accs)}</div>
  <h2>By type</h2><div class="card">${bars(Object.entries(r.kinds || {}).map(([k, v]) => ({ label: esc(k), value: v.median, sub: `${v.posts} posts` })))}</div>
  <h2>Top posts</h2><div class="card">${table("rep_top", [["hook", "Post"], ["slot", "Slot", v => esc(label(v || ""))], ["kind", "Type"], ["views", "Views", fmt]], r.top || [])}</div>
  ${(r.goals || []).length ? `<h2>Goals</h2><div class="card">${table("rep_goals", [["name", "Account"], ["metric", "Goal", v => GOAL_METRICS[v] || v], ["current", "Now", v => v == null ? "—" : fmt(v)], ["target", "Target", fmt], ["pct", "%"]], r.goals)}</div>` : ""}
  <h2>Health</h2><div class="card">${table("rep_jobs", [["job", "Job"], ["ok", "OK"], ["failed", "Failed"]], Object.entries(r.health?.jobs || {}).map(([k, v]) => ({ job: k, ...v })).sort((a, b) => b.failed - a.failed))}</div>
  <div class="muted" style="font-size:12px;margin-top:8px">AI team: ${r.team.proposals} suggestions, ${r.team.approved} approved, ${r.team.rejected} rejected.</div>`;
}

views.reports = () => {
  rpEnsure();
  const nav = `<div class="rpnav">${RP_PAGES.map(([k, l]) => `<button class="rpchip ${RP.page === k ? "on" : ""}" onclick="rpPage('${k}')">${l}</button>`).join("")}</div>`;
  const head = `<h1>Reports</h1><div class="sub">Everything tracked over time. ${RP.data && !RP.data.error ? `History since ${esc(RP.data.daily[0]?.date || "today")} · ${RP.data.archive.length} posts on file · <a href="javascript:rpReload()">refresh</a>` : ""}</div>${nav}`;
  if (!RP.data) return head + '<div class="card"><p class="muted">Loading the history …</p></div>';
  if (RP.data.error) return head + `<div class="card">Could not load: ${esc(RP.data.error)}</div>`;
  RP_TABLES = {};
  try { return head + (RPV[RP.page] || RPV.growth)(); }
  catch (e) { console.error(e); return head + `<div class="card">This page had a problem: ${esc(e.message)}</div>`; }
};
