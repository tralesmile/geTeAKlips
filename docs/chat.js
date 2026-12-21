/* Clip Studio — Chat tab: ask about the data and give commands.
 * The AI (picked in Chat admin, called through the Clip Studio API /chat) can use the tools below.
 * "Look" tools read the data this page already loaded. "Action" tools change things; each action has a
 * permission set in Chat admin: auto (just do it), confirm (show a Do it / Cancel card), off (not offered).
 * There is deliberately no tool to delete clips, touch keys/secrets or connected accounts. */

const CC_ACTIONS = {
  post_now: ["Post a clip now", "Publishes a queued clip right away (it goes live)", "confirm"],
  run_job: ["Start a job", "Make clips, memes, tips, Pink clips, stats, key check, test post, run an agent", "confirm"],
  set_switch: ["Turn a switch on/off", "The switches in Control (posting, memes, tips…)", "confirm"],
  pause_slot: ["Pause / resume an account slot", "", "confirm"],
  set_times: ["Change posting times", "", "confirm"],
  decide: ["Approve / reject AI suggestions", "", "confirm"],
  ask_agent: ["Give an AI agent a question", "Answer appears on the AI team page", "auto"],
};
const CC_JOBS = { make_clips: ["make-clips.yml", "Make new streamer clips"], pink_now: ["pink-now.yml", "Cut Pinkove Zvezde clips from the inbox"],
  meme_now: ["meme-now.yml", "Post a Yugoslovenko meme now"], tip_now: ["tip-now.yml", "Post a Tipsterko tip now"],
  reality_now: ["reality-now.yml", "Make reality clips now"], stats: ["stats.yml", "Refresh views/likes"], key_check: ["key-check.yml", "Test all Gemini keys"],
  radar: ["radar.yml", "Run the trend radar"], test_post: ["post.yml", "Dry run of posting (posts nothing)"], run_agent: ["agents.yml", "Run an AI agent"] };

const CC = { set: null, log: null, busy: false, pending: null, admin: false,
  contents: (() => { try { return JSON.parse(localStorage.getItem("cs_chat2") || "[]"); } catch { return []; } })() };
const ccSave = () => { try { localStorage.setItem("cs_chat2", JSON.stringify(CC.contents.slice(-80))); } catch { } };
const ccPerm = k => (CC.set?.perms || {})[k] || CC_ACTIONS[k][2];
const skHm = ts => { const l = localParts(ts); return `${l.dm} ${l.hm}`; };

/* ---------- tools ---------- */
const O = (props, req = []) => Object.keys(props).length ? ({ type: "object", properties: props, ...(req.length ? { required: req } : {}) }) : undefined;
const str = d => ({ type: "string", description: d }), num = d => ({ type: "number", description: d });
const CC_LOOK = [
  { name: "get_overview", description: "Today's picture: every account slot (times, platforms, paused, clips waiting, posts today), switches, next posts, problems, suggestions waiting. Start here.", parameters: O({}) },
  { name: "get_posts", description: "Posts with views and likes. Filter by days, slot id, streamer, platform. Returns totals per account too.",
    parameters: O({ days: num("How many days back (default 7)"), slot: str("Slot id from get_overview, e.g. kai, maligangster"), streamer: str("Streamer short name"),
      platform: str("tiktok, instagram or youtube"), sort: str("views (default) or new"), limit: num("Max posts (default 20, max 60)") }) },
  { name: "get_queue", description: "Clips waiting to be posted, optionally for one slot or streamer.", parameters: O({ slot: str("Slot id"), streamer: str("Streamer short name") }) },
  { name: "get_problems", description: "Errors the bot logged (Problems list).", parameters: O({ hours: num("How many hours back (default 48)") }) },
  { name: "get_ai_team", description: "AI agents: what each is doing, the morning brief, and suggestions with ids and status.", parameters: O({}) },
  { name: "get_runs", description: "Latest GitHub job runs (posting, making clips, agents…) with success/failure.", parameters: O({ limit: num("Default 15") }) },
  { name: "get_settings", description: "Settings: part = streamers, slots, switches, agents_schedule or llm.", parameters: O({ part: str("streamers | slots | switches | agents_schedule | llm") }, ["part"]) },
];
const CC_DO = {
  post_now: { name: "post_now", description: "Post the next queued clip of a slot now (or one exact clip). It goes live.", parameters: O({ slot: str("Slot id"), clip: str("Optional exact clip file name from get_queue") }, ["slot"]) },
  run_job: { name: "run_job", description: "Start a job: " + Object.entries(CC_JOBS).map(([k, v]) => `${k} (${v[1]})`).join(", ") + ". run_agent needs agent (and optional agent_job). meme_now may take format and mode.",
    parameters: O({ job: str("One of: " + Object.keys(CC_JOBS).join(", ")), agent: str("For run_agent"), agent_job: str("For run_agent, optional"), format: str("meme_now only"), mode: str("meme_now only: reality or relatable") }, ["job"]) },
  set_switch: { name: "set_switch", description: "Turn a Control switch on or off. Names: " + SWITCHES.map(s => s[0]).join(", "), parameters: O({ name: str("Switch name"), on: { type: "boolean" } }, ["name", "on"]) },
  pause_slot: { name: "pause_slot", description: "Pause or resume one account slot.", parameters: O({ slot: str("Slot id"), paused: { type: "boolean" } }, ["slot", "paused"]) },
  set_times: { name: "set_times", description: "Replace the posting times of a slot (Skopje time, HH:MM list).", parameters: O({ slot: str("Slot id"), times: { type: "array", items: { type: "string" } } }, ["slot", "times"]) },
  decide: { name: "decide", description: "Approve or reject an AI team suggestion by id.", parameters: O({ id: str("Suggestion id"), decision: str("approved or rejected") }, ["id", "decision"]) },
  ask_agent: { name: "ask_agent", description: "Send a question to one AI agent (answer comes on the AI team page in a few minutes).", parameters: O({ agent: str("Agent id"), question: str("The question") }, ["agent", "question"]) },
};
const ccTools = () => [...CC_LOOK, ...Object.keys(CC_DO).filter(k => ccPerm(k) !== "off").map(k => CC_DO[k])];

function ccSlot(id) { const p = S.data.profiles[id]; if (!p) throw new Error(`unknown slot "${id}". Slots: ${Object.keys(S.data.profiles).join(", ")}`); return p; }
const CC_RUN = {
  get_overview() {
    const today = rows(1);
    return { now_skopje: skHm(now()),
      switches: Object.fromEntries(SWITCHES.map(([k]) => [k, sw(k)])),
      slots: Object.values(S.data.profiles).map(p => ({ slot: p.name, name: label(p.name), kind: p.kind, platforms: p.platforms, times: p.times, paused: p.paused,
        streamers: p.streamers, clips_waiting: queueFor(p).length, posts_last_24h: today.filter(x => x.account === p.name).length })),
      next_posts: upcoming(6).map(u => ({ slot: u.p.name, name: label(u.p.name), at: u.t, in_minutes: u.m })),
      queue_total: (S.data.queue?.clips || []).length,
      problems_last_24h: (S.data.errors || []).filter(e => e.at > now() - 86400).length,
      suggestions_waiting: (S.data.agents?.proposals || []).filter(p => p.status === "pending").length };
  },
  get_posts(a) {
    let r = rows(Math.min(a.days || 7, 90));
    if (a.slot) r = r.filter(x => x.account === a.slot);
    if (a.streamer) r = r.filter(x => x.post.streamer === a.streamer);
    if (a.platform) r = r.filter(x => x.platform === a.platform);
    const totals = {};
    for (const x of r) { const t = (totals[accLabel(x.account) + " / " + x.platform] ||= { posts: 0, views: 0, likes: 0 }); t.posts++; t.views += x.views; t.likes += x.likes; }
    r.sort(a.sort === "new" ? (x, y) => y.post.posted_at - x.post.posted_at : (x, y) => y.views - x.views);
    return { count: r.length, totals, posts: r.slice(0, Math.min(a.limit || 20, 60)).map(x => ({ hook: x.post.hook || x.post.name, streamer: x.post.streamer,
      account: accLabel(x.account), slot: x.account, platform: x.platform, views: x.views, likes: x.likes, posted: skHm(x.post.posted_at),
      link: (x.post.links || {})[{ tiktok: "TikTok", instagram: "Instagram", youtube: "YouTube" }[x.platform]] || "" })) };
  },
  get_queue(a) {
    let c = S.data.queue?.clips || [];
    if (a.slot) { const p = ccSlot(a.slot); c = c.filter(x => p.streamers.includes(x.streamer)); }
    if (a.streamer) c = c.filter(x => x.streamer === a.streamer);
    return { count: c.length, clips: c.slice(0, 40).map(x => ({ name: x.name, streamer: x.streamer, hook: x.hook, made: x.made_at ? skHm(x.made_at) : "",
      goes_to: Object.values(S.data.profiles).filter(p => !p.paused && p.streamers.includes(x.streamer)).map(p => p.name) })) };
  },
  get_problems(a) {
    const since = now() - (a.hours || 48) * 3600;
    return (S.data.errors || []).filter(e => e.at > since).slice(-40).map(e => ({ at: skHm(e.at), source: e.source, message: String(e.message).slice(0, 300) }));
  },
  get_ai_team() {
    const A = S.data.agents || {}, dec = (S.data.studio.agents || {}).decisions || {};
    return { brief: A.brief, agents: (A.status || {}).agents,
      team: agTeam().map(t => ({ id: t.id, name: t.name, engine: t.engine, role: t.role })),
      suggestions: (A.proposals || []).slice(-40).map(p => ({ id: p.id, title: p.title, kind: p.kind, agent: p.agent, status: p.status, your_decision: dec[p.id] || null, why: (p.why || p.detail || "").slice(0, 200) })) };
  },
  async get_runs(a) {
    const r = await api(`repos/${REPO}/actions/runs?per_page=${Math.min(a.limit || 15, 40)}`);
    return r.workflow_runs.map(w => ({ job: w.name, status: w.status, result: w.conclusion, started_by: w.event, when: skHm(Date.parse(w.created_at) / 1000) }));
  },
  get_settings(a) {
    const c = S.data.cfg;
    if (a.part === "streamers") return c.streamers.map(s => ({ name: s.name, profile: s.profile, paused: !!s.paused, language: s.language || "en", queue_target: s.queue_target, focus: s.focus }));
    if (a.part === "slots") return CC_RUN.get_overview().slots;
    if (a.part === "switches") return SWITCHES.map(([k, l, d]) => ({ name: k, label: l, about: d, on: sw(k) }));
    if (a.part === "agents_schedule") return agSched();
    if (a.part === "llm") return { llm: c.llm, llm_model: c.llm_model };
    throw new Error("part must be streamers, slots, switches, agents_schedule or llm");
  },
};
async function ccWf(file, inputs) {
  await api(`repos/${REPO}/actions/workflows/${file}/dispatches`, { method: "POST", body: JSON.stringify({ ref: BRANCH, inputs }) });
  setTimeout(loadRuns, 4000); return `started ${file} (takes a few minutes)`;
}
async function ccStudio() { await saveStudio(); if (S.dirty) throw new Error("saving studio.json failed"); return "saved, applies from the next run"; }
const CC_ACT = {   // [what it will do (for the card), do it]
  post_now: a => [`Post ${a.clip ? "clip " + a.clip : "the next clip"} on ${label(ccSlot(a.slot).name)} now`, () => ccWf("post.yml", { force: true, profile: a.slot, ...(a.clip ? { clip: a.clip } : {}) })],
  run_job(a) {
    const j = CC_JOBS[a.job]; if (!j) throw new Error("unknown job " + a.job);
    const inputs = a.job === "test_post" ? { dry_run: "1" } : a.job === "run_agent" ? { agent: a.agent || "", job: a.agent_job || "" }
      : a.job === "meme_now" ? { ...(a.format ? { format: a.format } : {}), ...(a.mode ? { mode: a.mode } : {}) } : {};
    if (a.job === "run_agent" && !agTeam().some(t => t.id === a.agent)) throw new Error("unknown agent " + a.agent);
    return [j[1] + (a.job === "run_agent" ? `: ${a.agent} ${a.agent_job || ""}` : ""), () => ccWf(j[0], inputs)];
  },
  set_switch(a) {
    const s = SWITCHES.find(x => x[0] === a.name); if (!s) throw new Error("unknown switch " + a.name);
    return [`Turn ${a.on ? "ON" : "OFF"}: ${s[1]}`, () => { S.data.studio.switches ||= {}; S.data.studio.switches[a.name] = !!a.on; S.dirty = true; return ccStudio(); }];
  },
  pause_slot: a => [`${a.paused ? "Pause" : "Resume"} ${label(ccSlot(a.slot).name)}`, () => { setProfile(a.slot, "paused", !!a.paused); return ccStudio(); }],
  set_times(a) {
    ccSlot(a.slot); const t = [...new Set((a.times || []).map(String))].sort();
    if (!t.length || t.some(x => !/^([01]\d|2[0-3]):[0-5]\d$/.test(x))) throw new Error("times must be HH:MM");
    return [`Posting times of ${label(a.slot)}: ${S.data.profiles[a.slot].times.join(", ")} → ${t.join(", ")}`, () => { studioProf(a.slot).times = t; changed(); return ccStudio(); }];
  },
  decide(a) {
    const p = (S.data.agents?.proposals || []).find(x => x.id === a.id); if (!p) throw new Error("no suggestion with id " + a.id);
    if (!["approved", "rejected"].includes(a.decision)) throw new Error("decision must be approved or rejected");
    return [`${a.decision === "approved" ? "Approve" : "Reject"}: “${p.title}”`, async () => { await agDecide(a.id, a.decision); if (S.dirty) throw new Error("save failed"); return a.decision; }];
  },
  ask_agent(a) {
    if (!AG_ASKABLE().some(t => t.id === a.agent)) throw new Error("agent must be one of " + AG_ASKABLE().map(t => t.id).join(", "));
    return [`Ask ${agName(a.agent)}: “${a.question}”`, async () => {
      const st = S.data.studio; st.agents ||= {}; st.agents.requests = [...(st.agents.requests || []), { id: "q" + Date.now(), agent: a.agent, text: String(a.question).slice(0, 600), at: now() | 0 }].slice(-30);
      S.dirty = true; await ccStudio(); return (await ccWf("agents.yml", { agent: a.agent, job: "ask" })) + "; answer on the AI team page";
    }];
  },
};
const ccLog = (action, what, result) => cs("/chat/log", { method: "POST", body: JSON.stringify({ action, what, result }) }).catch(() => { });

/* ---------- conversation loop ---------- */
function ccSystem() {
  return `You are the assistant inside Clip Studio, the owner's control panel for an automated short-video business: streamer clip accounts
(TikTok, Instagram, YouTube), Serbian Kick streamer clips, a Pinkove Zvezde TikTok (MaliGangster), Yugoslovenko memes and Tipsterko football tips.
Posting goes through Upload-Post; jobs run on GitHub Actions; settings saved here go to studio.json and apply from the next run.
Time now in Skopje: ${skHm(now())}. All times are Skopje time.
- Use the look tools for every number; never guess or invent data. Say when data is missing.
- When the owner asks you to do something, call the action tool directly. The app itself shows him a confirm card when needed, so don't ask "shall I?" first.
- You cannot delete clips, change keys, secrets, accounts or connected apps; say he can do that in Clip Studio himself.
- Reply short and plain for a phone screen, in the language he writes in. Use slot names (labels), not file names, unless asked.`;
}
async function ccSend(text) {
  text = (text || "").trim(); if (!text || CC.busy || CC.pending) return;
  CC.contents.push({ role: "user", parts: [{ text }] }); ccSave(); await ccLoop();
}
async function ccLoop() {
  CC.busy = true; ccPaint();
  try {
    for (let step = 0; step < 8; step++) {
      const d = await cs("/chat", { method: "POST", body: JSON.stringify({ system: ccSystem(), contents: CC.contents, tools: ccTools() }) });
      if (d.error || !d.parts) { CC.contents.push({ role: "model", parts: [{ text: "⚠️ " + (d.error || "No answer") }], err: 1 }); break; }
      if (CC.set) CC.set.used = d.used;
      d.parts.forEach((p, i) => { if (p.functionCall && !p.functionCall.id) p.functionCall.id = "c" + Date.now() + i; });
      CC.contents.push({ role: "model", parts: d.parts, model: d.model });
      const calls = d.parts.filter(p => p.functionCall).map(p => p.functionCall);
      if (!calls.length) break;
      CC.pending = { calls, done: [] };
      if (!(await ccWork())) return;          // waiting for the owner's Do it / Cancel
    }
  } catch (e) { CC.contents.push({ role: "model", parts: [{ text: "⚠️ " + e.message }], err: 1 }); }
  CC.busy = false; CC.pending = null; ccSave(); ccPaint();
}
async function ccWork() {   // handle tool calls in order; false = stopped at a confirm card
  const P = CC.pending;
  while (P.done.length < P.calls.length) {
    const c = P.calls[P.done.length], a = c.args || {};
    let res;
    try {
      if (CC_RUN[c.name]) res = { result: await CC_RUN[c.name](a) };
      else if (CC_ACT[c.name]) {
        const perm = ccPerm(c.name), [what, run] = CC_ACT[c.name](a);
        if (perm === "off") res = { error: "The owner switched this action off in Chat admin." };
        else if (perm === "confirm" && !P.ok) { P.card = { what, run, name: c.name }; CC.busy = false; ccPaint(); return false; }
        else { const r = await run(); ccLog(c.name, what, r); res = { result: r }; }
        P.ok = false; P.card = null;
      } else res = { error: "unknown tool" };
    } catch (e) { res = { error: String(e.message || e) }; P.ok = false; P.card = null; }
    P.done.push({ functionResponse: { id: c.id, name: c.name, response: res } });
  }
  CC.contents.push({ role: "user", parts: P.done }); CC.pending = null; ccSave();
  return true;
}
window.ccDecide = async yes => {
  const P = CC.pending; if (!P?.card) return;
  if (yes) { P.ok = true; CC.busy = true; ccPaint(); }
  else { const c = P.calls[P.done.length]; ccLog(c.name, P.card.what, "cancelled"); P.card = null;
    P.done.push({ functionResponse: { id: c.id, name: c.name, response: { error: "The owner pressed Cancel. Don't do it." } } }); }
  CC.busy = true;
  try { if (!(await ccWork())) return; } catch (e) { }
  await ccLoop();
};
window.ccAsk = () => { const el = $("#ccText"); const t = el.value; el.value = ""; ccSend(t); };
window.ccNew = () => { if (CC.busy) return; CC.contents = []; CC.pending = null; ccSave(); ccPaint(); };

/* ---------- view ---------- */
const CC_LOOK_WORD = { get_overview: "looked at today", get_posts: "looked at posts", get_queue: "looked at the queue", get_problems: "looked at problems",
  get_ai_team: "looked at the AI team", get_runs: "looked at job runs", get_settings: "looked at settings" };
function ccMsgs() {
  const out = [];
  for (const m of CC.contents) {
    if (m.role === "user" && m.parts.some(p => p.text)) out.push(`<div class="cc-msg me">${esc(m.parts.map(p => p.text || "").join(""))}</div>`);
    if (m.role === "user") {
      for (const p of m.parts) { const f = p.functionResponse; if (f && CC_ACT[f.name]) out.push(`<div class="cc-done ${f.response.error ? "no" : ""}">${f.response.error ? "✕ " + esc(f.response.error) : "✓ Done: " + esc(String(f.response.result))}</div>`); }
      continue;
    }
    const looks = m.parts.filter(p => p.functionCall && CC_RUN[p.functionCall.name]).map(p => CC_LOOK_WORD[p.functionCall.name]);
    if (looks.length) out.push(`<div class="cc-chip">🔎 ${esc([...new Set(looks)].join(" · "))}</div>`);
    const t = m.parts.map(p => p.text || "").join("").trim();
    if (t) out.push(`<div class="cc-msg ai ${m.err ? "err" : ""}">${md(t)}${m.model ? `<span class="cc-model">${esc(m.model)}</span>` : ""}</div>`);
  }
  const card = CC.pending?.card;
  if (card) out.push(`<div class="cc-card"><div class="muted small">Confirm action</div><b>${esc(card.what)}</b>
    <div class="row" style="margin-top:10px"><button class="primary" onclick="ccDecide(true)">Do it</button><button onclick="ccDecide(false)">Cancel</button></div></div>`);
  if (CC.busy) out.push(`<div class="cc-msg ai typing"><span></span><span></span><span></span></div>`);
  return out.join("") || `<div class="cc-empty"><b>Ask anything or give a command</b>
    ${["How did every account do today?", "Why did the last post fail?", "Which streamer gets the most views this week?", "Pause MaliGangster for today", "Run a test post", "What is the AI team working on?"]
      .map(q => `<button class="small" onclick="ccSend(${esc(JSON.stringify(q))})">${esc(q)}</button>`).join("")}</div>`;
}
const ccInfo = () => CC.set ? `${esc(CC.set.model)} · ${CC.set.used}/${CC.set.daily_limit} messages today` : "…";
function ccPaint() {
  const el = $("#ccMsgs"); if (!el) return;
  const inf = $("#ccInfo"); if (inf) inf.innerHTML = ccInfo();
  el.innerHTML = ccMsgs(); el.scrollTop = 1e9;
  const b = $("#ccSend"); if (b) b.disabled = CC.busy || !!CC.pending;
}
async function ccLoadSet() {
  if (CC.loading) return; CC.loading = true;
  try { CC.set = await cs("/chat/settings"); } catch { CC.set = null; } finally { CC.loading = false; }
  if (CC.admin) try { CC.log = await cs("/chat/log"); } catch { CC.log = []; }
  render();
}
function ccAdmin() {
  const s = CC.set; if (!s) return `<p class="muted">Loading…</p>`;
  const opt = m => `<option value="${m}" ${s.model === m ? "selected" : ""} ${m.startsWith("claude") && !s.claude ? "disabled" : ""}>${m}${m.startsWith("claude") ? " (paid, your Claude credit)" : " (free)"}</option>`;
  return `<div class="card cc-admin">
    <h3 style="margin-top:0">Chat admin</h3>
    <label class="cc-f"><span>Model</span><select id="ccModel">${s.models.map(opt).join("")}</select></label>
    <label class="cc-chk"><input type="checkbox" id="ccBackup" ${s.backup ? "checked" : ""}> If it fails, try the other models (Claude last)</label>
    <label class="cc-f"><span>Messages per day (limit)</span><input id="ccLimit" type="number" min="10" max="700" value="${s.daily_limit}"> <span class="muted small">used today: ${s.used}</span></label>
    <label class="cc-f"><span>Your rules for the chat</span><textarea id="ccRules" rows="5" placeholder="e.g. Always answer in Macedonian. Never pause Kai slots. Give numbers first.">${esc(s.rules)}</textarea></label>
    <div class="cc-f"><span>What the chat may do</span>
      ${Object.entries(CC_ACTIONS).map(([k, [l, d]]) => `<div class="cc-perm"><div><b>${l}</b>${d ? `<div class="muted small">${d}</div>` : ""}</div>
        <select data-perm="${k}">${[["auto", "Do it"], ["confirm", "Ask me first"], ["off", "Never"]].map(([v, t]) => `<option value="${v}" ${ccPerm(k) === v ? "selected" : ""}>${t}</option>`).join("")}</select></div>`).join("")}
      <div class="muted small" style="margin-top:6px">Never possible from chat: deleting clips, keys and secrets, connected accounts.</div></div>
    ${s.claude ? "" : `<div class="muted small">Claude models appear after the next “Deploy Clip Studio API” run (it uses your ANTHROPIC_API_KEY secret).</div>`}
    <div class="row" style="margin-top:10px"><button class="primary" onclick="ccSaveSet()">Save</button><button onclick="CC.admin=false;render()">Close</button></div>
    <h3>Actions history</h3>
    <div class="list">${(CC.log || []).slice(-40).reverse().map(l => `<div class="item"><div class="main"><b>${esc(l.what)}</b><div class="muted small">${l.at ? skHm(l.at) : ""} · ${esc(l.result)}</div></div></div>`).join("") || '<p class="muted">Nothing yet.</p>'}</div>
  </div>`;
}
window.ccSaveSet = async () => {
  const perms = {}; document.querySelectorAll("[data-perm]").forEach(e => { perms[e.dataset.perm] = e.value; });
  const r = await cs("/chat/settings", { method: "PUT", body: JSON.stringify({ model: $("#ccModel").value, backup: $("#ccBackup").checked,
    daily_limit: Number($("#ccLimit").value), rules: $("#ccRules").value, perms }) });
  if (r.error) return toast(r.error, 4000);
  CC.set = Object.assign(CC.set, r); toast("Chat settings saved ✓"); render();
};
window.ccOpenAdmin = () => { CC.admin = !CC.admin; ccLoadSet(); };

views.chat = () => {
  if (!S.session) return `<h1>Chat</h1><p class="muted">Sign in first: the chat runs through the Clip Studio API.</p>`;
  if (!CC.set && !CC.tried) { CC.tried = true; setTimeout(ccLoadSet, 0); }
  setTimeout(ccPaint, 0);
  const s = CC.set;
  return `<div class="cc-head"><div><h1 style="margin:0">Chat</h1><div class="sub" id="ccInfo" style="margin:2px 0 0">${ccInfo()}</div></div>
    <div class="row"><button class="small ghost" onclick="ccNew()">New chat</button><button class="small" onclick="ccOpenAdmin()">⚙ Admin</button></div></div>
    ${CC.admin ? ccAdmin() : ""}
    <div class="cc-wrap"><div id="ccMsgs" class="cc-msgs"></div>
    <div class="cc-input"><textarea id="ccText" rows="1" placeholder="Ask or tell it what to do…" onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();ccAsk()}"></textarea>
      <button class="primary" id="ccSend" onclick="ccAsk()">Send</button></div></div>`;
};
