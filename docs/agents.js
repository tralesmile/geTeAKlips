/* Clip Studio → Agents: the AI team (clipper/agents.py). Who is working on what, the daily brief,
   proposals to approve, every agent's latest work, the day's timeline and the activity log.
   Data: state/agents/*.json (written by the agents workflow and by the Claude scheduled tasks). */

async function loadAgentData() {
  const [status, log, latest, plan, brief, proposals, ideas] = await Promise.all([
    getJSON("state/agents/status.json", { agents: {} }), getJSON("state/agents/log.json", []),
    getJSON("state/agents/latest.json", {}), getJSON("state/agents/plan.json", {}), getJSON("state/agents/brief.json", {}),
    getJSON("state/agents/proposals.json", []), getJSON("state/agents/ideas.json", [])]);
  const answers = await getJSON("state/agents/answers.json", []);
  return { status, log, latest, plan, brief, proposals, ideas, answers, loaded: now() };
}

const AG_ENGINE = { gemini: ["Gemini", "pill"], claude: ["Claude", "pill on"], code: ["Code", "pill"] };
const agTeam = () => (S.data.cfg.agents || {}).team || [];
const agSched = () => ((S.data.cfg.agents || {}).schedule || []).map(r => ({ agent: r[0], job: r[1], at: r[2], days: (r[3] || []).map(d => String(d).slice(0, 3).toLowerCase()) }));
const agToday = r => { const { dow } = skopje(), dom = "d" + Number(localParts(now()).day.slice(8)); return !r.days.length || r.days.includes(dow) || r.days.includes(dom); };
const agName = id => { const a = agTeam().find(x => x.id === id); return a ? `${a.emoji} ${a.name}` : id; };
const skopje = () => { const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(new Date()).map(x => [x.type, x.value])); return { dow: p.weekday.toLowerCase(), hm: `${p.hour === "24" ? "00" : p.hour}:${p.minute}` }; };

function agNext(id) {             // next scheduled job of this agent (today or later), as text
  const { dow, hm } = skopje(), rows = agSched().filter(r => r.agent === id);
  const today = rows.filter(r => agToday(r) && r.at > hm).sort((a, b) => a.at.localeCompare(b.at))[0];
  if (today) return `today ${today.at}`;
  const r = rows.sort((a, b) => a.at.localeCompare(b.at))[0];
  return r ? (r.days.length ? `${r.days.map(d => d === "d1" ? "1st of month" : d).join(", ")} ${r.at}` : `tomorrow ${r.at}`) : "—";
}

function agVal(v, depth = 0) {     // render any agent output readably
  if (v == null || v === "") return "";
  if (typeof v !== "object") return esc(String(v));
  if (Array.isArray(v)) {
    if (!v.length) return '<span class="muted">—</span>';
    return `<ul class="aglist">${v.slice(0, 12).map(x => `<li>${typeof x === "object" && x ? Object.entries(x).filter(([, y]) => y !== "" && y != null).map(([k, y]) => `<b>${esc(k)}:</b> ${typeof y === "object" ? esc(JSON.stringify(y)) : esc(String(y))}`).join(" · ") : esc(String(x))}</li>`).join("")}</ul>`;
  }
  if (depth > 1) return esc(JSON.stringify(v));
  return Object.entries(v).map(([k, y]) => `<div><b>${esc(k)}:</b> ${agVal(y, depth + 1)}</div>`).join("");
}

function patchText(patch) {
  const out = [];
  for (const [slot, o] of Object.entries(patch?.profiles || {}))
    for (const [k, v] of Object.entries(o)) out.push(`${label(slot)}: ${k} → ${Array.isArray(v) ? v.join(", ") : v}`);
  for (const [n, o] of Object.entries(patch?.streamers || {}))
    for (const [k, v] of Object.entries(o)) out.push(`streamer ${n}: ${k} → ${v}`);
  for (const [k, v] of Object.entries(patch?.switches || {})) out.push(`switch ${k} → ${v ? "on" : "off"}`);
  return out.join("<br>");
}

const AG_STATE = { working: ["run", "Working"], done: ["ok", "Done"], failed: ["fail", "Failed"] };
const PROP_KIND = { settings: "Settings change", build: "Build (Claude)", idea: "Idea" };
const PROP_STATUS = { approved: "Approved · waiting for the builder (Claude, daily 11:41)", applied: "Applied ✓", done: "Built ✓", rejected: "Rejected", noted: "Noted", expired: "Expired", outdated: "Closed: already done or duplicate" };

/* ---------- live board (Clip Studio API /live, Durable Object) ----------
   Agents report every step there; the page asks every 4 s, so you see who works on what right away. */
const AG_LIVE_MS = 4000;
const agLiveOn = () => !!(S.apiUrl && S.session);
function agState(id) {             // freshest of: live board, status.json
  const s = ((S.data.agents || {}).status?.agents || {})[id] || {}, l = (S.live?.agents || {})[id];
  if (!l) return s;
  const fileAt = Math.max(s.started_at || 0, s.finished_at || 0);
  return l.seen >= fileAt ? Object.assign({}, s, l) : s;
}
const agTeamLive = () => agTeam().map(a => ({ a, s: agState(a.id) }));
const agWorking = () => agTeamLive().filter(x => x.s.state === "working" && (!x.s.seen || now() - x.s.seen < 3600));
const agClock = t => { const d = Math.max(0, now() - t | 0); return d < 3600 ? `${d / 60 | 0}:${String(d % 60).padStart(2, "0")}` : `${d / 3600 | 0}h ${(d % 3600) / 60 | 0}m`; };

function agHero() {
  const w = agWorking();
  const conn = !agLiveOn() ? `<span class="cr-conn off">no live link</span>`
    : S.liveErr ? `<span class="cr-conn off">live link lost, retrying</span>` : `<span class="cr-conn"><i></i>LIVE</span>`;
  if (!w.length) {
    const { hm } = skopje(), sched = agSched().filter(agToday).sort((a, b) => a.at.localeCompare(b.at)), nxt = sched.find(r => r.at > hm);
    return `<div class="cr-hero idle"><div class="cr-top">${conn}<span class="muted">${S.live?.updated ? "last signal " + ago(S.live.updated) : ""}</span></div>
      <div class="cr-idle"><div class="cr-orb"></div><div><b>Team is resting</b><span>${nxt ? `Next: ${agName(nxt.agent)} at ${nxt.at}` : sched[0] ? `Next: ${agName(sched[0].agent)} tomorrow at ${sched[0].at}` : ""}</span></div></div></div>`;
  }
  return `<div class="cr-hero"><div class="cr-top">${conn}<span class="muted">${w.length} working</span></div>${w.map(({ a, s }) => `
    <div class="cr-now"><span class="cr-emoji">${a.emoji}</span><div class="cr-main"><span class="cr-label">WORKING NOW</span>
      <b>${esc(a.name)}</b><em>${esc(s.task || "")}</em>
      <div class="cr-step"><span>${esc(s.step || "Working")}</span><span class="cr-time" data-since="${s.started_at || now()}">${agClock(s.started_at || now())}</span></div>
      <div class="cr-bar"><i style="width:${Math.max(4, Math.min(100, s.pct || 5))}%"></i></div></div></div>`).join("")}</div>`;
}

function agFeed() {
  const lines = (S.live?.feed?.length ? S.live.feed : (S.data.agents?.log || []).slice(-40)).slice(-30).reverse(), seen = S.feedSeen || 0;
  return lines.map(l => `<div class="cr-line ${l.at > seen && seen ? "new" : ""} k-${esc(l.kind)}"><span class="t">${new Date(l.at * 1000).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
    <span class="who">${agName(l.agent)}</span><span class="txt">${esc(l.text)}</span></div>`).join("") || '<p class="muted">Quiet. Lines appear here the moment an agent starts.</p>';
}

function agTimeline() {
  const { hm } = skopje(), A = S.data.agents, done = ((A.status.done_today || {})[localParts(now()).day] || []);
  return agSched().filter(agToday).sort((a, b) => a.at.localeCompare(b.at)).map(r => {
    const s = agState(r.agent), key = `${r.agent}/${r.job}`, isDone = done.includes(key);
    const working = s.state === "working" && (s.job === r.job || !s.job), fail = isDone && s.state === "failed" && s.job === r.job;
    const claudeDone = r.agent.startsWith("claude") && s.finished_at && localParts(s.finished_at).day === localParts(now()).day;
    const cls = working ? "run" : fail ? "fail" : (isDone || claudeDone) ? "ok" : r.at > hm ? "later" : "wait";
    return `<div class="cr-tl ${cls}"><b>${r.at}</b><span>${agName(r.agent)} <em>${esc(r.job)}</em></span><i>${{ run: "working", fail: "failed", ok: "done", later: "later", wait: "waiting" }[cls]}</i></div>`;
  }).join("");
}

function agCards() { return agTeam().map(a => agentCard(a)).join(""); }

function agPaint() {                // repaint only the live parts (keeps scroll and open details)
  if ((location.hash || "").slice(1).split("&")[0] !== "agents") return;
  for (const [id, fn] of [["agHero", agHero], ["agHealth", agHealth], ["agBoard", agBoardHtml], ["agCards", agCards], ["agFeed", agFeed], ["agTl", agTimeline]]) { const el = document.getElementById(id); if (el) el.innerHTML = fn(); }
  S.feedSeen = Math.max(S.feedSeen || 0, ...(S.live?.feed || []).map(l => l.at));
}

async function agPoll() {
  if (!agLiveOn() || document.hidden || (location.hash || "").slice(1).split("&")[0] !== "agents" || !S.data) return;
  try { const b = await cs("/live"); S.liveErr = false; if (!S.live || b.updated !== S.live.updated) { S.live = b; agPaint(); } }
  catch { if (!S.liveErr) { S.liveErr = true; agPaint(); } }
}
setInterval(agPoll, AG_LIVE_MS);
setInterval(() => document.querySelectorAll(".cr-time[data-since]").forEach(e => { e.textContent = agClock(+e.dataset.since); }), 1000);
window.addEventListener("hashchange", () => setTimeout(agPoll, 50));


/* ---------- health strip: is everything working? ---------- */
function agHealth() {
  const d = S.data, t = now(), errs = d.errors || [], st = S.status || {};
  const recent = (h, f) => errs.filter(e => e.at > t - h * 3600 && f(e)).reduce((a, e) => a + (e.count || 1), 0);
  const board = agBoard(), missed = board.filter(x => x.state === "missed").length, posted = board.filter(x => x.state === "posted").length;
  const out = [];
  out.push(!sw("posting") ? ["bad", "Posting", "switched off"] : missed ? ["warn", "Posting", `${posted} out, ${missed} missed today`] : ["ok", "Posting", `${posted} out today`]);
  const q = d.queue?.clips || [], qAge = d.queue?.updated ? (t - d.queue.updated) / 3600 : 99;
  out.push(!sw("clip_making") ? ["bad", "Clip making", "switched off"] : qAge > 6 ? ["warn", "Clip making", `last ${ago(d.queue.updated)}`] : ["ok", "Clip making", `${q.length} clips waiting`]);
  const aiErr = recent(3, e => /gemini|AI providers/i.test(e.message || ""));
  out.push(aiErr > 10 ? ["bad", "AI keys", `${aiErr} AI errors in 3 h`] : aiErr ? ["warn", "AI keys", `${st.gemini_keys ?? "?"} keys · ${aiErr} errors`] : ["ok", "AI keys", `${st.gemini_keys ?? "?"} keys, no errors`]);
  const credit = recent(3, e => /credit balance/i.test(e.message || ""));
  out.push(credit ? ["bad", "Claude backup", "no credit"] : ["ok", "Claude backup", "ready"]);
  const tm = st.timer, tAge = tm?.at ? (t - Date.parse(tm.at) / 1000) / 3600 : 99, tBad = tm && Object.values(tm.jobs || {}).some(v => v !== "started");
  const hr = +localParts(t).hm.slice(0, 2), shouldRun = hr >= 12 || hr <= 1;
  out.push(!tm ? ["warn", "Post timer", "no data"] : tBad ? ["bad", "Post timer", "GitHub refused a start"] : shouldRun && tAge > 1.6 ? ["bad", "Post timer", `last start ${ago(Date.parse(tm.at) / 1000)}`] : ["ok", "Post timer", `last ${ago(Date.parse(tm.at) / 1000)}`]);
  const pink = q.filter(c => c.streamer === "pink").length, days = pink / 3;
  out.push(pink === 0 ? ["bad", "Pinkove Zvezde", "no clips: upload an episode"] : days < 2 ? ["warn", "Pinkove Zvezde", `${pink} clips ≈ ${days.toFixed(1)} days`] : ["ok", "Pinkove Zvezde", `${pink} clips ≈ ${Math.floor(days)} days`]);
  return out.map(([c, k, v]) => `<div class="hp ${c}"><i></i><b>${k}</b><span>${esc(v)}</span></div>`).join("");
}

/* ---------- today's posts board: every slot, posted / missed / next ---------- */
function agBoard() {
  const d = S.data, t = now(), today = localParts(t).day, cur = localParts(t).hm, list = [];
  const toTs = hm => { const off = t - (+cur.slice(0, 2) * 3600 + +cur.slice(3) * 60 + new Date().getSeconds()); return off + +hm.slice(0, 2) * 3600 + +hm.slice(3) * 60; };
  for (const p of Object.values(d.profiles)) {
    if (p.paused) continue;
    const src = p.kind === "memes" ? (d.memes || []).map(m => m.posted_at) : p.kind === "betting" ? (d.betting?.tips || []).map(x => +x.id)
      : d.posts.filter(x => x.profile === p.name).map(x => x.posted_at);
    for (const hm of p.times) {
      if (+hm.slice(0, 2) < 6) continue;                 // after-midnight slots belong to tomorrow's night
      const at = toTs(hm), hit = src.find(x => x >= at - 600 && x <= at + 6600);
      const err = (d.errors || []).filter(e => e.source === `post/${p.name}` && e.at >= at - 600 && e.at <= at + 6600).pop();
      const state = hit ? "posted" : at > t ? "next" : t - at < 5400 ? "due" : "missed";
      list.push({ p, hm, state, at: hit, why: state === "missed" ? (err?.message || "no post found (late run or skipped)") : "" });
    }
  }
  return list.sort((a, b) => a.hm.localeCompare(b.hm));
}
function agBoardHtml() {
  const b = agBoard(), row = x => `<div class="pb ${x.state}"><b>${x.hm}</b><span class="acc">${esc(label(x.p.name))}</span>
    <span class="st">${{ posted: "✓ posted", missed: "✗ missed", next: "⏳ later", due: "… posting now" }[x.state]}</span>
    ${x.why ? `<span class="why">${esc(x.why.slice(0, 140))}</span>` : ""}</div>`;
  const later = b.filter(x => x.state === "next"), shown = [...b.filter(x => x.state !== "next"), ...later.slice(0, 4)];
  return (shown.map(row).join("") || '<p class="muted">No slots today.</p>') + (later.length > 4
    ? `<details ${S.boardOpen ? "open" : ""} ontoggle="S.boardOpen=this.open"><summary class="muted" style="padding:6px 0">${later.length - 4} more later today</summary>${later.slice(4).map(row).join("")}</details>` : "");
}

/* ---------- did an approved change help? median views 7 days before vs after ---------- */
function agEffect(p) {
  if (p.status !== "applied" || !p.done_at || !p.patch) return "";
  const slots = Object.keys(p.patch.profiles || {}), streamers = Object.keys(p.patch.streamers || {});
  if (!slots.length && !streamers.length) return "";
  const mine = x => slots.includes(x.profile) || streamers.includes(x.streamer);
  const views = x => Object.values(x.per_platform || {}).reduce((a, v) => a + (v.views || 0), 0);
  const med = a => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[s.length >> 1]; };
  const before = S.data.posts.filter(x => mine(x) && x.posted_at < p.done_at && x.posted_at > p.done_at - 7 * 86400).map(views);
  const after = S.data.posts.filter(x => mine(x) && x.posted_at >= p.done_at && x.posted_at < p.done_at + 7 * 86400 && now() - x.posted_at > 86400).map(views);
  const daysLeft = Math.ceil(7 - (now() - p.done_at) / 86400);
  if (after.length < 3) return `<div class="eff wait">Measuring the effect… ${daysLeft > 0 ? `${daysLeft} day(s) left` : "too few posts yet"}</div>`;
  const b = med(before), a = med(after);
  if (b == null) return `<div class="eff">After: median ${fmt(a)} views per post (${after.length} posts)</div>`;
  const ch = b ? Math.round((a - b) / b * 100) : 0;
  return `<div class="eff ${ch >= 10 ? "up" : ch <= -10 ? "down" : ""}">Median views per post: ${fmt(b)} before → ${fmt(a)} after (${ch > 0 ? "+" : ""}${ch}%)</div>`;
}

/* ---------- ask an agent ---------- */
const AG_ASKABLE = () => agTeam().filter(a => a.engine === "gemini");
function agAskHtml() {
  const A = S.data.agents, mine = ((S.data.studio.agents || {}).requests || []).slice(-6).reverse();
  const ans = Object.fromEntries((A.answers || []).map(a => [a.id, a]));
  return `<div class="row ask"><select id="askWho">${AG_ASKABLE().map(a => `<option value="${a.id}">${a.emoji} ${esc(a.name)}</option>`).join("")}</select>
    <input id="askText" maxlength="600" placeholder="e.g. Compare Baka Prase with Ljatif this week"><button class="primary" onclick="agAsk()">Ask</button></div>
    <div class="list" style="margin-top:8px">${mine.map(q => { const a = ans[q.id]; return `<div class="item"><div class="main"><div class="muted" style="font-size:12px">${agName(q.agent)} · ${ago(q.at)}</div>
      <b>${esc(q.text)}</b>${a ? `<div style="margin-top:6px">${esc(a.answer)}</div>${(a.next_steps || []).length ? agVal(a.next_steps) : ""}` : `<div class="muted" style="margin-top:4px">⏳ Working on it… (answer in a few minutes)</div>`}</div></div>`; }).join("")}</div>`;
}
window.agAsk = async () => {
  const text = ($("#askText").value || "").trim(), agent = $("#askWho").value;
  if (!text || !needToken()) return;
  const st = S.data.studio; st.agents ||= {}; st.agents.requests = [...(st.agents.requests || []), { id: "q" + Date.now(), agent, text, at: now() | 0 }].slice(-30);
  await saveStudio();
  runWf("agents.yml", { agent, job: "ask" });
  render();
};

function agentCard(a) {
  const s = agState(a.id), [dot, word] = AG_STATE[s.state] || ["", "Idle"];
  const out = S.data.agents.latest[a.id] || S.data.agents.latest[a.id + "_brief"] || S.data.agents.latest[a.id + "_plan"];
  const open = S.agOpen === a.id, eng = AG_ENGINE[a.engine] || AG_ENGINE.gemini;
  const canRun = a.engine === "gemini" || a.engine === "code";
  return `<div class="card agent cr-card st-${s.state || "idle"}">
    <div class="spread"><div class="row"><span class="agemoji">${a.emoji}</span><div><b>${esc(a.name)}</b><div class="muted" style="font-size:12px">${esc(a.role)}</div></div></div>
      <span class="${eng[1]}">${eng[0]}</span></div>
    <div class="row" style="margin-top:10px;font-size:13px"><span class="dot ${dot}"></span><b>${word}</b>
      <span class="muted">${s.state === "working" && s.started_at ? `<span class="cr-time" data-since="${s.started_at}">${agClock(s.started_at)}</span>` : s.finished_at ? ago(s.finished_at) : "not run yet"} · next ${agNext(a.id)}</span></div>
    ${s.state === "working" ? `<div class="cr-step sm"><span>${esc(s.step || "Working")}</span><span>${s.pct || 5}%</span></div><div class="cr-bar"><i style="width:${Math.max(4, Math.min(100, s.pct || 5))}%"></i></div>` : ""}
    ${s.task ? `<div style="font-size:13px;margin-top:6px"><span class="muted">${s.state === "working" ? "Working on" : "Last task"}:</span> ${esc(s.task)}</div>` : ""}
    ${s.summary ? `<div style="font-size:13px;margin-top:6px">${esc(s.summary)}</div>` : ""}
    <div class="row" style="margin-top:10px">${out ? `<button class="small" onclick="agToggle('${a.id}')">${open ? "Hide work" : "See work"}</button>` : ""}
      ${canRun ? `<button class="small ghost" onclick="agRun('${a.id}')">Run now</button>` : ""}</div>
    ${open && out ? `<div class="agout">${agVal(Object.fromEntries(Object.entries(out).filter(([k]) => !["agent", "job", "at", "task", "new_proposals", "summary"].includes(k))))}</div>` : ""}
  </div>`;
}

function proposalItem(p) {
  const pending = p.status === "pending" && !((S.data.studio.agents || {}).decisions || {})[p.id];
  const dec = ((S.data.studio.agents || {}).decisions || {})[p.id];
  return `<div class="item"><div class="main">
    <div class="row"><span class="pill ${p.kind === "settings" ? "on" : ""}">${PROP_KIND[p.kind] || p.kind}</span><b>${esc(p.title)}</b></div>
    <div class="muted" style="font-size:13px;margin-top:4px">${esc(p.why)}</div>
    ${p.patch ? `<div style="font-size:13px;margin-top:4px">${patchText(p.patch)}</div>` : ""}
    <div class="muted" style="font-size:12px;margin-top:4px">by ${agName(p.by)} · ${ago(p.at)} · ${esc(p.id)}${p.result ? " · " + esc(p.result) : ""}</div>${agEffect(p)}</div>
    <div class="row">${pending ? `<button class="small primary" onclick="agDecide('${p.id}','approved')">Approve</button><button class="small ghost" onclick="agDecide('${p.id}','rejected')">Reject</button>`
      : `<span class="muted" style="font-size:12px">${dec && p.status === "pending" ? (dec === "approved" ? "Approved · Worker applies it" : "Rejected") : PROP_STATUS[p.status] || p.status}</span>`}</div></div>`;
}

views.agents = () => {
  const A = S.data.agents || { status: { agents: {} }, log: [], latest: {}, plan: {}, brief: {}, proposals: [], ideas: [] };
  const st = A.status.agents || {}, team = agTeam(), cur = A.status.current && st[A.status.current]?.state === "working" ? A.status.current : Object.keys(st).find(k => st[k].state === "working");
  const { dow, hm } = skopje(), done = ((A.status.done_today || {})[localParts(now()).day] || []);
  const sched = agSched().filter(agToday).sort((a, b) => a.at.localeCompare(b.at));
  const nxt = sched.find(r => r.at > hm);
  const b = A.brief || {}, plan = A.plan || {};
  const pending = A.proposals.filter(p => p.status === "pending").reverse();
  const recent = A.proposals.filter(p => p.status !== "pending" && p.status !== "expired").slice(-12).reverse();
  const onSw = sw("agents");
  return `<h1>AI team</h1><div class="sub">Live: who is working on what, updated every few seconds. The agents only suggest: nothing about your accounts changes until you tap Approve.</div>
  ${!onSw ? `<div class="card" style="border-color:var(--warn)">⏸ The AI team is switched off (Control → AI agent team).</div>` : ""}
  <div id="agHero">${agHero()}</div>
  <div class="hstrip" id="agHealth">${agHealth()}</div>

  <h2>Today's posts</h2>
  <div class="card pboard" id="agBoard">${agBoardHtml()}</div>

  <h2>Ask the team</h2>
  <div class="card">${agAskHtml()}</div>

  ${b.headline ? `<h2>Daily brief <span class="muted" style="font-size:13px">${esc(b.date || "")}</span></h2>
  <div class="card brief"><div class="big" style="font-size:19px">${esc(b.headline)}</div>
    ${b.why ? `<p class="muted" style="margin:6px 0 0">${esc(b.why)}</p>` : ""}
    <div class="grid cards" style="margin-top:12px">
      ${[["What we did", b.did], ["Where", b.where], ["How to improve", b.improve], ["Build next", b.build_next], ["Needs you", b.needs_you]].filter(([, v]) => v && v.length).map(([t, v]) => `<div><b>${t}</b>${agVal(v)}</div>`).join("")}
    </div></div>` : ""}

  ${plan.focus ? `<h2>Today's plan</h2><div class="card"><b>🎯 ${esc(plan.focus)}</b>${plan.why ? `<div class="muted" style="font-size:13px">${esc(plan.why)}</div>` : ""}
    <div class="list" style="margin-top:8px">${Object.entries(plan.tasks || {}).map(([k, t]) => `<div class="item"><div style="min-width:130px">${agName(k)}</div><div class="main" style="font-size:13px">${esc(t)}</div></div>`).join("")}</div></div>` : ""}

  <h2>Waiting for your OK ${pending.length ? `<span class="pill off">${pending.length}</span>` : ""}</h2>
  <div class="card list">${pending.map(proposalItem).join("") || '<p class="muted">Nothing waiting. New suggestions appear here every morning.</p>'}</div>
  ${recent.length ? `<details style="margin-top:10px"><summary class="muted">Recent decisions (${recent.length})</summary><div class="card list">${recent.map(proposalItem).join("")}</div></details>` : ""}

  <h2>Live feed</h2>
  <div class="card cr-feed" id="agFeed">${agFeed()}</div>

  <h2>The team</h2>
  <div class="grid cards" id="agCards">${agCards()}</div>

  <h2>Today's timeline</h2>
  <div class="card cr-timeline" id="agTl">${agTimeline()}</div>

  ${A.ideas.length ? `<h2>Idea bank</h2><div class="card list">${A.ideas.slice(-12).reverse().map(i => `<div class="item"><div class="main"><b>${esc(i.title)}</b> <span class="pill">${esc(i.account || "")}</span> <span class="pill">${esc(i.format || "")}</span>
    ${i.hook ? `<div style="font-size:13px">🎣 ${esc(i.hook)}</div>` : ""}${i.why ? `<div class="muted" style="font-size:12px">${esc(i.why)}</div>` : ""}</div></div>`).join("")}</div>` : ""}

  <div class="row" style="margin-top:18px"><button onclick="agRun('all')">Run the whole team now</button><button class="ghost" onclick="agReload()">Refresh</button></div>`;
};

window.agToggle = id => { S.agOpen = S.agOpen === id ? null : id; render(); };
window.agRun = id => runWf("agents.yml", { agent: id, job: "" });
window.agReload = async () => { S.data.agents = await loadAgentData(); render(); };
window.agDecide = async (id, dec) => {
  if (!needToken()) return;
  const st = S.data.studio; st.agents ||= {}; st.agents.decisions = Object.assign({}, st.agents.decisions || {}, { [id]: dec });
  await saveStudio();
  if (dec === "approved") runWf("agents.yml", { agent: "worker", job: "" });   // apply it now
};

/* compact team strip for the Overview page */
function agentStrip() {
  const A = S.data.agents; if (!A) return "";
  const st = A.status.agents || {}, w = agWorking(), cur = w[0]?.a.id;
  const pending = A.proposals.filter(p => p.status === "pending").length;
  const line = cur ? `${agName(cur)} is working: ${esc(w[0].s.step || w[0].s.task || "")}` : A.brief.headline ? `🧭 ${esc(A.brief.headline)}` : "AI team: first run tomorrow morning";
  return `<a class="card agstrip" href="#agents"><span class="dot ${cur ? "run" : "ok"}"></span><span class="main">${line}</span>${pending ? `<span class="pill off">${pending} to approve</span>` : ""}<span class="muted">AI team →</span></a>`;
}

/* full refresh every minute (brief, plan, proposals); live parts refresh every 4 s above */
setInterval(async () => {
  if ((location.hash || "").slice(1).split("&")[0] !== "agents" || !S.data || document.hidden) return;
  try { S.data.agents = await loadAgentData(); if (!document.activeElement || document.activeElement === document.body) render(); } catch { }
}, 60000);
