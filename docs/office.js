/* Clip Studio → the live office, swipe decisions, "last 7 days" story, clip journey and TV mode.
   Uses the data and helpers of app.js, agents.js and reports.js. All drawings are our own SVG. */

/* ---------- the office ---------- */
const OF_LOOK = {                       // shirt, hair, extra drawing
  reporter: ["#3fb68b", "#5b4636", '<path d="M50 41h10v2H50zM50 44.500h7v1.500h-7z" fill="#dfe6f5"/>'],
  orchestrator: ["#8a84ee", "#2f2a3d", '<path d="M22.5 15a9.5 9.5 0 0 1 19 0" fill="none" stroke="#e9ecf8" stroke-width="2"/><rect x="20.5" y="13.5" width="4" height="6" rx="2" fill="#e9ecf8"/><path d="M22.5 19.500q1 4 5 3.6" fill="none" stroke="#e9ecf8" stroke-width="1.4"/>'],
  ops: ["#e07a4f", "#8a5a34", '<path d="M22.5 11.500a9.5 8 0 0 1 19 0h4.500v2H22.500z" fill="#c95f36"/>'],
  analyst: ["#4c94e0", "#3b2d26", '<g fill="none" stroke="#1d2436" stroke-width="1.3"><circle cx="28.5" cy="15.5" r="2.8"/><circle cx="35.5" cy="15.5" r="2.8"/><path d="M31.3 15.500h1.4"/></g>'],
  creator: ["#d9a13b", "#6b3b2a", '<path d="M21.5 9.500q4-7 13-5.5 8 1.5 7 6-9-3-20-.500z" fill="#b5484f"/>'],
  designer: ["#d8648f", "#a8583a", '<path d="M8 39l5-8 2 1.2-5 8z" fill="#ffbe5c"/>'],
  checker: ["#5fb8c9", "#4a4a55", '<g fill="none" stroke="#ffbe5c" stroke-width="2"><circle cx="11" cy="32" r="4"/><path d="M13.5 35l4 4.5"/></g>'],
  worker: ["#7d8799", "#3a3a3a", '<path d="M21.5 11a10.5 9 0 0 1 21 0z" fill="#ffbe5c"/><rect x="20" y="10.5" width="24" height="2.2" rx="1" fill="#e79f33"/>'],
  grower: ["#5a9e4b", "#6b3b2a", '<path d="M32 4q-4 3-1 7 4-1 1-7z" fill="#7cc46a"/>'],
  investigator: ["#6b7a4f", "#3b2d26", '<path d="M21 12.500q11-9 22 0l3 1.500H18z" fill="#5a4a34"/><rect x="22" y="11" width="20" height="2" fill="#3b2f22"/>'],
  claude_director: ["#5a55c8", "#c9c3bb", '<path d="M32 25l2 3-2 7-2-7z" fill="#ff8a96"/>'],
  claude_strategist: ["#a85fb8", "#26242e", '<path d="M10 40h7l-1.2-3h-4.600zM11.5 37v-3.500h4V37zM10.8 31h1.400v1.200h1.100V31h1.400v1.200h1.100V31h1.400v2.800h-6.400z" fill="#e9ecf8"/>'],
};
const ofNight = () => { const h = +skopje().hm.slice(0, 2); return h >= 21 || h < 7; };

function ofDesk(id, state) {
  const [shirt, hair, extra] = OF_LOOK[id] || ["#8f99b3", "#444", ""], sleep = ofNight() && state !== "working";
  const scr = { working: "#7cf2c2", failed: "#ff8a96", done: "#9aa8ff" }[state] || "#3a4666";
  const front = id === "designer" || id === "checker" || id === "claude_strategist" || id === "reporter";
  return `<svg viewBox="0 0 64 56" aria-hidden="true">
    <g class="of-body"><rect x="21" y="24" width="22" height="18" rx="7" fill="${shirt}"/>
      <circle cx="32" cy="15" r="8.5" fill="#f0c3a4"/><path d="M23.3 14.500a8.7 8.7 0 0 1 17.4 0q-3.5-4.5-8.7-4.500t-8.7 4.500z" fill="${hair}"/>
      ${sleep ? '<path d="M27 16.500h3M34 16.500h3" stroke="#1d2436" stroke-width="1.3"/>' : '<circle class="of-eye" cx="28.7" cy="15.7" r="1.1" fill="#1d2436"/><circle class="of-eye" cx="35.3" cy="15.7" r="1.1" fill="#1d2436"/>'}
      ${front ? "" : extra}</g>
    <rect x="22" y="29" width="20" height="13" rx="2" fill="#141a2b" stroke="#56628a"/>
    <g class="of-scr">${state === "done" ? `<path d="M28 35.500l3 3 5.5-6" fill="none" stroke="${scr}" stroke-width="2"/>` : `<path d="M25 32.500h9M25 35.500h13M25 38.500h7" stroke="${scr}" stroke-width="1.6"/>`}</g>
    <rect x="4" y="42" width="56" height="4.5" rx="2" fill="#9b7550"/><path d="M9 46.500h3.500V56H9zM51.5 46.500H55V56h-3.500z" fill="#7a5a3c"/>
    ${front ? extra : ""}${sleep ? '<g class="of-z" fill="#9aa8ff" font-size="8" font-weight="700"><text x="43" y="11">z</text><text x="48" y="6">z</text></g>' : ""}</svg>`;
}
function agOffice() {
  const rows = agTeamLive(), sel = S.ofSel;
  return `<div class="of-room ${ofNight() ? "night" : ""}"><div class="of-wall" aria-hidden="true"><i></i><i></i><b>${skopje().hm}</b><i></i><i></i></div>
    <div class="of-grid">${rows.map(({ a, s }) => { const live = s.state === "working" && (!s.seen || now() - s.seen < 3600), st = live ? "working" : s.state === "failed" ? "failed" : s.finished_at && localParts(s.finished_at).day === localParts(now()).day ? "done" : "idle";
      return `<button class="of-ag ${st} ${sel === a.id ? "sel" : ""}" aria-pressed="${sel === a.id}" onclick="ofPick('${a.id}')" aria-label="${esc(a.name)}, ${{ working: "working now", failed: "failed", done: "done today", idle: "not started today" }[st]}">
        ${live ? `<span class="of-bub">${esc((s.step || "Working").slice(0, 26))}</span>` : ""}${ofDesk(a.id, st)}<span class="of-n">${esc(a.name.replace("Claude ", ""))}</span></button>`; }).join("")}</div></div>`;
}
window.ofPick = id => { S.ofSel = S.ofSel === id ? null : id; agPaint(); };
function agSay() {
  const w = agWorking(), a = agTeam().find(x => x.id === S.ofSel) || w[0]?.a;
  if (!a) return "";
  const s = agState(a.id), live = s.state === "working";
  return `<div class="of-say"><div><b>${esc(a.name)}</b> <span class="muted">${live ? `working for <span class="cr-time" data-since="${s.started_at || now()}">${agClock(s.started_at || now())}</span>` : s.finished_at ? ago(s.finished_at) : "not run yet"} · next ${agNext(a.id)}</span></div>
    <p>${esc(live ? s.step || s.task || "Working" : s.summary || a.role)}</p>${live ? `<div class="cr-bar"><i style="width:${Math.max(4, Math.min(100, s.pct || 5))}%"></i></div>` : ""}
    <button class="small" onclick="tmOpen('agent','${a.id}')">See work</button></div>`;
}

/* ---------- decisions: one card at a time, swipe or tap, with undo ---------- */
const DQ = { list: [], timer: null };
const agDecisions = () => (S.data.studio.agents || {}).decisions || {};
const agPending = () => (S.data.agents?.proposals || []).filter(p => p.status === "pending" && !agDecisions()[p.id] && !DQ.list.some(q => q.id === p.id)).reverse();
const SURE = { high: ["Strong evidence", "ok"], medium: ["Some evidence", "warn"], low: ["Weak evidence", "bad"] };
const DO_TEXT = { settings: "If you approve: the setting changes within a few minutes. You can take it back later.", build: "If you approve: Claude builds it in a daily 11:41 run. You can cancel until then.", idea: "If you approve: the team remembers that you agree. Nothing changes by itself." };

function agDecideHtml() {
  const list = agPending(), p = list[0], checking = (S.data.agents?.proposals || []).filter(x => x.status === "checking").length;
  const bar = DQ.list.length ? `<div class="dq"><span>${DQ.list.length === 1 ? `${DQ.list[0].dec === "approved" ? "Approved" : DQ.list[0].dec === "rejected" ? "Rejected" : "Taken back"}` : `${DQ.list.length} choices`} · saving…</span><button class="small" onclick="dqUndo()">Undo</button></div>` : "";
  if (!p) return `${bar}<div class="dc empty"><b>Nothing needs you</b><span class="muted">${checking ? `${checking} new suggestion(s) are with the Checker.` : "New suggestions come every morning."}</span></div>`;
  const c = p.check || {}, old = (S.data.agents.proposals || []).find(x => x.id === p.replaces), sure = c.ok ? SURE[c.confidence] : ["Not checked", "warn"];
  return `${bar}<div class="dcwrap">${list.length > 1 ? '<div class="dc back" aria-hidden="true"></div>' : ""}
    <div class="dc" id="dcard" data-id="${esc(p.id)}"><div class="spread"><span class="muted">Needs you${list.length > 1 ? `, 1 of ${list.length}` : ""} · ${agName(p.by)}</span><span class="sure ${sure[1]}">${sure[0]}</span></div>
      <b class="dct">${esc(p.title)}</b><p>${esc(p.why)}</p>
      ${p.patch ? `<p class="dcp">${patchText(p.patch)}</p>` : ""}${c.note ? `<p class="muted">Checker: ${esc(c.note)}</p>` : ""}
      ${old ? `<p class="dcw">Replaces: ${esc(old.title)}</p>` : ""}<p class="muted">${DO_TEXT[p.kind] || ""}</p>
      <div class="dcb"><button onclick="agDecide('${esc(p.id)}','rejected')">Reject</button><button class="primary" onclick="agDecide('${esc(p.id)}','approved')">Approve</button></div></div></div>`;
}
window.agDecide = (id, dec) => {
  if (!needToken()) return;
  DQ.list = [...DQ.list.filter(q => q.id !== id), { id, dec }];
  clearTimeout(DQ.timer); DQ.timer = setTimeout(dqSave, 5000);
  tmRepaint();
};
window.dqUndo = () => { DQ.list.pop(); clearTimeout(DQ.timer); if (DQ.list.length) DQ.timer = setTimeout(dqSave, 5000); tmRepaint(); };
async function dqSave() {
  if (!DQ.list.length) return;
  clearTimeout(DQ.timer);
  const batch = DQ.list; DQ.list = [];
  const st = S.data.studio; st.agents ||= {};
  st.agents.decisions = Object.assign({}, st.agents.decisions || {}, Object.fromEntries(batch.map(q => [q.id, q.dec])));
  await saveStudio();
  runWf("agents.yml", { agent: "worker", job: "" });            // the Worker applies it right away
}
document.addEventListener("visibilitychange", () => { if (document.hidden) dqSave(); });

/* drag the card: right = approve, left = reject */
let dcX = null;
document.addEventListener("pointerdown", e => { const c = e.target.closest?.("#dcard"); if (!c || e.target.closest("button,a")) return; dcX = { c, x: e.clientX, d: 0 }; });
document.addEventListener("pointermove", e => {
  if (!dcX) return;
  dcX.d = e.clientX - dcX.x;
  if (Math.abs(dcX.d) > 6) { dcX.c.style.transition = "none"; dcX.c.style.transform = `translateX(${dcX.d}px) rotate(${dcX.d / 30}deg)`; dcX.c.dataset.go = dcX.d > 90 ? "yes" : dcX.d < -90 ? "no" : ""; }
});
const dcEnd = ok => { if (!dcX) return; const { c, d } = dcX; dcX = null; c.style.transition = ""; if (ok && Math.abs(d) > 90) agDecide(c.dataset.id, d > 0 ? "approved" : "rejected"); c.style.transform = ""; c.dataset.go = ""; };
document.addEventListener("pointerup", () => dcEnd(true));
document.addEventListener("pointercancel", () => dcEnd(false));

/* ---------- sheets: everything else, one tap away ---------- */
const TM_SHEETS = {
  posts: ["Today's posts", () => `<div class="pboard">${agBoardHtml()}</div>`],
  brief: ["Daily brief", tmBrief], results: ["Did it work?", tmResults], memory: ["What the team remembers", tmMemory],
  ask: ["Ask the team", () => agAskHtml()], feed: ["Live feed", () => `<div class="cr-feed">${agFeed()}</div>`],
  journey: ["Follow a clip", tmJourney], more: ["Schedule, health and ideas", tmMore],
  agent: ["", id => { S.agOpen = id; return agentCard(agTeam().find(a => a.id === id)); }],
};
window.tmOpen = (key, arg) => {
  let d = $("#tmSheet");
  if (!d) { d = document.createElement("dialog"); d.id = "tmSheet"; d.className = "tmsheet"; document.body.appendChild(d); d.addEventListener("click", e => { if (e.target === d) d.close(); }); d.addEventListener("close", () => { S.sheet = null; }); }
  S.sheet = { key, arg }; tmSheetPaint(); if (!d.open) d.showModal(); d.querySelector(".tmb").scrollTop = 0;
};
function tmSheetPaint() {
  const d = $("#tmSheet"); if (!d || !S.sheet) return;
  const [title, fn] = TM_SHEETS[S.sheet.key], y = d.querySelector(".tmb")?.scrollTop || 0;
  const head = title || agTeam().find(a => a.id === S.sheet.arg)?.name || "";
  d.innerHTML = `<div class="tmh"><b>${esc(head)}</b><button class="small" aria-label="Close" onclick="document.getElementById('tmSheet').close()">✕</button></div><div class="tmb">${fn(S.sheet.arg)}</div>`;
  d.querySelector(".tmb").scrollTop = y;
}
window.tmRepaint = () => { agPaint(); if (S.sheet && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "")) tmSheetPaint(); };

function tmBrief() {
  const b = S.data.agents.brief || {}, plan = S.data.agents.plan || {};
  if (!b.headline) return '<p class="muted">The first brief comes at 12:05.</p>';
  return `<div class="brief"><div class="big" style="font-size:19px">${esc(b.headline)}</div><p class="muted">${esc(b.date || "")}${b.why ? " · " + esc(b.why) : ""}</p>
    ${[["Needs you", b.needs_you], ["How to improve", b.improve], ["Build next", b.build_next], ["What we did", b.did]].filter(([, v]) => v?.length).map(([t, v]) => `<h3>${t}</h3>${agVal(v)}`).join("")}
    ${plan.focus ? `<h3>Today's plan</h3><p>${esc(plan.focus)}</p>${Object.entries(plan.tasks || {}).map(([k, t]) => `<p style="font-size:13px"><b>${agName(k)}</b> ${esc(t)}</p>`).join("")}` : ""}</div>`;
}
const OUT_WORD = { worked: ["Worked", "ok"], hurt: ["Made it worse", "bad"], no_effect: ["No real difference", ""], unclear: ["Not clear", "warn"] };
const OUT_METRIC = { median_views: "Median views per post", views: "Views in 7 days", errors: "Errors per day" };
function agOutcome(p) {
  const o = p.outcome || {};
  if (o.state === "measuring") { const d = Math.max(1, Math.ceil((o.until - now()) / 86400)); return `<div class="eff wait">Measuring, result in ${d} day${d > 1 ? "s" : ""}</div>`; }
  if (o.state === "measured") return `<div class="eff"><span class="sure ${OUT_WORD[o.verdict][1]}">${OUT_WORD[o.verdict][0]}</span> ${OUT_METRIC[o.metric]}: ${fmt(o.before)} → ${fmt(o.after)}${o.others != null ? ` (everything else ${o.others >= 0 ? "+" : ""}${Math.round(o.others * 100)}%)` : ""}${o.why ? `, ${esc(o.why)}` : ""}</div>`;
  return o.state === "not_measured" ? `<div class="eff wait">Not measured: ${esc(o.why)}</div>` : "";
}
function agStillLive(p) {              // offer "Take back" only while the setting is still what this change made it
  const cfg = S.data.cfg, eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  return Object.entries(p.patch?.profiles || {}).every(([n, o]) => Object.entries(o).every(([k, v]) => eq((cfg.posting.profiles[n] || {})[k] ?? (k === "paused" ? false : null), v)))
    && Object.entries(p.patch?.streamers || {}).every(([n, o]) => Object.entries(o).every(([k, v]) => eq((cfg.streamers.find(s => s.name === n) || {})[k] ?? (k === "paused" ? false : null), v)))
    && Object.entries(p.patch?.switches || {}).every(([k, v]) => sw(k) === v);
}
function tmResults() {
  const P = [...S.data.agents.proposals].reverse(), dec = agDecisions(), wait = id => DQ.list.find(q => q.id === id);
  const live = P.filter(p => ["applied", "done"].includes(p.status)).sort((a, b) => ({ measured: 0, measuring: 1 }[a.outcome?.state] ?? 2) - ({ measured: 0, measuring: 1 }[b.outcome?.state] ?? 2));
  const coming = P.filter(p => p.status === "approved" && dec[p.id] !== "rejected" && !wait(p.id));
  const row = (p, btn) => `<div class="item"><div class="main"><b>${esc(p.title)}</b><div class="muted" style="font-size:12px">${p.done_at ? localParts(p.done_at).dm + " · " : ""}${agName(p.by)}${p.result ? " · " + esc(p.result) : ""}</div>${agOutcome(p)}</div>${btn}</div>`;
  const other = P.filter(p => ["blocked", "rejected", "replaced", "undone", "outdated", "noted"].includes(p.status)).slice(0, 20);
  return `<p class="muted">Each change is compared with the 7 days before it, and with how all other posts did in the same week.</p>
    ${DQ.list.length ? `<div class="dq"><span>Saving…</span><button class="small" onclick="dqUndo()">Undo</button></div>` : ""}
    ${coming.length ? `<h3>Approved, not built yet</h3><div class="list">${coming.map(p => row(p, `<button class="small" onclick="agDecide('${esc(p.id)}','rejected')">Cancel</button>`)).join("")}</div>` : ""}
    <h3>Live changes</h3><div class="list">${live.map(p => row(p, p.status === "applied" && p.undo && agStillLive(p) && dec[p.id] !== "undo" && !wait(p.id) ? `<button class="small" onclick="agDecide('${esc(p.id)}','undo')">Take back</button>` : "")).join("") || '<p class="muted">Nothing yet.</p>'}</div>
    <details><summary class="muted">Not used (${other.length})</summary><div class="list">${other.map(p => `<div class="item"><div class="main"><b>${esc(p.title)}</b><div class="muted" style="font-size:12px">${PROP_STATUS[p.status] || p.status}${p.result ? ": " + esc(p.result) : ""}</div></div></div>`).join("")}</div></details>`;
}
function tmMemory() {
  const mine = S.data.studio.agents || {}, forget = new Set((mine.forget || []).map(String));
  const saved = (S.data.agents.memory?.lessons || []), fresh = (mine.lessons || []).filter(x => !saved.some(m => m.id === String(x.id))).map(x => ({ ...x, id: String(x.id), kind: "rule" }));
  const list = [...fresh, ...saved].filter(m => !forget.has(m.id)), KIND = { rule: "Your rule", result: "Measured", no: "You said no", blocked: "Checker" };
  return `<p class="muted">Every agent reads this before it works. Only facts go in, and they expire. Your own rules stay until you remove them.</p>
    <div class="row ask"><input id="memText" maxlength="280" aria-label="New rule for the team" placeholder="e.g. No casino clips on any account"><button class="primary" onclick="memAdd()">Add rule</button></div>
    <div class="list" style="margin-top:10px">${list.map(m => `<div class="item"><div class="main"><span class="pill ${m.kind === "rule" ? "on" : ""}">${KIND[m.kind]}</span> ${esc(m.text)}${m.expires ? `<div class="muted" style="font-size:12px">until ${localParts(m.expires).dm}</div>` : ""}</div><button class="small ghost" aria-label="Forget this" onclick="memForget('${esc(m.id)}')">✕</button></div>`).join("") || '<p class="muted">Nothing yet.</p>'}</div>`;
}
window.memAdd = async () => {
  const text = ($("#memText").value || "").trim(); if (!text || !needToken()) return;
  const a = S.data.studio.agents ||= {}; a.lessons = [...(a.lessons || []), { id: "m" + Date.now(), text, at: now() | 0 }].slice(-20);
  await saveStudio(); tmSheetPaint();
};
window.memForget = async id => {
  if (!needToken()) return;
  const a = S.data.studio.agents ||= {};
  if ((a.lessons || []).some(x => String(x.id) === id)) a.lessons = a.lessons.filter(x => String(x.id) !== id);
  a.forget = [...(a.forget || []), id].slice(-100);
  await saveStudio(); tmSheetPaint();
};
function tmMore() {
  const ideas = S.data.agents.ideas || [];
  return `<div class="hstrip" style="margin:0 0 12px">${agHealth()}</div><h3>Today</h3><div class="cr-timeline">${agTimeline()}</div>
    <h3>Idea bank</h3><div class="list">${ideas.slice(-12).reverse().map(i => `<div class="item"><div class="main"><b>${esc(i.title)}</b> <span class="pill">${i.type === "hook" ? "hook for a real clip" : esc(i.format || "")}</span>
      <div style="font-size:13px">${esc(i.hook || "")}</div>${i.old_hook ? `<div class="muted" style="font-size:12px">now: ${esc(i.old_hook)}</div>` : ""}${i.script ? `<div class="muted" style="font-size:12px;white-space:pre-line">${esc(i.script)}</div>` : ""}</div></div>`).join("") || '<p class="muted">The Creator adds checked ideas every morning.</p>'}</div>
    <div class="row" style="margin-top:14px"><button onclick="agRun('all')">Run the whole team now</button><button class="ghost" onclick="agReload()">Refresh</button></div>`;
}

/* ---------- clip journey ---------- */
const jnUtc = n => { const m = /^(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)_/.exec(n || ""); return m ? Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5], +m[6]) / 1000 : null; };
const jnWhen = t => t ? `${localParts(t).dm} ${localParts(t).hm}` : "";
const jnSpan = s => s < 5400 ? `${Math.max(1, Math.round(s / 60))} min` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`;
function jnList() {
  const posted = [...S.data.posts].sort((a, b) => b.posted_at - a.posted_at).slice(0, 15).map(p => ({ k: p.name + "|" + p.posted_at, p }));
  const best = [...S.data.posts].filter(p => p.posted_at > now() - 7 * 86400).sort((a, b) => (b.views || 0) - (a.views || 0)).slice(0, 3).map(p => ({ k: p.name + "|" + p.posted_at, p, best: 1 }));
  const wait = (S.data.queue?.clips || []).slice(-8).reverse().map(c => ({ k: c.name, c }));
  return [...best, ...posted.filter(x => !best.some(b => b.k === x.k)), ...wait];
}
function tmJourney() {
  const list = jnList(), cur = list.find(x => x.k === S.jn) || list[0];
  if (!cur) return '<p class="muted">No clips yet.</p>';
  const x = cur.p || cur.c, made = x.made_at || jnUtc(x.name), chk = x.check, P = cur.p, steps = [], clip = !P || ["split", "irl", "gameplay", "wide"].includes(x.layout);
  steps.push([clip ? "Found on stream" : "Idea written by AI", clip ? esc(x.streamer || "") + (x.source ? ` · ${esc(x.source)}` : "") : esc(label(P.profile)), ""]);
  steps.push([clip ? "Cut into a clip" : "Video made", x.layout ? `Layout: ${esc(x.layout)}` : "", jnWhen(made)]);
  steps.push(["Text checked", chk ? (chk.ai ? `${chk.fixed || 0} word(s) fixed${chk.dropped ? `, ${chk.dropped} removed` : ""}` : "Basic rules only") : "No record for this one", ""]);
  if (!P) steps.push(["Waiting in the queue", made ? `for ${jnSpan(now() - made)} so far` : "", "", "now"]);
  else {
    steps.push(["Posted", `${esc(label(P.profile))}${made && P.posted_at > made ? ` · waited ${jnSpan(P.posted_at - made)}` : ""}${Object.entries(P.links || {}).filter(([, u]) => /^https:\/\//.test(u)).map(([k, u]) => ` · <a href="${esc(u)}" target="_blank" rel="noopener">${esc(k)}</a>`).join("")}`, jnWhen(P.posted_at)]);
    const same = S.data.posts.filter(q => q.profile === P.profile && q.views != null).map(q => q.views).sort((a, b) => a - b), m = same[same.length >> 1] || 0;
    steps.push([P.views != null ? `${fmt(P.views)} views` : "Views not counted yet", P.views != null ? `${fmt(P.likes || 0)} likes · ${P.views >= m ? "above" : "below"} this account's usual ${fmt(m)}` : "", "", "now"]);
  }
  return `<select aria-label="Choose a clip" style="width:100%;max-width:none" onchange="S.jn=this.value;this.blur();tmSheetPaint()">${list.map(i => `<option value="${esc(i.k)}" ${i === cur ? "selected" : ""}>${i.best ? "★ " : i.c ? "⏳ " : ""}${esc(((i.p || i.c).hook || (i.p || i.c).title || i.k).slice(0, 60))}</option>`).join("")}</select>
    <div class="jn">${x.thumb && /^https:\/\//.test(x.thumb) ? `<img src="${esc(x.thumb)}" alt="Clip picture" loading="lazy">` : ""}<ol>${steps.map(([t, d, w, c]) => `<li class="${c || ""}"><b>${t}</b><span class="muted">${w}</span><div>${d}</div></li>`).join("")}</ol></div>`;
}

/* ---------- story of the last 7 days ---------- */
const ST = { i: 0, slides: [], timer: null, paused: false };
function stBuild() {
  const cur = inDays(7), prev = inDays(7, 7), views = tot(cur.map(r => r.views)), pviews = tot(prev.map(r => r.views)), out = [];
  out.push({ c: "a", k: "Last 7 days", big: views.toLocaleString("en"), t: "views", d: `${cur.length} posts${pviews && RP.data.daily.length ? ` · the week before: ${pviews.toLocaleString("en")} views from ${prev.length} posts` : ""}` });
  const top = [...cur].sort((a, b) => b.views - a.views)[0];
  if (top) out.push({ c: "b", k: "Best post", big: fmt(top.views), t: top.hook || "", d: esc(label(top.slot || "")) });
  const yt = u => (/(?:v=|youtu\.be\/|shorts\/)([\w-]{11})/.exec(u || "") || [])[1];
  const vid = [...S.data.posts].filter(p => p.posted_at > now() - 7 * 86400 && yt(p.links?.YouTube)).sort((a, b) => (b.views || 0) - (a.views || 0))[0];
  if (vid) out.push({ c: "v", k: "Best clip you can watch here", yt: yt(vid.links.YouTube), t: vid.hook || vid.title || "", d: `${fmt(vid.views || 0)} views · ${esc(label(vid.profile))}` });
  const A = perAcc(cur), B = perAcc(prev), acc = accKeys().map(k => { const a = A.filter(r => r.acc === k).map(r => r.v), b = B.filter(r => r.acc === k).map(r => r.v); return { k, n: a.length, pn: b.length, m: med(a), pm: med(b) }; }).filter(x => x.n >= 5 && x.pn >= 5 && x.pm >= 20).map(x => ({ ...x, r: x.m / x.pm })).sort((a, b) => b.r - a.r);
  const say = x => ({ big: `${x.r >= 1 ? "+" : ""}${Math.round((x.r - 1) * 100)}%`, t: accName(x.k), d: `Median views per post: ${fmt(x.pm)} before, ${fmt(x.m)} now` });
  if (acc[0]?.r > 1.1) out.push({ c: "g", k: "Biggest win", ...say(acc[0]) });
  if (acc.length && acc[acc.length - 1].r < 0.9) out.push({ c: "r", k: "Biggest drop", ...say(acc[acc.length - 1]) });
  const st = groupStats(A.filter(r => r.streamer), r => r.streamer).filter(x => x.posts >= 4)[0];
  if (st) out.push({ c: "a", k: "Streamer of the week", big: esc(st.k), t: `${fmt(st.median)} median views`, d: `${st.posts} posts` });
  const res = (S.data.agents.proposals || []).filter(p => p.outcome?.state === "measured" && p.outcome.at > now() - 7 * 86400)[0], next = agPending()[0];
  if (res) out.push({ c: "g", k: "We changed", big: OUT_WORD[res.outcome.verdict][0], t: res.title, d: `${OUT_METRIC[res.outcome.metric]}: ${fmt(res.outcome.before)} → ${fmt(res.outcome.after)}` });
  out.push({ c: "b", k: "Next step", big: next ? "Your call" : "Keep going", t: next ? next.title : (S.data.agents.brief.improve || [])[0] || "Nothing needs you right now", d: next ? "Approve or reject it on the Team page" : "", end: 1 });
  return out;
}
window.stOpen = async () => {
  let el = $("#story"); if (!el) { el = document.createElement("dialog"); el.id = "story"; document.body.appendChild(el); el.addEventListener("close", () => { clearTimeout(ST.timer); el.innerHTML = ""; }); }
  if (!el.open) el.showModal();
  el.innerHTML = '<p style="margin:auto">Loading your week…</p>';
  if (!RP.data || RP.data.error) { try { RP.data = await loadReportData(); } catch (e) { el.innerHTML = `<p style="margin:auto">Could not load: ${esc(e.message)}</p>`; return; } }
  ST.slides = stBuild(); ST.i = 0; ST.paused = matchMedia("(prefers-reduced-motion:reduce)").matches; stShow();
};
function stShow() {
  const el = $("#story"), s = ST.slides[ST.i]; if (!el?.open || !s) return;
  clearTimeout(ST.timer);
  el.className = "st-" + s.c;
  el.innerHTML = `<div class="st-bars ${ST.paused || s.yt ? "hold" : ""}">${ST.slides.map((_, i) => `<i class="${i < ST.i ? "full" : i === ST.i ? "cur" : ""}"></i>`).join("")}</div>
    <div class="st-top"><span>${s.k}</span><span><button aria-label="${ST.paused ? "Play" : "Pause"}" onclick="ST.paused=!ST.paused;stShow()">${ST.paused ? "▶" : "❚❚"}</button><button aria-label="Close" onclick="document.getElementById('story').close()">✕</button></span></div>
    <div class="st-body">${s.yt ? `<iframe src="https://www.youtube-nocookie.com/embed/${s.yt}?autoplay=1&mute=1&playsinline=1" title="Best clip" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>` : `<strong class="${String(s.big).length > 9 ? "long" : ""}">${s.big}</strong>`}<b>${esc(s.t)}</b><p>${s.d}</p>
      ${s.end ? `<div class="row" style="justify-content:center"><button class="primary" onclick="document.getElementById('story').close();location.hash='#agents'">Go to the team</button><button onclick="stGo(-99)">Watch again</button></div>` : ""}</div>
    <div class="st-nav"><button onclick="stGo(-1)" ${ST.i ? "" : "disabled"}>‹ Back</button><button onclick="stGo(1)" ${s.end ? "disabled" : ""}>Next ›</button></div>`;
  if (!ST.paused && !s.yt && !s.end) ST.timer = setTimeout(() => stGo(1), 6000);
}
window.stShow = stShow;
window.stGo = d => { ST.i = Math.max(0, Math.min(ST.slides.length - 1, ST.i + d)); stShow(); };
document.addEventListener("keydown", e => { if (!$("#story")?.open) return; if (e.key === "ArrowRight") stGo(1); if (e.key === "ArrowLeft") stGo(-1); });

/* ---------- three numbers + the page ---------- */
function weekTotals(days = 7) {          // the one place that counts views and posts, so every page agrees
  const since = now() - days * 86400, p = S.data.posts.filter(x => x.posted_at >= since), m = (S.data.memes || []).filter(x => x.posted_at >= since);
  const v = x => Object.values(x.per_platform || {}).reduce((a, y) => a + (y.views || 0), 0) || x.views || 0;
  return { posts: p.length + m.length, views: p.reduce((a, x) => a + v(x), 0) + m.reduce((a, x) => a + (x.views || 0), 0) };
}
function tmKpis() {
  const w = weekTotals(7), b = agBoard(), out = b.filter(x => x.state === "posted").length, miss = b.filter(x => x.state === "missed").length;
  const D = S.data.agents.daily || [], last = D[D.length - 1], old = D[Math.max(0, D.length - 8)], f = last?.totals?.followers, g = f != null && old !== last ? f - (old.totals?.followers || 0) : null;
  return `<div class="tmk"><button onclick="stOpen()"><b>${fmt(w.views)}</b><span>views, 7 days</span></button>
    <button onclick="location.hash='#reports'"><b>${f != null ? f.toLocaleString("en") : "—"}</b><span>followers${g != null ? ` ${g >= 0 ? "+" : ""}${g}` : ""}</span></button>
    <button onclick="tmOpen('posts')" class="${miss ? "bad" : ""}"><b>${out}/${b.length}</b><span>${miss ? `posts, ${miss} missed` : "posted today"}</span></button></div>`;
}
function tmHead() {
  const w = agWorking(), { hm } = skopje(), sched = agSched().filter(agToday).sort((a, b) => a.at.localeCompare(b.at)), nxt = sched.find(r => r.at > hm);
  const conn = !agLiveOn() || S.liveErr ? "" : '<span class="cr-conn"><i></i>Live</span>';
  const line = w.length ? `${w.map(x => x.a.name).join(" and ")} ${w.length > 1 ? "are" : "is"} working` : nxt ? `Next: ${agTeam().find(a => a.id === nxt.agent)?.name || nxt.agent} at ${nxt.at}` : "Everyone is done for today";
  return `<div><h1>${esc(line)}</h1></div>${conn}`;
}
function tmWarn() {
  const h = agHealth().split('<div class="hp ').slice(1).filter(x => !x.startsWith("ok") && !x.includes("<b>Posting</b>") && !(x.includes("no data") && !agLiveOn()));   // missed posts already show in the third number
  return h.length ? `<button class="tmwarn" onclick="tmOpen('more')"><div class="hstrip">${h.map(x => '<div class="hp ' + x).join("")}</div></button>` : "";
}
const tmNav = () => { const m = (S.data.agents.proposals || []).filter(p => p.outcome?.state === "measuring").length;
  return [["brief", "Daily brief"], ["results", `Results${m ? ` · ${m} measuring` : ""}`], ["journey", "Follow a clip"], ["memory", "Memory"], ["ask", "Ask"], ["feed", "Live feed"], ["more", "More"]].map(([k, t]) => `<button class="rpchip" onclick="tmOpen('${k}')">${t}</button>`).join("") + `<button class="rpchip" onclick="stOpen()">Weekly story</button><button class="rpchip tvbtn" onclick="tvOpen()">TV mode</button>`; };
const TM_PARTS = [["agHero", tmHead], ["agOffice", agOffice], ["agSay", agSay], ["agKpis", tmKpis], ["agDecideBox", agDecideHtml], ["agWarn", tmWarn], ["agNav", tmNav]];

views.agents = () => {
  if (!S.data.agents) return "<h1>AI team</h1><p>No data yet.</p>";
  return `<div class="tm">${!sw("agents") ? `<div class="banner">The AI team is switched off. Turn it on in <a href="#settings">Control</a>.</div>` : ""}${TM_PARTS.map(([id, fn]) => `<div id="${id}">${fn()}</div>`).join("")}</div>`;
};

/* ---------- TV mode ---------- */
window.tvOpen = () => { location.hash = "#tv"; document.documentElement.requestFullscreen?.().catch(() => { }); };
window.tvClose = () => { if (document.fullscreenElement) document.exitFullscreen(); location.hash = "#agents"; };
function tvNext() {
  const n = agBoard().find(x => x.state === "next" || x.state === "due"); if (!n) return "<b>No more posts today</b>";
  const [h, m] = n.hm.split(":").map(Number), c = skopje().hm.split(":").map(Number), left = h * 60 + m - c[0] * 60 - c[1];
  return `<span>${left > 0 ? `Next post in ${left >= 60 ? `${left / 60 | 0} h ${left % 60} min` : `${left} min`}` : "Posting now"}</span><b>${esc(label(n.p.name))}</b><span>${n.hm}</span>`;
}
const TV_PARTS = [["tvClock", () => skopje().hm], ["agHero", tmHead], ["agOffice", agOffice], ["agSay", agSay], ["agKpis", tmKpis], ["tvNext", tvNext], ["tvPosts", () => agBoard().filter(x => x.state !== "next").slice(-7).reverse().map(x => `<div class="pb ${x.state}"><b>${x.hm}</b><span class="acc">${esc(label(x.p.name))}</span><span class="st">${{ posted: "posted", missed: "missed", due: "posting" }[x.state]}</span></div>`).join("") || '<p class="muted">First posts come at 12:07.</p>'], ["tvFeed", agFeed]];
views.tv = () => !S.data.agents ? "" : `<div class="tv"><div class="tvtop"><div id="agHero">${tmHead()}</div><div id="tvClock">${skopje().hm}</div><button class="small" onclick="tvClose()">Close</button></div>
  <div class="tvl"><div id="agOffice">${agOffice()}</div><div id="agSay">${agSay()}</div><div class="card cr-feed" id="tvFeed">${agFeed()}</div></div>
  <div class="tvr"><div id="agKpis">${tmKpis()}</div><div class="card tvn" id="tvNext">${tvNext()}</div><div class="card" id="tvPosts">${TV_PARTS[6][1]()}</div></div></div>`;
const tvClass = () => document.body.classList.toggle("tvmode", location.hash === "#tv");
window.addEventListener("hashchange", tvClass); tvClass();
setInterval(() => { if (location.hash === "#tv" && S.data?.agents) agPaint(); }, 20000);
setInterval(async () => { if (location.hash === "#tv" && S.data) { try { await load(); agPaint(); } catch { } } }, 300000);

function agPaint() {                // repaint only the live parts, so scroll and focus stay
  const tab = agTab(); if (!tab || !S.data?.agents) return;
  for (const [id, fn] of tab === "tv" ? TV_PARTS : TM_PARTS) { if (dcX && id === "agDecideBox") continue; const el = document.getElementById(id), h = fn(); if (el && el.dataset.h !== h) { el.innerHTML = h; el.dataset.h = h; } }
  S.feedSeen = Math.max(S.feedSeen || 0, ...(S.live?.feed || []).map(l => l.at));
}
