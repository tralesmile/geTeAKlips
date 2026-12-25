/* Clip Studio → Agents: data and building blocks of the AI team page (clipper/agents.py).
   The page itself, the office, the sheets, the story and TV mode are in office.js.
   Data: state/agents/*.json (written by the agents workflow and by the Claude scheduled tasks). */

async function loadAgentData() {
  const [status, log, latest, plan, brief, proposals, ideas] = await Promise.all([
    getJSON("state/agents/status.json", { agents: {} }), getJSON("state/agents/log.json", []),
    getJSON("state/agents/latest.json", {}), getJSON("state/agents/plan.json", {}), getJSON("state/agents/brief.json", {}),
    getJSON("state/agents/proposals.json", []), getJSON("state/agents/ideas.json", [])]);
  const [answers, memory, daily] = await Promise.all([getJSON("state/agents/answers.json", []),
    getJSON("state/agents/memory.json", { lessons: [] }), getJSON("state/history/daily.json", [])]);
  return { status, log, latest, plan, brief, proposals, ideas, answers, memory, daily, loaded: now() };
}

const AG_ENGINE = { gemini: ["Gemini", "pill"], claude: ["Claude", "pill on"], code: ["Code", "pill"] };
const agTeam = () => (S.data.cfg.agents || {}).team || [];
const agSched = () => ((S.data.cfg.agents || {}).schedule || []).map(r => ({ agent: r[0], job: r[1], at: r[2], days: (r[3] || []).map(d => String(d).slice(0, 3).toLowerCase()) }));
const agToday = r => { const { dow } = skopje(), dom = "d" + Number(localParts(now()).day.slice(8)); return !r.days.length || r.days.includes(dow) || r.days.includes(dom); };
const agTab = () => { const t = (location.hash || "").slice(1).split("&")[0]; return t === "agents" || t === "tv" ? t : ""; };   // pages with live parts
const agName = id => { const a = agTeam().find(x => x.id === id); return a ? `${a.emoji} ${a.name}` : id === "researcher" ? "🔎 Researcher" : id; };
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
    return `<ul class="aglist">${v.slice(0, 12).map(x => `<li>${typeof x === "object" && x ? Object.entries(x).filter(([k, y]) => y !== "" && y != null && !["n", "id", "clip", "at", "by", "status"].includes(k)).map(([k, y]) => `<b>${esc(k)}:</b> ${typeof y === "object" ? esc(JSON.stringify(y)) : esc(String(y))}`).join(" · ") : esc(String(x))}</li>`).join("")}</ul>`;
  }
  if (depth > 1) return esc(JSON.stringify(v));
  return Object.entries(v).map(([k, y]) => `<div><b>${esc(k.replace(/_/g, " "))}:</b> ${agVal(y, depth + 1)}</div>`).join("");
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
const PROP_STATUS = { approved: "Approved · waiting for the builder (Claude, daily 11:41)", applied: "Applied ✓", done: "Built ✓", rejected: "Rejected", noted: "Noted", expired: "Expired", replaced: "Replaced", undone: "Taken back", blocked: "Blocked by the Checker", checking: "With the Checker", outdated: "Closed: already done or duplicate" };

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

async function agPoll() {
  if (!agLiveOn() || document.hidden || !agTab() || !S.data) return;
  try { const b = await cs("/live"); S.liveErr = false; if (!S.live || b.updated !== S.live.updated) { S.live = b; tmRepaint(); } }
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
  $("#askText")?.blur(); tmSheetPaint();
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

window.agToggle = id => { S.agOpen = S.agOpen === id ? null : id; tmSheetPaint(); };
window.agRun = id => runWf("agents.yml", { agent: id, job: "" });
window.agReload = async () => { S.data.agents = await loadAgentData(); tmRepaint(); };
/* compact team strip for the Overview page */
function agentStrip() {
  const A = S.data.agents; if (!A) return "";
  const st = A.status.agents || {}, w = agWorking(), cur = w[0]?.a.id;
  const pending = agPending().length;
  const line = cur ? `${agName(cur)} is working: ${esc(w[0].s.step || w[0].s.task || "")}` : A.brief.headline ? `🧭 ${esc(A.brief.headline)}` : "AI team: first run tomorrow morning";
  return `<a class="card agstrip" href="#agents"><span class="dot ${cur ? "run" : "ok"}"></span><span class="main">${line}</span>${pending ? `<span class="pill off">${pending} to approve</span>` : ""}<span class="muted">AI team →</span></a>`;
}

/* full refresh every minute (brief, plan, proposals); live parts refresh every 4 s above */
setInterval(async () => {
  if (!agTab() || !S.data || document.hidden) return;
  try { S.data.agents = await loadAgentData(); tmRepaint(); } catch { }
}, 60000);
