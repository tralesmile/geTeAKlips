/* Create page (Clip Studio → Create): make one video together with the AI.
 *
 * Projects live in the Clip Studio API (worker/src/create.js); the heavy work is done by clipper/create.py in
 * GitHub Actions. This file is the guided conversation: start → recipe → footage → idea → one question at a time →
 * summary → (text to approve) → previews → account + time. Nothing is posted without a tap on Post or Plan. */
const CR = { list: null, styles: [], prefs: {}, p: null, id: "", timer: 0, up: null, ai: null, pick: {}, ver: {}, texts: {}, err: "" };
const CR_MAKE = { clips: ["✂️", "Clips from footage"], cartoon: ["🎨", "Cartoon + narrator"], pictures: ["📷", "Realistic pictures + narrator"], story: ["🎙️", "Story over gameplay"],
  quiz: ["❓", "Quiz"], wyr: ["⚖️", "Would you rather"], dub: ["🗣️", "Cartoon dub"] };
const CR_LEVEL = { good: ["Good to go", "ok"], ok: ["Fine", "ok"], risky: ["Risky", "warn"], blocked: ["Not allowed", "bad"] };
const crUrl = t => (String(t || "").match(/https?:\/\/[^\s]+/) || [""])[0];
const crNew = () => Array.from(crypto.getRandomValues(new Uint8Array(10)), b => "abcdefghijkmnpqrstuvwxyz23456789"[b % 32]).join("");
const crWait = s => s < 60 ? "less than a minute" : `${Math.round(s / 60)} min`;

/* ---------- talking to the API ---------- */
async function crApi(path, method = "GET", body) {
  if (!S.apiUrl || !S.session) throw new Error("Sign in first");
  const r = await fetch(S.apiUrl + "/create" + path, { method, headers: { Authorization: `Bearer ${S.session}`, "content-type": "application/json" }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
  if (r.status === 401) { logout(); throw new Error("signed out"); }
  const d = await r.json().catch(() => ({ error: `Server answer ${r.status}` }));
  if (!r.ok || d.error && !d.id) throw new Error(typeof d.error === "string" ? d.error : `Server answer ${r.status}`);
  return d;
}
const crOn = () => location.hash.slice(1).split("&")[0] === "create";
const crHashId = () => location.hash.slice(1).split("&")[1] || "";
const crFail = e => { CR.err = ""; toast(e.message || String(e), 6000); };
async function crLoadList() {
  try { const d = await crApi(""); CR.list = d.projects; CR.styles = d.styles; CR.prefs = d.prefs || {}; CR.err = ""; } catch (e) { CR.list = CR.list || []; CR.err = e.message; }
  if (crOn()) render();
}
async function crOpen(id) {
  CR.id = id; CR.p = null; CR.pick = {}; CR.ver = {}; CR.texts = {}; CR.ai = null; CR.sheet = null; CR.subs = {}; CR.subsOpen = 0;
  try { CR.p = await crApi("/p/" + id); if (!CR.list) crLoadList(); } catch (e) { if (CR.id !== id) return; toast(e.message, 5000); location.hash = "#create"; return; }
  if (CR.id === id && crOn()) { render(); crPoll(); }
}
const crSig = p => JSON.stringify([!!p.busy, p.error, p.brief ? 1 : 0, p.script ? 1 : 0, (p.clips || []).map(c => [c.n, c.versions.length, (c.accounts || []).filter(a => a.pick).length]), (p.posts || []).map(x => x.key + x.status)]);
function crPoll() {
  clearTimeout(CR.timer);
  const p = CR.p; if (!p || !crOn()) return;
  const going = (p.posts || []).some(x => x.status === "posting" || (x.status === "planned" && x.at <= now() + 60));
  if (!p.busy && !going) return;
  CR.timer = setTimeout(async () => {
    try {
      const n = await crApi("/p/" + p.id); if (!CR.p || CR.p.id !== n.id) return;
      const draft = CR.p.draft, was = CR.p; CR.p = n; CR.p.draft = draft || n.draft;                 // what you are typing here wins
      if (crSig(n) !== crSig(was)) {
        if (was.busy && !n.busy && !n.error) crArrived(was, n);
        crRedraw();
      } else { const b = $("#crbusy"); if (b && n.busy) b.outerHTML = crBusy(n); }
    } catch (e) { }
    crPoll();
  }, document.hidden ? 15000 : 4000);
}
function crRedraw() {                      // never pull a playing video or a half-typed text away
  const v = [...document.querySelectorAll("#view video")].some(x => !x.paused && !x.ended), a = document.activeElement;
  if (v || (a && /TEXTAREA|INPUT/.test(a.tagName) && a.value && a.closest("#view"))) { CR.late = true; const b = $("#crbusy"); if (b) b.outerHTML = `<button id="crbusy" class="primary" onclick="CR.late=false;render()">✨ Something new is ready. Show it</button>`; return; }
  render();
}
function crArrived(was, n) {
  const s = was.busy.step;
  if (s === "start") crDraft({ screen: "wizard", step: 0 });
  if (s === "script") crDraft({ screen: "script" });
  if (["make", "render", "change"].includes(s)) { crDraft({ screen: "clips" }); if (s === "change") CR.ver = {}; }
}

/* ---------- draft (your answers): kept here at once, saved to the server a moment later ---------- */
const crD = () => (CR.p.draft ||= { screen: "wizard", step: 0, answers: {} });
function crDraft(patch) {
  Object.assign(crD(), patch); crD().answers ||= {};
  clearTimeout(CR.saver); const id = CR.p.id, draft = CR.p.draft;
  CR.saver = setTimeout(() => crApi("/p/" + id, "PUT", { draft }).catch(() => { }), 900);
}
const crFlush = async () => { clearTimeout(CR.saver); await crApi("/p/" + CR.p.id, "PUT", { draft: crD() }); };
const crIdea = () => (CR.p.brief?.ideas || []).find(i => i.id === crD().idea);
async function crRun(step, data) {
  if (CR.sending) return; CR.sending = true;
  try { await crFlush(); const draft = CR.p.draft; CR.p = await crApi(`/p/${CR.p.id}/run`, "POST", { step, data }); CR.p.draft = draft; render(); scrollTo(0, 0); crPoll(); }
  catch (e) { crFail(e); } finally { CR.sending = false; }
}

/* ---------- start ---------- */
const CR_TRY = ["A funny vic about Mujo at the dentist, as a cartoon", "What if the internet stopped for one day, realistic pictures, English", "Best rage moments from Zile's newest stream", "Quiz: guess the Balkan city from 3 clues"];
window.crGo = async () => {
  const v = $("#crbox").value.trim(); if (!v && !CR.up) return toast("Paste a link or write what you want");
  if (CR.sending) return; CR.sending = true;
  const id = CR.up?.id || crNew(), url = crUrl(v), text = v.replace(url, "").trim();
  try {
    await crApi("/p/" + id, "PUT", { name: (text || url || "New video").slice(0, 50), start: { url, text, files: CR.up?.files || [] }, draft: { screen: "wizard", step: 0, answers: {} } });
    CR.up = null; await crApi(`/p/${id}/run`, "POST", { step: "start" }); CR.list = null; location.hash = "#create&" + id;
  } catch (e) { crFail(e); } finally { CR.sending = false; }
};
window.crTry = i => { const b = $("#crbox"); b.value = CR_TRY[i]; b.focus(); };
window.crDelete = async (id, ev) => {
  ev?.stopPropagation(); ev?.preventDefault();
  if (!confirm("Delete this project and its previews? Videos that are already posted stay online; planned posts are cancelled.")) return;
  try { await crApi("/p/" + id, "DELETE"); CR.list = (CR.list || []).filter(x => x.id !== id); toast("Deleted ✓"); if (crHashId()) location.hash = "#create"; else render(); } catch (e) { crFail(e); }
};
function crStatus(x) {
  const n = k => x.posts.filter(q => q.status === k).length;
  if (x.busy) return `<span class="pill cr-run">working…</span>`;
  if (n("failed") && !n("posted")) return `<span class="pill off">a post failed</span>`;
  if (x.error) return `<span class="pill off">needs you</span>`;
  if (n("planned")) return `<span class="pill tt">${n("planned")} planned</span>`;
  if (n("posted")) return `<span class="pill on">${n("posted")} posted</span>`;
  if (x.clips) return `<span class="pill on">${x.clips} ready to watch</span>`;
  return `<span class="pill">draft</span>`;
}
function crStart() {
  const L = CR.list || [];
  return `<h1>Create</h1><div class="sub">Make a video together with AI. Paste a video you like, or say what you want.</div>
  ${CR.err ? `<div class="banner">${esc(CR.err)}</div>` : ""}
  <div class="card cr-start"><label for="crbox"><b>What do we make?</b></label>
    <textarea id="crbox" rows="3" placeholder="Paste a TikTok, Reel or Short link, or write what you want. You can do both."></textarea>
    ${CR.up ? crUpBox() : ""}
    <div class="row cr-goes"><button class="primary cr-big" onclick="crGo()" ${CR.up && !CR.up.done ? "disabled" : ""}>Start ✨</button>
      <label class="btnlink cr-file">⬆ Upload a video<input type="file" accept="video/*" onchange="crPickFile(this,'ref')"></label></div>
    <div class="cr-try"><span class="muted small">For example:</span>${CR_TRY.map((t, i) => `<button class="rpchip" onclick="crTry(${i})">${esc(t)}</button>`).join("")}</div></div>
  ${CR.styles.length ? `<h2>Your saved styles</h2><div class="cr-styles">${CR.styles.map((s, i) => `<div class="card cr-style"><b>${CR_MAKE[s.make]?.[0] || "🎬"} ${esc(s.name)}</b><span class="muted small">${esc(s.idea?.what || "")}</span>
    <div class="row"><button class="small primary" onclick="crUseStyle(${i})">Make a new one</button><button class="small ghost" onclick="crDropStyle(${i})" aria-label="Delete style">✕</button></div></div>`).join("")}</div>` : ""}
  <h2>Your videos</h2>
  ${CR.list === null ? '<p class="muted">Loading…</p>' : L.length ? `<div class="cr-list">${L.map(x => `<a class="card cr-proj" href="#create&${x.id}">${x.thumb ? `<img src="${esc(x.thumb)}" alt="" loading="lazy">` : `<span class="cr-ph">${x.busy ? "⏳" : "📝"}</span>`}
    <div class="main"><b class="t">${esc(x.name)}</b><div class="muted small">${ago(x.updated)}</div>${crStatus(x)}</div>
    <button class="small ghost" onclick="crDelete('${x.id}',event)" aria-label="Delete ${esc(x.name)}">🗑</button></a>`).join("")}</div>`
      : '<p class="muted">Nothing yet. Your first video will show up here, and you can leave and come back any time.</p>'}`;
}

/* ---------- upload from the phone (in pieces, straight to the storage) ---------- */
const CR_PIECE = 80e6;
function crUpBox() {
  const u = CR.up, pct = u.size ? Math.round(u.sent / u.size * 100) : 0;
  return `<div class="cr-up" id="crup"><div class="spread"><span class="t">🎞 ${esc(u.name)}</span><span>${u.done ? "✓ uploaded" : u.error ? "stopped" : pct + "%"}</span></div><div class="cr-bar"><i style="width:${u.done ? 100 : pct}%"></i></div>
    ${u.error ? `<div class="cr-warn">${esc(u.error)} <button class="small" onclick="crSend()">Try again</button></div>` : u.done ? "" : '<div class="muted small">Keep this page open until it is done.</div>'}</div>`;
}
window.crPickFile = (input, kind) => {
  const f = input.files[0]; if (!f) return;
  if (f.size > 1.6e9) return toast("This file is over 1.6 GB. Cut a shorter part first.", 6000);
  const box = $("#crbox"), keep = box ? box.value : "", ext = (f.name.match(/\.(mp4|mov|webm|mkv|m4v)$/i) || [, "mp4"])[1].toLowerCase(), id = kind === "ref" ? crNew() : CR.p.id;
  const parts = Math.ceil(f.size / CR_PIECE), tag = kind + crNew().slice(0, 4);
  CR.up = { id, kind, f, name: f.name, size: f.size, sent: 0, next: 0, ok: 0, files: Array.from({ length: parts }, (_, i) => `cr_${id}_${tag}${parts > 1 ? `.part${String(i + 1).padStart(2, "0")}` : ""}.${ext}`) };
  render(); if ($("#crbox")) $("#crbox").value = keep; crSend();
};
window.crSend = async () => {
  const u = CR.up; u.error = "";
  const show = () => { const b = $("#crup"); if (b) b.outerHTML = crUpBox(); };
  while (u.next < u.files.length) {
    const i = u.next, blob = u.f.slice(i * CR_PIECE, (i + 1) * CR_PIECE);
    try {
      await new Promise((ok, no) => {
        const x = new XMLHttpRequest(); x.open("POST", `${S.apiUrl}/create/upload/${u.files[i]}`);
        x.setRequestHeader("Authorization", `Bearer ${S.session}`); x.setRequestHeader("content-type", "video/mp4");
        x.upload.onprogress = e => { u.sent = i * CR_PIECE + e.loaded; show(); };
        x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) { } x.status < 300 ? ok() : no(new Error(d.error || "Upload failed")); };
        x.onerror = () => no(new Error("The connection stopped.")); x.send(blob);
      });
      u.next++;
    } catch (e) {
      if (/422/.test(e.message)) { u.next++; continue; }          // this piece arrived already
      u.error = e.message; show(); return;
    }
  }
  if (CR.up !== u) return;
  u.done = true;
  if (u.kind === "src" && CR.p) { crDraft({ source: { type: "upload", files: u.files, name: u.name, own: crD().source?.own || false } }); CR.up = null; }
  const box = $("#crbox"), keep = box ? box.value : ""; render(); if ($("#crbox")) $("#crbox").value = keep;
};

/* ---------- the guided steps ---------- */
const CR_EXTRAS = { zoom: "zoom + shake on the best moment", progress: "progress bar", loop: "smooth loop at the end", backstory: "one line of context", question: "“who is right?” card at the end" };
const CR_EDIT = { calm: ["Calm", "Clean cuts, no effects", []], normal: ["Normal", "Zoom on the best moment, progress bar", ["zoom", "progress"]], lively: ["Lively", "Zoom, context line, question at the end", ["zoom", "progress", "backstory", "question"]] };
const crEditOf = ex => !ex?.length ? "calm" : ex.includes("question") || ex.includes("backstory") ? "lively" : "normal";
function crQuestions() {                                  // [{id, ask, help, opts:[[value,label,hint]], best}]
  const i = crIdea(), b = CR.p.brief, look = i?.look || {}, foot = crD().path === "footage", q = [];
  if (!i) return q;
  if (i.make !== "dub") q.push({ id: "lang", ask: "Which language is the video in?", help: foot ? "For the hook, title and voice. If people speak another language, the subtitles are translated." : "", opts: [["sr", "Serbian", "Balkan accounts"], ["en", "English", "MaloGaze, Biciklom TikTok"]], best: i.lang });
  if (i.make !== "dub" && i.make !== "quiz" && i.make !== "wyr") q.push({ id: "length", ask: "How long?", opts: foot ? [["short", "Short", "12–20 seconds, most people watch to the end"], ["medium", "Medium", "20–35 seconds"], ["long", "Long", "35–60 seconds, needs a real story"]]
    : [["short", "Short", "about 20 seconds"], ["medium", "Medium", "about 40 seconds"], ["long", "Long", "about 1 minute"]], best: look.length });
  if (foot) {
    q.push({ id: "voice", ask: "Should our commentator talk over it?", help: "Someone else's footage with only subtitles can get limited on Instagram and YouTube. Our own funny commentary makes it ours.", opts: [[true, "Yes, add the commentator", "Safest for reach"], [false, "No, keep it clean", "Best for TikTok or your own footage"]], best: crD().source?.own ? false : look.voice });
    q.push({ id: "captions", ask: "Which subtitles?", opts: [["karaoke", "Word by word", "The spoken word turns yellow and bigger"], ["classic", "Classic", "Simple white text, spoken word yellow"], ["off", "None", ""]], best: look.captions });
    q.push({ id: "layout", ask: "How should the picture sit?", opts: [["auto", "Let AI decide", "Face on top and game below, or it follows the person"], ["full", "Fill the screen", "Cuts the sides off"], ["wide", "Show everything", "Whole picture in the middle, blurred edges"]], best: look.layout });
    q.push({ id: "edit", ask: "How lively should the edit be?", opts: Object.entries(CR_EDIT).map(([k, v]) => [k, v[0], v[1]]), best: crEditOf(look.extras) });
    q.push({ id: "count", ask: "How many clips do you want to choose from?", opts: [[1, "1", ""], [2, "2", ""], [3, "3", ""], [5, "5", "takes longer"]], best: 3 });
  }
  for (const x of b.questions || []) if (x.path === "any" || x.path === crD().path) q.push({ id: x.id, ask: x.ask, opts: x.options.map(o => [o, o, ""]), best: x.options[x.best] ?? x.options[0], note: true });
  return q;
}
function crSteps() {
  const b = CR.p.brief, link = CR.p.start?.url || CR.p.start?.files?.length;
  const s = [["recipe"], ["footage"], ["idea"]];
  if (!link && b && !b.from_style) s[0] = ["found"];
  if (b?.from_style) { s.shift(); if (crD().path === "original") return [["subject"], ["check"]]; return [["footage"], ["check"]]; }
  for (const q of crQuestions()) s.push(["q", q]);
  s.push(["check"]);
  return s;
}
window.crNext = (n = 1) => { const max = crSteps().length - 1; crDraft({ step: Math.max(0, Math.min(max, (crD().step || 0) + n)) }); CR.ai = null; render(); scrollTo(0, 0); };
window.crJump = k => { crDraft({ step: k, screen: "wizard" }); CR.ai = null; render(); scrollTo(0, 0); };
window.crCheck = () => crJump(crSteps().length - 1);
window.crAnswer = (id, k) => {
  const q = crQuestions().find(x => x.id === id), v = q.opts[k][0], a = crD().answers;
  a[id] = v; const own = $("#crown")?.value.trim(); if (own) (a.own ||= {})[id] = own; else if (a.own) delete a.own[id];
  crNext();
};
window.crOwn = id => {                                      // answer in his own words: AI's pick + the note
  const t = $("#crown").value.trim(); if (!t) return toast("Write your answer first, or tap one above");
  const q = crQuestions().find(x => x.id === id), a = crD().answers; a[id] ??= q.best; (a.own ||= {})[id] = t; crNext();
};
const crVal = q => crD().answers[q.id] ?? q.best;
const crUsual = id => { const c = (CR.prefs.choices || {})[id === "edit" ? "" : id]; if (!c) return null; const [k, n] = Object.entries(c).sort((a, b) => b[1] - a[1])[0] || []; return n >= 1.8 ? k : null; };
const crSame = (v, u) => u != null && (typeof v === "boolean" ? (v ? "yes" : "no") : String(v)) === u;

function crFrame(title, help, body, foot = "") {
  const n = crSteps().length, k = crD().step || 0;
  return `<div class="cr-wiz"><div class="cr-top"><button class="small ghost" onclick="${k ? "crNext(-1)" : "location.hash='#create'"}">← ${k ? "Back" : "All videos"}</button>
    <div class="cr-dots" role="img" aria-label="Step ${k + 1} of ${n}"><i style="width:${Math.round((k + 1) / n * 100)}%"></i></div><span class="muted small">${crD().idea ? `${k + 1}/${n}` : ""}</span></div>
    ${crErr()}<h2 class="cr-q">${title}</h2>${help ? `<p class="muted cr-help">${help}</p>` : ""}${body}${foot}${crTalk()}</div>`;
}
const crOpt = (on, act, name, hint, tags = "") => `<button class="cr-opt${on ? " on" : ""}" onclick="${act}"><span class="cr-ot"><b>${name}</b>${tags}</span>${hint ? `<span class="muted small">${hint}</span>` : ""}</button>`;
const CR_STAR = '<span class="pill on">★ AI\'s pick</span>', CR_USUAL = '<span class="pill">you usually pick this</span>';

const crStep = {
  recipe() {
    const b = CR.p.brief, r = b.recipe, row = (t, v) => v ? `<div class="cr-row"><span>${t}</span><div>${esc(v)}</div></div>` : "";
    return crFrame("Here's how this video works", b.link_title ? `“${esc(b.link_title)}”${b.link_by ? ` by ${esc(b.link_by)}` : ""}. I use it only for its style and never re-upload it.` : "I use it only for its style and never re-upload it.",
      `<div class="card cr-recipe">${row("What", r.what)}${row("Hook", r.hook)}${row("Cuts", r.cuts)}${row("Text", r.captions)}${row("Sound", r.sound)}${row("Length", r.length)}${row("Why it works", r.why)}</div>${crNote(b)}`,
      `<button class="primary cr-big" onclick="crNext()">Got it, next</button>`);
  },
  found() {
    const b = CR.p.brief, L = b.looked_at || [];
    return crFrame("What I understood", "", `<div class="card"><p style="margin-top:0">${esc(b.recipe.what)}</p>${b.recipe.why ? `<p class="muted small" style="margin:0">${esc(b.recipe.why)}</p>` : ""}</div>${crNote(b)}
      ${L.length ? `<h3 class="cr-h3">Popular videos like it on YouTube</h3><div class="card list">${L.map(x => `<div class="item"><div class="main"><a class="t" style="display:block" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a></div><div class="views">${fmt(x.views)}</div></div>`).join("")}</div>` : `<p class="muted small">I couldn't search for similar videos this time, so the ideas come from what the AI knows and your own results.</p>`}`,
      `<button class="primary cr-big" onclick="crNext()">Show me the ideas</button>`);
  },
  footage() {
    const d = crD(), b = CR.p.brief, s = d.source || {}, g = b.source || {}, known = crStreamers().find(x => x.name === g.streamer), t = CR.srcTab ?? (s.type || (d.path === "original" ? "" : ""));
    const only = b.from_style, search = g.search || g.guess;
    const box = t === "url" ? `<div class="card cr-src"><input id="crsrc" placeholder="Link to the full video or stream" value="${esc(s.type === "url" ? s.url : "")}">${crPart(s)}
        ${search ? `<p class="muted small">Can't find it? <a href="https://www.youtube.com/results?search_query=${encodeURIComponent(search)}" target="_blank" rel="noopener">Search YouTube for “${esc(search)}” ↗</a></p>` : ""}
        <p class="muted small">Kick, Twitch and TikTok links work best. YouTube often blocks our server; then upload the file.</p>${crOwnBox(s)}<button class="primary" onclick="crSrc('url')">Use this video</button></div>`
      : t === "upload" ? `<div class="card cr-src">${CR.up?.kind === "src" ? crUpBox() : s.type === "upload" && s.files?.length ? `<p style="margin-top:0">🎞 ${esc(s.name)} <span class="pill on">uploaded</span></p>` : ""}
        <label class="btnlink cr-file">⬆ ${s.type === "upload" ? "Choose another file" : "Choose a video"}<input type="file" accept="video/*" onchange="crPickFile(this,'src')"></label>${s.type === "upload" && s.files?.length ? crPart(s) + crOwnBox(s) + `<button class="primary" onclick="crSrc('upload')">Use this file</button>` : '<p class="muted small">Up to 1.6 GB. Everything you upload here is on a public link until it is deleted after about 3 weeks.</p>'}</div>`
      : t === "streamer" ? `<div class="cr-chips">${crStreamers().map(x => `<button class="rpchip${s.streamer === x.name ? " on" : ""}" onclick="crSrc('streamer','${esc(x.name)}')">${esc(x.credit || x.name)}</button>`).join("")}</div>` : "";
    return crFrame("Where is the footage?", g.guess ? `I think it comes from <b>${esc(g.guess)}</b>${g.sure === "high" ? "" : g.sure === "medium" ? " (not fully sure)" : " (just a guess)"}. Or we make something of our own.` : "Give me the full video, or let's make something of our own.",
      `<div class="cr-opts">${known ? crOpt(s.type === "streamer" && s.streamer === known.name, `crSrc('streamer','${esc(known.name)}')`, `Use ${esc(known.credit || known.name)}'s newest stream`, "I find the best moments myself", CR_STAR) : ""}
        ${crOpt(t === "url", "crTab('url')", "🔗 I have a link", "Full video, stream or VOD")}${t === "url" ? box : ""}
        ${crOpt(t === "upload", "crTab('upload')", "⬆ Upload from my phone", "Your own recording or a saved video")}${t === "upload" ? box : ""}
        ${crOpt(t === "streamer", "crTab('streamer')", "🎮 One of my streamers", "The newest finished stream")}${t === "streamer" ? box : ""}
        ${only ? "" : crOpt(d.path === "original" && !t, "crOriginal()", "🎨 No footage: make an original one", "Cartoon, pictures, story, quiz … Safest for every platform")}</div>`);
  },
  idea() {
    const d = crD(), b = CR.p.brief, L = b.ideas.filter(i => i.path === d.path), fav = L.some(i => i.id === b.favourite) ? b.favourite : L[0]?.id;
    return crFrame("Pick an idea", "Want something else? Tell me at the bottom and I'll think of new ones.",
      `<div class="cr-opts">${L.map(i => `<button class="cr-opt cr-idea${d.idea === i.id ? " on" : ""}" onclick="crPickIdea('${i.id}')"><span class="cr-ot"><b>${esc(i.title)}</b>${i.id === fav ? CR_STAR : ""}</span>
        <span>${esc(i.what)}</span>${i.hook ? `<span class="cr-hook">“${esc(i.hook)}”</span>` : ""}<span class="muted small">${CR_MAKE[i.make][0]} ${CR_MAKE[i.make][1]} · ${i.lang === "sr" ? "Serbian" : "English"}${i.why ? ` · ${esc(i.why)}` : ""}</span></button>`).join("") || '<p class="muted">No ideas for this choice yet. Ask for some below.</p>'}</div>`);
  },
  q(q) {
    const a = crD().answers, u = crUsual(q.id);
    return crFrame(esc(q.ask), q.help ? esc(q.help) : "", `<div class="cr-opts">${q.opts.map(([v, n, h], k) => crOpt((a[q.id] ?? null) === v, `crAnswer('${q.id}',${k})`, esc(n), esc(h), (v === q.best ? CR_STAR : "") + (crSame(v, u) ? CR_USUAL : ""))).join("")}</div>
      <div class="cr-own"><input id="crown" placeholder="Or say it in your own words" value="${esc(a.own?.[q.id] || "")}" onkeydown="if(event.key==='Enter')crOwn('${q.id}')"><button onclick="crOwn('${q.id}')">OK</button></div>`,
      `<button class="ghost cr-skip" onclick="crCheck()">Skip the rest, use the AI's picks →</button>`);
  },
  subject() {
    return crFrame("What should this one be about?", `Style: ${esc(crIdea()?.title || "")}`, `<textarea id="crsubj" rows="3" placeholder="For example: Mujo buys an electric car">${esc(crD().answers.wish || "")}</textarea>`,
      `<button class="primary cr-big" onclick="crD().answers.wish=$('#crsubj').value.trim();crNext()">Next</button>`);
  },
  check() {
    const d = crD(), i = crIdea(), foot = d.path === "footage", s = d.source || {}, Q = crQuestions(), base = crSteps().findIndex(x => x[0] === "q");
    if (!i) return crFrame("Pick an idea first", "", "", `<button class="primary" onclick="crJump(${crSteps().findIndex(x => x[0] === "idea")})">Choose an idea</button>`);
    const src = s.type === "url" ? s.url : s.type === "upload" ? s.name : s.type === "streamer" ? `${s.streamer}'s newest stream` : "", noSrc = foot && !src;
    const line = (t, v, k) => `<button class="cr-line" onclick="crJump(${k})"><span>${t}</span><b>${esc(v)}</b><i>Change</i></button>`, at = n => crSteps().findIndex(x => x[0] === n);
    return crFrame("Ready to make it", "Tap a line to change it.", `<div class="card cr-sum">${at("idea") >= 0 ? line("Idea", i.title, at("idea")) : ""}${foot ? line("Footage", src || "not chosen yet", at("footage")) : ""}
      ${base >= 0 ? Q.map((q, k) => line(esc(crShort[q.id] || q.ask), (d.answers.own?.[q.id] ? `${d.answers.own[q.id]}` : (q.opts.find(o => o[0] === crVal(q)) || [, "—"])[1]), base + k)).join("") : ""}</div>
      ${foot ? `<label class="cr-lab">Your own hook <span class="muted">(optional, words on the screen at the start)</span><input id="crhook" maxlength="70" placeholder="${esc(i.hook)}" value="${esc(d.answers.hook || "")}" onchange="crD().answers.hook=this.value.trim();crDraft({})"></label>` : ""}
      <label class="cr-lab">Anything else I should know? <span class="muted">(optional)</span><textarea id="crwish" rows="2" placeholder="For example: only moments where he laughs" onchange="crD().answers.wish=this.value.trim();crDraft({})">${esc(d.answers.wish || "")}</textarea></label>`,
      `<button class="primary cr-big" onclick="crMake()" ${noSrc ? "disabled" : ""}>${foot ? `Make ${crVal(Q.find(q => q.id === "count") || { id: "count", best: 3 })} ${crVal(Q.find(q => q.id === "count") || { id: "count", best: 3 }) === 1 ? "clip" : "clips"}` : i.make === "dub" ? "Make the dub" : "Write the text first"}</button>
      <p class="muted small">${foot ? `Takes about ${crMinutes(Q, s)} minutes. You can close the page; your phone gets a message.` : i.make === "dub" ? "Takes 15 to 40 minutes. Your phone gets a message." : "Takes a minute or two. You read and approve the text before I make the video."}</p>`);
  },
};
const crMinutes = (Q, s) => { const v = id => crVal(Q.find(q => q.id === id) || { id, best: id === "count" ? 3 : false }), long = s.type === "streamer" || /kick|twitch/.test(s.url || ""), m = 5 + (long ? 10 : 0) + v("count") * (v("voice") ? 7 : 3); return `${Math.round(m * .8 / 5) * 5 || 5} to ${Math.ceil(m * 1.3 / 5) * 5}`; };   // measured 27 Dec
const crShort = { lang: "Language", length: "Length", voice: "Commentator", captions: "Subtitles", layout: "Picture", edit: "Edit", count: "Clips" };
const crNote = b => b.gambling ? `<div class="banner">This looks like a casino video. Your rule is no casino clips, so I'd use only the style on another topic.</div>`
  : b.category === "film_series" ? `<div class="banner">This is film or series footage. It can't go on your current accounts (that waits for the new film-recap account). The style still works with other footage or as an original video.</div>`
  : b.category === "owned_cartoon" ? `<div class="banner">Someone still owns this cartoon, so we can't use its footage. We can make an original cartoon or dub an old free one.</div>`
  : ["reality", "pinkove_zvezde"].includes(b.category) ? `<div class="banner">Reality footage only goes on your reality accounts. I'll offer only those at the end.</div>` : "";
const crStreamers = () => (S.data.cfg.streamers || []).filter(s => s.url && !["pink", "reality"].includes(s.name)).sort((a, b) => !!a.paused - !!b.paused);
const crPart = s => `<div class="row cr-part"><span class="muted small">Only a part? (optional)</span><input id="crfrom" placeholder="from 1:20:00" value="${esc(s.from || "")}"><input id="crto" placeholder="to 1:45:00" value="${esc(s.to || "")}"></div>`;
const crOwnBox = s => `<label class="toggle"><input type="checkbox" id="crmine" ${s.own ? "checked" : ""}> I filmed this myself</label>`;
window.crTab = t => { CR.srcTab = CR.srcTab === t ? "" : t; render(); };
window.crOriginal = () => { crDraft({ path: "original", source: null, idea: crIdea()?.path === "original" ? crD().idea : null }); CR.srcTab = ""; crNext(); };
window.crSrc = (type, name) => {
  const d = crD(), from = $("#crfrom")?.value.trim() || "", to = $("#crto")?.value.trim() || "", own = !!$("#crmine")?.checked, ok = t => !t || /^\d{1,2}(:\d{1,2}){0,2}$/.test(t);
  if (!ok(from) || !ok(to)) return toast("Write times like 1:20:00 or 4:30");
  let source;
  if (type === "url") { const u = crUrl($("#crsrc").value); if (!u) return toast("Paste the link first"); source = { type, url: u, from, to, own }; }
  if (type === "upload") source = Object.assign({}, d.source, { from, to, own });
  if (type === "streamer") source = { type, streamer: name };
  crDraft({ path: "footage", source, idea: crIdea()?.path === "footage" ? d.idea : null }); CR.srcTab = undefined; crNext();
};
window.crPickIdea = id => { const d = crD(); if (d.idea !== id) { const keep = { wish: d.answers.wish, own: {} }; d.answers = keep; } crDraft({ idea: id }); crNext(); };
function crPayload() {
  const d = crD(), i = crIdea(), Q = crQuestions(), a = {}, own = d.answers.own || {};
  for (const q of Q) if (!q.note) a[q.id] = crVal(q);
  if (a.edit) { a.extras = CR_EDIT[a.edit][2]; delete a.edit; }
  a.lang ||= i.lang; a.length ||= i.look.length; a.hook = d.answers.hook || ""; a.wish = d.answers.wish || "";
  a.notes = [...Q.filter(q => q.note).map(q => ({ q: q.ask, a: String(own[q.id] || crVal(q)) })), ...Q.filter(q => !q.note && own[q.id]).map(q => ({ q: q.ask, a: own[q.id] }))];
  return { path: d.path, make: i.make, idea: i, source: d.source, answers: a };
}
window.crMake = () => {
  const w = $("#crwish"), h = $("#crhook"); if (w) crD().answers.wish = w.value.trim(); if (h) crD().answers.hook = h.value.trim();
  const x = crPayload();
  if (CR.p.brief.from_style && x.path === "original" && x.answers.wish) x.idea = Object.assign({}, x.idea, { title: x.answers.wish.slice(0, 60), what: x.answers.wish, hook: "" });
  crRun(x.path === "footage" ? "make" : x.make === "dub" ? "render" : "script", x);
};

/* ---------- talk to the AI at any step: answers at once, can change your choices or bring new ideas ---------- */
const crTalk = () => `<div class="cr-talk">${CR.ai ? `<div class="cr-say${CR.ai.busy ? " busy" : ""}">${CR.ai.busy ? "Thinking…" : esc(CR.ai.text)}</div>` : ""}<div class="cr-own"><input id="crask" placeholder="Ask the AI or tell it what you want" onkeydown="if(event.key==='Enter')crAsk()"><button onclick="crAsk()" ${CR.ai?.busy ? "disabled" : ""}>Send</button></div></div>`;
window.crAsk = async () => {
  const t = $("#crask").value.trim(); if (!t || CR.ai?.busy) return;
  const p = CR.p, d = crD(), Q = crQuestions(), step = crSteps()[d.step || 0] || ["check"]; CR.ai = { busy: true }; render();
  const ideaShape = p.brief.ideas[0];
  const sys = `You help the owner of short-video accounts (Balkan and US viewers) make ONE video, step by step, in Clip Studio. He is not a programmer. Answer in short plain English (max 3 sentences), concrete, with your own opinion.
THE VIDEO: ${JSON.stringify(p.brief.recipe)}. HIS WISH: ${p.start?.text || "-"}
WHERE HE IS NOW: ${step[0] === "q" ? "question: " + step[1].ask : step[0]}. PATH: ${d.path || "not chosen"} (footage = clips from existing video, original = made from scratch)
HIS CHOICES: ${JSON.stringify(Object.fromEntries(Q.map(q => [q.id, crVal(q)])))}. CHOSEN IDEA: ${JSON.stringify(crIdea() || null)}
QUESTIONS AND ALLOWED VALUES: ${JSON.stringify(Q.map(q => ({ id: q.id, ask: q.ask, values: q.opts.map(o => o[0]) })))}
IDEAS HE SAW: ${JSON.stringify(p.brief.ideas.map(i => i.title))}
RULES: other people's footage needs our own commentary or story to be safe on Instagram and YouTube; no casino, politics, violence or sex; never suggest tricks to hide where a video comes from; nobody can promise that a platform won't limit a video; Serbian always in latinica with č ć š ž đ.
Reply ONLY with JSON: {"reply": "your answer", "set": {question id: allowed value, only if he asks to change it}, "wish": "his wish for the video in one sentence, only if he gave a new one", "ideas": [only if he wants other ideas: 3 new ones in exactly this shape: ${JSON.stringify(ideaShape)}; path "footage" goes with make "clips"; path "original" with cartoon, pictures, story, quiz, wyr or dub]}`;
  try {
    const r = await cs("/ai", { method: "POST", body: JSON.stringify({ contents: [{ role: "user", parts: [{ text: sys + "\n\nHE SAYS: " + t }] }], generationConfig: { maxOutputTokens: 8192, responseMimeType: "application/json" }, models: ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"] }) });
    if (!r.text) throw new Error(r.error || "no answer");
    const j = JSON.parse(r.text.slice(r.text.indexOf("{"), r.text.lastIndexOf("}") + 1));
    if (CR.p?.id !== p.id) return;
    const done = [];
    for (const [k, v] of Object.entries(j.set || {})) { const q = Q.find(x => x.id === k), o = q?.opts.find(x => String(x[0]) === String(v)); if (o) { d.answers[k] = o[0]; done.push(`${crShort[k] || q.ask}: ${o[1]}`); } }
    if (j.wish) d.answers.wish = [d.answers.wish, String(j.wish).slice(0, 300)].filter(Boolean).join(". ");
    const fresh = (Array.isArray(j.ideas) ? j.ideas : []).map((i, k) => crTidy(i, k)).filter(Boolean);
    if (fresh.length) { p.brief.ideas = [...fresh, ...p.brief.ideas]; p.brief.favourite = fresh[0].id; d.more = [...fresh, ...(d.more || [])].slice(0, 12); if (d.path && fresh.every(i => i.path !== d.path)) d.path = fresh[0].path; const k = crSteps().findIndex(x => x[0] === "idea"); if (k >= 0 && d.path) d.step = k; }
    CR.ai = { text: String(j.reply || "Done.") + (done.length ? `\n✓ ${done.join(", ")}` : "") + (fresh.length ? `\n✓ ${fresh.length} new idea${fresh.length > 1 ? "s" : ""} added` : "") };
    crDraft({});
  } catch (e) { CR.ai = { text: /quota/i.test(e.message) ? "The free AI limit is used up for now. You can still tap the choices and go on." : "I couldn't answer just now. Try once more." }; }
  render(); const el = $(".cr-say"); if (el) el.scrollIntoView({ block: "center" });
};
function crTidy(i, k) {
  if (!i || !i.title) return null;
  const foot = i.path === "footage", l = i.look || {};
  return { id: `a${Date.now() % 1e7}${k}`, path: foot ? "footage" : "original", make: foot ? "clips" : (CR_MAKE[i.make] && i.make !== "clips" ? i.make : "cartoon"), title: String(i.title).slice(0, 60), what: String(i.what || "").slice(0, 300), why: String(i.why || "").slice(0, 220),
    hook: String(i.hook || "").slice(0, 70), lang: i.lang === "en" ? "en" : "sr", account: String(i.account || ""), look: { length: ["short", "medium", "long"].includes(l.length) ? l.length : "medium", captions: ["karaoke", "classic", "off"].includes(l.captions) ? l.captions : "karaoke",
      layout: ["auto", "full", "wide"].includes(l.layout) ? l.layout : "auto", voice: l.voice !== false, extras: (Array.isArray(l.extras) ? l.extras : []).filter(x => CR_EXTRAS[x]) } };
}

/* ---------- the text of an original video ---------- */
function crScript() {
  const s = CR.p.script, f = (k, t, rows = 1, v = s[k]) => `<label class="cr-lab">${t}<textarea rows="${rows}" oninput="crEdit('${k}',this.value)">${esc(v || "")}</textarea></label>`;
  const body = s.scenes ? s.scenes.map((x, i) => `<div class="card cr-scene"><div class="spread"><b>Scene ${i + 1}</b>${s.scenes.length > 3 ? `<button class="small ghost" onclick="crScene(${i})">Remove</button>` : ""}</div>
      <textarea rows="3" aria-label="What the narrator says" oninput="CR.p.script.scenes[${i}].text=this.value">${esc(x.text)}</textarea>
      <details><summary class="muted small">Picture</summary><textarea rows="3" aria-label="Picture" oninput="CR.p.script.scenes[${i}].picture=this.value">${esc(x.picture)}</textarea></details></div>`).join("")
    : s.story != null ? f("story", "The story", 12) : s.clues ? `${f("head", "Big words on top")}${s.clues.map((c, i) => `<label class="cr-lab">Clue ${i + 1}<textarea rows="2" oninput="CR.p.script.clues[${i}]=this.value">${esc(c)}</textarea></label>`).join("")}${f("answer", "Answer")}${f("fact", "Fun fact", 2)}`
    : (s.rounds || []).map((r, i) => `<div class="card cr-scene"><b>Round ${i + 1}</b>${r.map((o, k) => `<textarea rows="1" aria-label="Option ${k + 1}" oninput="CR.p.script.rounds[${i}][${k}]=this.value">${esc(o)}</textarea>`).join('<div class="muted small">or</div>')}</div>`).join("");
  return `<div class="cr-wiz"><div class="cr-top"><button class="small ghost" onclick="crJump(crSteps().length-1)">← Back to the choices</button></div>${crErr()}
    <h2 class="cr-q">Read the text first</h2><p class="muted cr-help">Change any word you want. A second AI already checked it${s.score ? "" : " for spelling"}. Nothing is made until you press the button.</p>
    ${s.doubt ? `<div class="banner"><b>Check this fact:</b> ${esc(s.doubt)}</div>` : ""}${f("title", "Words on the screen at the start")}${body}${f("caption", "Text under the post", 3)}
    <div class="row cr-goes"><button class="primary cr-big" onclick="crRender()">Looks good, make the video</button></div>
    <div class="cr-own"><input id="crredo" placeholder="What should be different? (optional)"><button onclick="crRewrite()">Write it again</button></div></div>`;
}
window.crEdit = (k, v) => { CR.p.script[k] = v; };
window.crScene = i => { CR.p.script.scenes.splice(i, 1); render(); };
window.crRender = () => crRun("render", Object.assign({}, CR.p.settings || {}, { script: CR.p.script }));
window.crRewrite = () => {
  const t = $("#crredo").value.trim(), x = JSON.parse(JSON.stringify(CR.p.settings || crPayload())); x.answers ||= {};
  x.answers.notes = [...(x.answers.notes || []), { q: "What should be different from the last text", a: t || "Something clearly different and stronger" }]; crRun("script", x);
};

/* ---------- previews, changes, accounts ---------- */
const crClip = n => CR.p.clips.find(c => c.n === n), crVer = c => c.versions.find(v => v.v === CR.ver[c.n]) || c.versions[c.versions.length - 1];
const crVoiceOn = (c, v) => c.path === "original" || !!v.spec?.settings?.voice;
function crClips() {
  const p = CR.p, notes = p.notes || [];
  return `<div class="cr-head"><div class="cr-top"><button class="small ghost" onclick="location.hash='#create'">← All videos</button><span></span><button class="small ghost" onclick="crDelete('${p.id}')">🗑 Delete</button></div>
    <h2 class="cr-q">${esc(p.name)}</h2>${p.busy ? crBusy(p) : ""}${crErr()}
    ${notes.length ? `<div class="banner">${notes.map(esc).join("<br>")}</div>` : ""}</div>
    <div class="cr-clips">${p.clips.map(crCard).join("")}</div>
    <div class="row cr-after"><button onclick="crJump(${Math.max(0, crSteps().findIndex(x => x[0] === "idea"))})">✨ Make more with another idea</button><button onclick="crSaveStyle()">⭐ Save this style</button></div>${CR.sheet ? crSheet() : ""}`;
}
function crCard(c) {
  const v = crVer(c), P = CR.p.posts || [], mine = P.filter(x => x.clip === c.n), busy = !!CR.p.busy, voice = crVoiceOn(c, v), t = CR.texts[c.n] || {};
  const quick = c.path === "footage" ? ["Shorter", "Start earlier", "Funnier hook", voice ? "Without the commentator" : "Add the commentator", "Calmer edit"] : c.make === "dub" ? [] : ["Funnier", "Shorter", "Stronger first sentence", "Better ending"];
  return `<article class="card cr-clip"><video src="${esc(v.url)}" ${v.thumb ? `poster="${esc(v.thumb)}" preload="none"` : 'preload="metadata"'} controls playsinline></video>
    <div class="cr-side"><div class="spread"><b>${CR_MAKE[c.make][0]} ${CR.p.clips.length > 1 ? `Clip ${CR.p.clips.indexOf(c) + 1}` : "Your video"}</b><span class="muted small">${Math.round(v.seconds)} s</span></div>
    ${c.versions.length > 1 ? `<div class="cr-chips" role="group" aria-label="Versions">${c.versions.map(x => `<button class="rpchip${x.v === v.v ? " on" : ""}" onclick="CR.ver[${c.n}]=${x.v};render()">Version ${x.v}</button>`).join("")}</div>` : ""}
    ${v.v > 1 ? `<div class="muted small">${esc(v.note)}</div>` : c.why ? `<div class="muted small">${esc(c.why)}</div>` : v.note && v.note !== "First version" ? `<div class="cr-warn">${esc(v.note)}</div>` : ""}
    ${(v.warn || []).map(w => `<div class="cr-warn">${esc(w)}</div>`).join("")}
    ${mine.map(crPost).join("")}
    <button class="primary" onclick="crShowPost(${c.n})">${mine.some(x => ["posted", "planned"].includes(x.status)) ? "Post on another account" : "Choose account and post"}</button>
    ${c.make === "dub" ? "" : `<div class="cr-own"><input id="crch${c.n}" placeholder="Change something: “cut the first 3 seconds”" ${busy ? "disabled" : ""} onkeydown="if(event.key==='Enter')crChange(${c.n})"><button onclick="crChange(${c.n})" ${busy ? "disabled" : ""}>Change</button></div>
    <div class="cr-chips">${quick.map((q, k) => `<button class="rpchip" ${busy ? "disabled" : ""} onclick="crChange(${c.n},'${q}')">${q}</button>`).join("")}</div>`}
    ${crSubs(c, v, busy)}<details class="cr-more"><summary class="small">Title and post text</summary><label class="cr-lab">Title<input value="${esc(t.title ?? c.title)}" oninput="(CR.texts[${c.n}]||={}).title=this.value"></label>
      <label class="cr-lab">Text under the post<textarea rows="4" oninput="(CR.texts[${c.n}]||={}).caption=this.value">${esc(t.caption ?? c.caption)}</textarea></label><div class="muted small">${esc(c.tags || "")}</div>
      <a class="btnlink small" href="${esc(v.url)}" target="_blank" rel="noopener">⬇ Open the video file</a></details></div></article>`;
}
function crLines(c, v) {                       // the subtitle words of this version in short lines
  const out = []; let cur = null;
  (c.words || []).forEach((w, i) => { if (!v.spec || w[0] < v.spec.in - 0.05 || w[0] >= v.spec.out) return;
    const prev = cur && c.words[cur.b]; if (!cur || cur.b !== i - 1 || i - cur.a >= 7 || w[0] - prev[1] > 0.7 || /[.?!]$/.test(prev[2].trim())) out.push(cur = { a: i, b: i, t: w[0] - v.spec.in, text: w[2].trim() }); else { cur.b = i; cur.text += " " + w[2].trim(); } });
  return out;
}
function crSubs(c, v, busy) {
  if (c.path !== "footage" || v.spec?.settings?.captions === "off") return "";
  const L = crLines(c, v), ed = (CR.subs ||= {})[c.n] || {}; if (!L.length) return "";
  return `<details class="cr-more" ${CR.subsOpen === c.n ? "open" : ""} ontoggle="if(this.open)CR.subsOpen=${c.n};else if(CR.subsOpen===${c.n})CR.subsOpen=0"><summary class="small">Correct the subtitles</summary><p class="muted small" style="margin:8px 0">Fix a misheard word. Empty a line to remove it.</p>
    <div class="cr-lines">${L.map(l => `<label><span class="muted small">${Math.floor(l.t / 60)}:${String(Math.floor(Math.max(0, l.t) % 60)).padStart(2, "0")}</span><input value="${esc(ed[l.a]?.text ?? l.text)}" oninput="((CR.subs||={})[${c.n}]||={})[${l.a}]={a:${l.a},b:${l.b},text:this.value}"></label>`).join("")}</div>
    <button class="small primary" ${busy ? "disabled" : ""} onclick="crFixSubs(${c.n})">Save and make a new version</button></details>`;
}
window.crFixSubs = n => { const lines = Object.values(CR.subs?.[n] || {}); if (!lines.length) return toast("Change a line first"); CR.subs[n] = {}; CR.subsOpen = 0; crRun("change", { clip: n, v: crVer(crClip(n)).v, set: { lines } }); };
window.crChange = (n, text) => {
  const t = text || $("#crch" + n).value.trim(); if (!t) return toast("Write what should change");
  crRun("change", { clip: n, v: crVer(crClip(n)).v, text: t });
};
const crName = id => (CR.p.clips || []).flatMap(c => c.accounts || []).find(a => a.id === id)?.name || id;
function crPost(x) {
  const w = localParts(x.at), when = `${w.dm} ${w.hm}`;
  if (x.status === "posted") return `<div class="cr-post ok">✓ Posted on ${esc(crName(x.target))}${x.link ? ` · <a href="${esc(x.link)}" target="_blank" rel="noopener">open ↗</a>` : ""}${crViews(x)}</div>`;
  if (x.status === "failed") return `<div class="cr-post bad"><b>${esc(crName(x.target))} didn't take it.</b> ${esc(x.error || "")}</div>`;
  if (x.status === "posting" || x.at <= now() + 60) return `<div class="cr-post run">Posting on ${esc(crName(x.target))}…</div>`;
  return `<div class="cr-post"><span>🗓 ${esc(crName(x.target))}, ${when}</span><button class="small ghost" onclick="crUnpost('${esc(x.key)}')">Cancel</button></div>`;
}
function crViews(x) {
  const c = crClip(x.clip), v = c?.versions.find(q => q.v === x.v), p = v && S.data.posts.find(q => q.name === v.file && (q.platforms || []).includes(x.target.split("/")[1]));
  const n = p && Object.values(p.per_platform || {}).reduce((a, q) => a + (q.views || 0), 0); return n ? ` · <b>${fmt(n)} views</b>` : "";
}
window.crUnpost = async key => { try { const d = crD(); CR.p = await crApi(`/p/${CR.p.id}/posts/${encodeURIComponent(key)}`, "DELETE"); CR.p.draft = d; toast("Cancelled ✓"); render(); } catch (e) { crFail(e); } };

/* account + time (bottom sheet) */
function crTimes(a) {                         // next good hours of this account, 30 minutes away from its own slots
  const best = Object.entries(a.hours || {}).sort((x, y) => y[1] - x[1]).map(x => +x[0].slice(0, 2)), slots = (a.times || []).map(t => +t.slice(0, 2)), hrs = [...new Set([...best, ...slots, 18, 21])].slice(0, 4), out = [];
  const t0 = Math.ceil(now() / 60) * 60;
  for (let m = 20; m < 48 * 60 && out.length < 3; m++) { const ts = t0 + m * 60, l = localParts(ts); if (l.hm.slice(3) === "37" && hrs.includes(+l.hm.slice(0, 2)) && !(CR.p.posts || []).some(x => x.target === a.id && x.status === "planned" && Math.abs(x.at - ts) < 3000)) out.push(ts); }
  return out;
}
window.crShowPost = n => { const c = crClip(n), a = c.accounts || [], v = crVer(c); const first = a.find(x => x.pick && !crTaken(c, x.id)) || ["good", "ok", "risky"].map(l => a.find(x => x.level === l && !x.paused && !crTaken(c, x.id))).find(Boolean) || a.find(x => x.level !== "blocked"); CR.sheet = { n, to: first?.id || "", at: 0, all: false }; render(); };
const crTaken = (c, id) => (CR.p.posts || []).some(x => x.clip === c.n && x.target === id && ["planned", "posting", "posted"].includes(x.status));
const crDay = ts => { const d = localParts(ts).day; return d === localParts(now()).day ? "today" : d === localParts(now() + 86400).day ? "tomorrow" : localParts(ts).dm; };
function crFit(c, a, v) {                      // the check for the version he is looking at (commentator on/off can differ)
  if (c.path !== "footage" || c.own || a.level === "blocked" || crVoiceOn(c, v) === !!c.voice) return a;
  const rest = a.reasons.filter(r => r.fix !== "voice" && !/our own commentary is on it/i.test(r.text) && !/AI label/.test(r.text)), on = crVoiceOn(c, v), pl = a.platform;
  const r = on ? { level: "good", text: "Our own commentary is on it, which counts as adding something new" } : pl === "tiktok" ? { level: "ok", text: "A fresh cut with subtitles is fine, but our own commentary makes it safer", fix: "voice" } : { level: "risky", text: "This version has no commentary. Instagram and YouTube may show it to fewer people", fix: "voice" };
  const all = [r, ...rest], ord = ["good", "ok", "risky", "blocked"]; return Object.assign({}, a, { reasons: all, level: all.map(x => x.level).sort((x, y) => ord.indexOf(y) - ord.indexOf(x))[0] });
}
function crSheet() {
  const s = CR.sheet, c = crClip(s.n), v = crVer(c), ord = { good: 0, ok: 1, risky: 2, blocked: 3 };
  const A = (c.accounts || []).map(a => crFit(c, a, v)).sort((x, y) => !!y.pick - !!x.pick || (x.level === "blocked") - (y.level === "blocked") || x.paused - y.paused || ord[x.level] - ord[y.level]);
  const shown = s.all ? A : A.filter((a, i) => a.pick || a.id === s.to || (i < 4 && a.level !== "blocked")), sel = A.find(a => a.id === s.to), T = sel ? crTimes(sel) : [];
  return `<div class="cr-back" onclick="if(event.target===this){CR.sheet=null;render()}"><div class="cr-sheet" role="dialog" aria-modal="true" aria-label="Where does it go?"><div class="spread"><h2>Where does it go?</h2><button class="small ghost" onclick="CR.sheet=null;render()" aria-label="Close">✕</button></div>
    <div class="cr-accs">${shown.map(a => { const taken = crTaken(c, a.id), no = a.level === "blocked" || taken, [w, k] = CR_LEVEL[a.level]; return `<button class="cr-acc${a.id === s.to ? " on" : ""}" ${no ? "disabled" : ""} onclick="CR.sheet.to='${esc(a.id)}';CR.sheet.at=0;render()"><span class="cr-ot">${platPill(a.platform)} <b>${esc(a.name)}</b><span class="cr-lv ${taken ? "ok" : k}">${taken ? "already there" : w}</span></span>
      ${a.pick ? `<span class="small">★ ${esc(a.pick)}</span>` : ""}${a.id === s.to || a.level === "blocked" ? a.reasons.map(r => `<span class="muted small">${r.level === "good" ? "✓" : r.level === "blocked" ? "✕" : r.level === "risky" ? "⚠" : "•"} ${esc(r.text)}</span>`).join("") : ""}</button>`; }).join("")}
      ${s.all ? "" : `<button class="ghost small" onclick="CR.sheet.all=true;render()">Show all ${A.length} accounts</button>`}</div>
    ${sel && sel.level === "risky" && sel.reasons.some(r => r.fix === "voice") && c.path === "footage" ? `<button onclick="CR.sheet=null;crChange(${c.n},'Add the commentator')">🎙 Fix it: add our commentator first</button>` : ""}
    ${sel ? `<div class="cr-chips"><button class="rpchip${!s.at ? " on" : ""}" onclick="CR.sheet.at=0;render()">Now</button>${T.map(ts => `<button class="rpchip${s.at === ts ? " on" : ""}" onclick="CR.sheet.at=${ts};render()">${crDay(ts)} ${localParts(ts).hm}</button>`).join("")}
      <label class="rpchip cr-when${s.at && !T.includes(s.at) ? " on" : ""}">${s.at && !T.includes(s.at) ? `${crDay(s.at)} ${localParts(s.at).hm}` : "Other time"}<input type="datetime-local" onchange="const t=Date.parse(this.value)/1000;if(t>now()){CR.sheet.at=t;render()}else toast('Pick a time in the future')"></label></div>
    <p class="muted small">Nobody can promise that a platform won't limit a video. This check follows their published rules.</p>
    <button class="primary cr-big" onclick="crPostGo()">${s.at ? `Plan for ${crDay(s.at)} at ${localParts(s.at).hm}` : `Post now on ${esc(sel.name)}`}</button>` : ""}</div></div>`;
}
window.crPostGo = async () => {
  if (CR.sending) return; CR.sending = true;
  const s = CR.sheet, c = crClip(s.n), v = crVer(c), t = CR.texts[c.n] || {}, d = crD();
  try {
    CR.p = await crApi(`/p/${CR.p.id}/posts`, "POST", { items: [{ clip: c.n, v: v.v, target: s.to, at: s.at || 0, title: (t.title ?? c.title) || "", caption: (t.caption ?? c.caption) || "" }] });
    CR.p.draft = d; CR.sheet = null; toast(s.at ? "Planned ✓" : CR.p.warning || "Posting. It takes about 2 minutes", 4000); render(); crPoll();
  } catch (e) { crFail(e); } finally { CR.sending = false; }
};

/* ---------- saved styles ---------- */
window.crSaveStyle = async () => {
  const p = CR.p, x = p.settings || crPayload(), name = prompt("Name for this style:", x.idea?.title || p.name); if (!name) return;
  const a = Object.assign({}, x.answers); delete a.hook; delete a.wish; a.notes = [];
  const st = { id: crNew(), name: name.slice(0, 50), at: now() | 0, make: x.make || x.idea.make, path: x.path || x.idea.path, recipe: p.brief?.recipe || {}, idea: x.idea, answers: a, category: p.brief?.category || "other" };
  try { CR.styles = (await crApi("/styles", "PUT", { styles: [...CR.styles.filter(q => q.name !== st.name), st] })).styles; toast("Style saved ✓ You find it on the Create page"); } catch (e) { crFail(e); }
};
window.crDropStyle = async i => { if (!confirm(`Delete the style “${CR.styles[i].name}”?`)) return; try { CR.styles = (await crApi("/styles", "PUT", { styles: CR.styles.filter((_, k) => k !== i) })).styles; render(); } catch (e) { crFail(e); } };
window.crUseStyle = async i => {
  const s = CR.styles[i], id = crNew(), idea = Object.assign({}, s.idea, { id: "s0", hook: "" }), a = Object.assign({}, s.answers, { own: {}, edit: crEditOf(s.answers.extras) });
  try {
    await crApi("/p/" + id, "PUT", { name: s.name, start: { style: s.name }, brief: { from_style: s.name, recipe: s.recipe, ideas: [idea], favourite: "s0", questions: [], category: s.category, source: {}, looked_at: [] }, draft: { screen: "wizard", step: 0, path: s.path, idea: "s0", answers: a } });
    CR.list = null; location.hash = "#create&" + id;
  } catch (e) { crFail(e); }
};

/* ---------- waiting, errors, routing ---------- */
const CR_WHILE = { start: "Usually 1 to 3 minutes. You can leave this page and come back.", script: "Usually 1 to 2 minutes.", make: "Clips appear here one by one. You can close the page; your phone gets a message when they are ready.", render: "You can close the page; your phone gets a message when it is ready.", change: "The old version stays, so you can compare." };
const crBusy = p => `<div class="card cr-busy" id="crbusy" role="status"><div class="spread"><b>${esc(p.busy.text)}</b><span class="muted small">${crWait(now() - p.busy.since)}</span></div><div class="cr-bar"><i style="width:${Math.max(3, p.busy.pct || 0)}%"></i></div><div class="muted small">${CR_WHILE[p.busy.step] || ""}</div></div>`;
function crErr() {
  const e = CR.p.error; if (!e || CR.p.busy) return "";
  const s = CR.p.job?.step;
  return `<div class="banner bad cr-err"><div>${esc(e.text)}</div><div class="row">${s ? `<button class="small" onclick="crRetry()">Try again</button>` : ""}${s === "start" ? `<button class="small" onclick="location.hash='#create'">Start differently</button>` : ""}${s === "make" ? `<button class="small" onclick="crJump(${Math.max(0, CR.p.brief ? crSteps().findIndex(x => x[0] === "footage") : 0)})">Change the footage</button>` : ""}</div></div>`;
}
window.crRetry = () => crRun(CR.p.job.step, CR.p.job.data);
views.create = () => {
  if (!S.apiUrl || !S.session) return `<h1>Create</h1><div class="banner">Sign in to make videos.</div>`;
  if (!sw("create")) return `<h1>Create</h1><div class="banner">The Create page is switched off in <a href="#settings">Control</a>.</div>`;
  const id = crHashId();
  if (!id) { clearTimeout(CR.timer); if (CR.id || CR.list === null) { CR.id = ""; CR.p = null; setTimeout(crLoadList); } return crStart(); }
  if (CR.id !== id) { setTimeout(() => crOpen(id)); CR.id = id; CR.p = null; return `<p class="muted">Loading…</p>`; }
  const p = CR.p; if (!p) return `<p class="muted">Loading…</p>`;
  const d = crD(); d.answers ||= {};
  if (p.brief && d.more) { const have = new Set(p.brief.ideas.map(i => i.id)); p.brief.ideas = [...d.more.filter(i => !have.has(i.id)), ...p.brief.ideas]; }
  const clips = (p.clips || []).length;
  if (clips && (d.screen === "clips" || (p.busy && ["make", "render", "change"].includes(p.busy.step)))) return crClips();
  if (p.busy || !p.brief) return `<div class="cr-wiz"><div class="cr-top"><button class="small ghost" onclick="location.hash='#create'">← All videos</button><span></span><button class="small ghost" onclick="crDelete('${p.id}')">🗑 Delete</button></div>
    <h2 class="cr-q">${esc(p.name)}</h2>${p.busy ? crBusy(p) : crErr() || '<div class="banner">This one never started. <button class="small" onclick="crRun(\'start\',{})">Start it now</button></div>'}</div>`;
  if (d.screen === "script" && p.script) return crScript();
  const s = crSteps(); d.step = Math.min(d.step || 0, s.length - 1);
  if (d.step > 0 && !d.path) d.step = Math.min(d.step, s.findIndex(x => x[0] === "footage"));
  const [k, arg] = s[d.step];
  return (clips ? `<button class="small" onclick="crDraft({screen:'clips'});render()">← Back to my ${clips} clip${clips > 1 ? "s" : ""}</button>` : "") + crStep[k](arg);
};
document.addEventListener("visibilitychange", () => { if (!document.hidden && CR.p) crPoll(); });
