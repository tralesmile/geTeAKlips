/* Clip Studio → Agents: the AI team (clipper/agents.py). Who is working on what, the daily brief,
   proposals to approve, every agent's latest work, the day's timeline and the activity log.
   Data: state/agents/*.json (written by the agents workflow and by the Claude scheduled tasks). */

async function loadAgentData() {
  const [status, log, latest, plan, brief, proposals, ideas] = await Promise.all([
    getJSON("state/agents/status.json", { agents: {} }), getJSON("state/agents/log.json", []),
    getJSON("state/agents/latest.json", {}), getJSON("state/agents/plan.json", {}), getJSON("state/agents/brief.json", {}),
    getJSON("state/agents/proposals.json", []), getJSON("state/agents/ideas.json", [])]);
  return { status, log, latest, plan, brief, proposals, ideas, loaded: now() };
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
const PROP_STATUS = { approved: "Approved · Claude builds it", applied: "Applied ✓", done: "Built ✓", rejected: "Rejected", noted: "Noted", expired: "Expired" };

function agentCard(a, st) {
  const s = st[a.id] || {}, [dot, word] = AG_STATE[s.state] || ["", "Idle"];
  const out = S.data.agents.latest[a.id] || S.data.agents.latest[a.id + "_brief"] || S.data.agents.latest[a.id + "_plan"];
  const open = S.agOpen === a.id, eng = AG_ENGINE[a.engine] || AG_ENGINE.gemini;
  const canRun = a.engine === "gemini" || a.engine === "code";
  return `<div class="card agent ${s.state === "working" ? "busy" : ""}">
    <div class="spread"><div class="row"><span class="agemoji">${a.emoji}</span><div><b>${esc(a.name)}</b><div class="muted" style="font-size:12px">${esc(a.role)}</div></div></div>
      <span class="${eng[1]}">${eng[0]}</span></div>
    <div class="row" style="margin-top:10px;font-size:13px"><span class="dot ${dot}"></span><b>${word}</b>
      <span class="muted">${s.state === "working" && s.started_at ? "since " + ago(s.started_at) : s.finished_at ? ago(s.finished_at) : "not run yet"} · next ${agNext(a.id)}</span></div>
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
    <div class="muted" style="font-size:12px;margin-top:4px">by ${agName(p.by)} · ${ago(p.at)} · ${esc(p.id)}${p.result ? " · " + esc(p.result) : ""}</div></div>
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
  const recent = A.proposals.filter(p => p.status !== "pending" && p.status !== "expired").slice(-8).reverse();
  const onSw = sw("agents");
  return `<h1>AI team</h1><div class="sub">Who is working on what, right now. The agents only suggest: nothing about your accounts changes until you tap Approve. Updated ${A.status.updated ? ago(A.status.updated) : "—"}.</div>
  ${!onSw ? `<div class="card" style="border-color:var(--warn)">⏸ The AI team is switched off (Control → AI agent team).</div>` : ""}
  ${cur ? `<div class="onair"><span class="tally"></span><div class="now"><span>WORKING NOW</span><b>${agName(cur)}</b><em>${esc(st[cur].task || "")}</em></div><div class="muted" style="font-size:13px">since ${ago(st[cur].started_at)}</div></div>`
    : `<div class="onair off"><span class="tally"></span><div><b>Team is idle</b><span>${nxt ? `Next: ${agName(nxt.agent)} at ${nxt.at}` : `Next: ${agName(sched[0]?.agent)} tomorrow at ${sched[0]?.at || "—"}`}</span></div></div>`}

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

  <h2>The team</h2>
  <div class="grid cards">${team.map(a => agentCard(a, st)).join("")}</div>

  <h2>Today's timeline</h2>
  <div class="card list">${sched.map(r => { const key = `${r.agent}/${r.job}`, isDone = done.includes(key), s = st[r.agent] || {};
    const fail = isDone && s.state === "failed" && s.job === r.job, working = s.state === "working" && (s.job === r.job || !s.job);
    const claudeDone = (r.agent.startsWith("claude") && s.finished_at && localParts(s.finished_at).day === localParts(now()).day);
    const mark = working ? '<span class="dot run"></span>' : fail ? '<span class="dot fail"></span>' : (isDone || claudeDone) ? '<span class="dot ok"></span>' : '<span class="dot"></span>';
    return `<div class="item">${mark}<div style="min-width:50px"><b>${r.at}</b></div><div class="main">${agName(r.agent)} <span class="muted">· ${esc(r.job)}</span></div><span class="muted" style="font-size:12px">${working ? "working" : fail ? "failed" : (isDone || claudeDone) ? "done" : r.at > hm ? "later" : "waiting"}</span></div>`; }).join("")}</div>

  <h2>Activity</h2>
  <div class="card list">${A.log.slice(-40).reverse().map(l => `<div class="item"><span class="dot ${l.kind === "fail" ? "fail" : l.kind === "start" ? "run" : "ok"}"></span><div class="main" style="font-size:13px"><b>${agName(l.agent)}</b> <span class="muted">${l.kind}</span><div>${esc(l.text)}</div></div><span class="muted" style="font-size:12px;white-space:nowrap">${ago(l.at)}</span></div>`).join("") || '<p class="muted">No activity yet. The team starts at 09:05.</p>'}</div>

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
  const st = A.status.agents || {}, cur = Object.keys(st).find(k => st[k].state === "working");
  const pending = A.proposals.filter(p => p.status === "pending").length;
  const line = cur ? `${agName(cur)} is working: ${esc(st[cur].task || "")}` : A.brief.headline ? `🧭 ${esc(A.brief.headline)}` : "AI team: first run tomorrow morning";
  return `<a class="card agstrip" href="#agents"><span class="dot ${cur ? "run" : "ok"}"></span><span class="main">${line}</span>${pending ? `<span class="pill off">${pending} to approve</span>` : ""}<span class="muted">AI team →</span></a>`;
}

/* refresh the Agents page every minute while it is open */
setInterval(async () => {
  if ((location.hash || "").slice(1).split("&")[0] !== "agents" || !S.data || document.hidden) return;
  try { S.data.agents = await loadAgentData(); if (!document.activeElement || document.activeElement === document.body) render(); } catch { }
}, 60000);
