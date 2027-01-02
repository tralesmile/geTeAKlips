# geTeAKlips + Clip Studio: complete system documentation

> Written 14 Dec 2026 for any person or AI assistant who picks up this project.
> Read this file first, then `CLAUDE.md` (rules), then `config.yaml` (its comments explain each setting).
> When you change how something works, update this file in the same commit.

---

## 1. What this is

A fully automatic short-form video and content business run by one owner (GitHub user
`tralesmile`, based in North Macedonia, Skopje time zone). Everything runs for free or nearly free:

| Piece | Where it runs | Cost |
|---|---|---|
| The bot (clipping, memes, tips, posting, stats, AI reports) | GitHub Actions, public repo `tralesmile/geTeAKlips` | free (public repo = unlimited minutes) |
| Clip Studio website (dashboard + control panel) | GitHub Pages: `https://tralesmile.github.io/geTeAKlips/app.html` | free |
| Trend radar website | `https://tralesmile.github.io/geTeAKlips/radar.html` | free |
| Clip Studio API (sign-in, account tokens, AI proxy) | Cloudflare Worker `https://clipstudio-api.clipstudio-07bfc9.workers.dev` | free plan |
| AI | Google Gemini free tier (several keys, rotated); Claude API only as backup | free / backup paid |
| Posting | Instagram: own Meta app (direct) or Upload-Post. TikTok + YouTube: Upload-Post (paid) | Upload-Post is the only paid service |

What it produces every day:

- **Streamer clips** (vertical 1080×1920, captions, hook, credit) from Kick / Twitch / YouTube streams,
  posted to TikTok, Instagram Reels and YouTube Shorts.
- **Balkan streamer clips in Serbian** (Ljatif, Zile, Delić, Mire, Genije, Lux27): the best performers.
- **A daily YouTube "Top 3 of the day"** compilation (Kai Cenat on MaloGaze).
- **Original Serbian memes** for the Instagram page *yugoslovenko*, including Reels, Stories and a daily joke carousel.
- **Pinkove Zvezde clips** (reality-TV show) for yugoslovenko, from episodes the owner uploads.
- **Football betting tips** in Serbian for the Instagram page *@tipsterko* (3 a day, with yesterday's record).
- **Stats, twice-weekly AI reports, a trend radar, health reports** to the owner's phone (ntfy).

---

## 2. The accounts ("posting slots")

A **slot** (also called *profile* in code) is one posting account/role. Defined in
`config.yaml → posting.profiles`, can be overridden from the website (`studio.json`).
`upload_user` = the Upload-Post profile that holds the connected social accounts.

| Slot | Shown as | What it posts | Platforms | Upload-Post user | Times (Skopje) |
|---|---|---|---|---|---|
| `default` | carczarr IG + YouTube | best Balkan clips. **Paused 20 Dec** (reposts hurt Instagram reach; YouTube got 0–6 views) | Instagram; 17:07 also YouTube | `default` | – |
| `balkan2` | carczarr TikTok | Balkan clips | TikTok | `default` | 15:07 17:07 21:07 |
| `carczarr_baka` | carczarr TikTok | Baka Prase clips, test of 14 posts from 20 Dec; casino content allowed (owner, 21 Dec) | TikTok | `default` | 19:07 23:07 |
| `yugomemi_baka` | yugomemi Instagram | Baka Prase Kick clips (added 23 Dec) | Instagram | `kai` | 14:07 17:07 20:07 22:07 |
| `kai` | MaloGaze YouTube | Kai Cenat clips (TikTok stopped 20 Dec) + the daily Top 3 | YouTube | `kai` | 12:07 15:07 |
| `gta` | @marlog2 | Balkan clips (main Balkan account) | TikTok | `gta` | 13:07 16:07 19:07 22:07 |
| `dom` | Biciklom | Dom clips (83 % US audience) | TikTok | `dom` | 21:07 01:07 |
| `biciklom_crtaci` | Biciklom (+ yugoslovenko IG copy) | Serbian cartoon dubs (`crtaci`, `dub.py`) | YouTube (+ Instagram) | `dom` | 17:07 |
| `tips` | yugoslovenko memes | original memes (`kind: memes`) | Instagram | `tips` | 13:07 16:07 18:07 22:07 |
| `pink` | yugoslovenko Reels | Pinkove Zvezde / Balkan clips. **Paused 20 Dec**: yugoslovenko only posts original memes and toons | Instagram | `tips` | – |
| `maligangster` | MaliGangster TikTok | Pinkove Zvezde only, cut from `pink-inbox` episodes (shares them with `pink`); fully automatic; own `hashtags` | TikTok | `tips` | 15:07 18:07 21:07 (+ the same clip to plavimikimaus Instagram, `mirror`) |
| `gtatips` | @tipsterko | football tips (`kind: betting`) | Instagram | `gta` | 13:07 16:07 19:07 (**paused 25 Dec**: reach dead) |
| `carczarr_quiz` | carczarr YouTube | football quiz "Pogodi igrača" (`kind: quiz`, sr) | YouTube | `default` | – (**paused 20 Dec**) |
| `carczarr_story` | carczarr IG | animated Balkan story (`kind: toon`, series `prica`) | Instagram | `default` | 13:07 18:07 |
| `carczarr_auto` | carczarr IG | animated car videos in Serbian (`toon`/`auto`) | Instagram | `default` | 23:07 |
| `carczarr_stabi` | carczarr YouTube | "Šta bi bilo kad bi…" (`toon`/`stabi`) | YouTube | `default` | – (**paused 20 Dec**) |
| `yugo_toons` | yugoslovenko | animated vicevi + priče, recurring characters (`toon`/`vic`,`prica`) | Instagram | `tips` | 14:07 19:07 23:07 |
| `malogaze_whatif` | MaloGaze | "What if…?" (`toon`/`whatif`, en), main genre there | TikTok | `kai` | 18:07 01:07 |
| `malogaze_aita` | MaloGaze | animated "Am I wrong?" stories (`toon`/`aita`, en) | TikTok | `kai` | 20:07 (**paused 25 Dec**: weakest format) |
| `malogaze_wyr` | MaloGaze | "Would you rather" (`kind: wyr`, en) | TikTok | `kai` | 23:07 |

Posting runs only happen 13:07–03:07 Skopje (post.yml cron), so slot times must be in that range.
These test slots (18–19 Dec) run **next to** the existing content of those accounts (owner's choice) so both can be
compared in the dashboard after about a week (posts.json `streamer` = `quiz` / `story` / `wyr`).

Plus the **YouTube Top 3** (`config.yaml → youtube_compilations`): Kai Cenat Top 3 on MaloGaze YouTube
(upload_user `kai`), once a day 21:00–23:59. Balkan Top 3 and Dom/Clix Top 3 were stopped (≈0 views).

Audience facts that drove decisions: carczarr's audience is ~94 % North Macedonia (so it gets Balkan
content), Biciklom's is ~83 % US. TikTok restricted @marlog2 once for posting too much (until 30 Nov):
don't raise its posts per day carelessly. TikTok allows max 15 API posts per account per day.

### Streamers (`config.yaml → streamers`)

| Name | Source | Slot (`profile`) | Notes |
|---|---|---|---|
| lacy | Twitch | default | **paused** 14 Dec (118 avg views on IG); has a Whop campaign link |
| clix | Twitch | dom | **paused** |
| kaicenat | YouTube @KaiCenatLive | kai | YouTube downloads need cookies and often fail |
| dom | Kick (dasgasd3m) | dom | |
| delic, mireoriginal, ljatif, zile, lux27, genije | Kick | gta (+ balkan2, default, pink via their `streamers:` lists) | `language: sr` → Serbian captions/hooks; zile `queue_target: 5` |
| tutz (kick.com/tutz_live), stale (kick.com/straletkd) | Kick | gta only (@marlog2) | added 21 Dec by the owner; Tutz = GTA VI/Roblox (3–5 h recordings), Stale = IRL/just chatting (short recordings) |
| pink | uploaded episodes (pink-inbox release) | pink | special source, see §5.5 |

A clip is posted **once**: whichever slot posts it first takes it out of the queue.
Several slots share the Balkan streamers, so their supply matters (see `queue_target`).

---

## 3. Repository map

```
config.yaml            Base settings (heavily commented). Website overrides live in studio.json.
studio.json            Settings changed from Clip Studio. WINS over config.yaml (see §6).
requirements.txt       Python deps for the workflows.
fonts/, models/        Caption fonts (Archivo Black...), face-detection model files.
clipper/               The bot (Python package, run as `python -m clipper.<module>`).
docs/                  Clip Studio website (GitHub Pages serves this folder) + privacy/terms pages.
worker/                Clip Studio API (Cloudflare Worker).
state/                 The bot's memory, committed by workflows (JSON). See §7.
.github/workflows/     Every scheduled and manual job. See §4.
ARCHITECTURE.md        This file.   CLAUDE.md / AGENTS.md: rules for assistants.
```

### `clipper/` modules

| Module | What it does |
|---|---|
| `__init__.py` | Runs before every module: hides email addresses in everything the bot prints (`hide_emails`), because job logs of a public repo are public. `log_error` uses it too. |
| `common.py` | Config loading (`load_config` = config.yaml + `apply_studio` overrides), switches (`switch(name)`), `run()` with timeouts, yt-dlp base args, release-queue helpers, `log_error()` → state/errors.json, `make_thumb()`, `deep_merge()`. |
| `llm.py` | **Every AI call goes through `complete(cfg, prompt, max_tokens, search=0)`**. Order from `llm.order` (default gemini → groq → claude). **Groq** (`_groq`, free, secret `GROQ_API_KEY`, model `llm.groq_model` default openai/gpt-oss-120b) is text only: calls with pictures or web search skip it; no key = skipped. Claude/Groq API errors are cut down to the API's own short `error.message` (`_api_error`, max 200 characters), so the real reason (e.g. no credit) fits in Problems. Posting (`post.py`) never calls AI, so a spent AI quota cannot stop clips posting. Still to build: Cloudflare Workers AI backup (FUTURE_PLAN 0.5). Gemini keys from `GEMINI_API_KEYS` (comma/space list) + `GEMINI_API_KEY` + `GEMINI_API_KEY_2..9`; rotates on 429, waits 35 s once for per-minute limits; a key out of daily quota is skipped only for that model (free quotas are per model), so the next model is still tried; a model that doesn't answer (5 min timeout, connection error) also moves on to the next model, with a 2 min limit; `search>0` adds Google Search grounding. Models from `llm.gemini_models` (default gemini-3.8-flash, 3.6-flash, 3.5-flash-lite). Raises `LLMError` when all fail. |
| `make.py` | Clip run: list new VODs per streamer (yt-dlp), skip paused streamers, transcribe (faster-whisper), ask AI for moments (`analyze.py`), cut with `edit.py`, upload mp4 + json + jpg thumbnail to the `queue` release. Starts with a quick AI check (aborts if AI is down), 100-minute budget, backfills older stream parts. Hook A/B test: with probability `hook_ab_share` uses the AI's second hook (`hook_b`). |
| `analyze.py` | Transcript + loud-moment markers → AI prompt → list of clips with start/end, hook, hook_b, title, caption. Serbian prompt variant for `language: sr` streamers (money, robbery, fights, drama do best). |
| `edit.py` | The video editor: layouts `split` (facecam top, gameplay bottom), `irl` (9:16 crop following people), `gameplay` (square on blurred background; its hook box sits at y=175, above the game picture, so it never covers the game HUD); cold-open teaser, dead-air cuts, punch-in zooms, word-highlight captions (ASS subtitles via ffmpeg). |
| `popular.py` | Finds moments viewers liked (chat/replay heat) to guide the AI. |
| `post.py` | Posting run: for each slot whose time is now (`in_window`, `posting.window_minutes`), pick a clip (`pick_clip`: take turns between the slot's streamers, newest first, `irl` layout last, `priority` streamers first), post it: **direct Instagram/YouTube first if the slot is connected in Clip Studio** (`post_direct`), the rest through Upload-Post. Handles approval mode, `time_platforms`, `extra_times`, dry runs (`DRY_RUN=1` → state/test.json), logs to state/posts.json, keeps posted copies in the `posted` release (for Top 3 + recycling), writes state/queue.json for the website. No clip for a slot → `throwback` (backup step 3: best own clip from 21+ days ago, new title). |
| `direct.py` | Posting without Upload-Post through the Clip Studio API's connected accounts: Instagram Reels (resumable upload), photos, carousels, Stories (images are put on the public `media` release so Instagram can fetch them), YouTube uploads; `insights()` reads views/likes for direct posts; `try_instagram()` = try direct, fall back to Upload-Post and log `direct/<slot>` errors. |
| `memes.py` | yugoslovenko memes: picks the slot's mode (`memes.slots`: relatable / breaking / vicevi / reality / bonus), AI writes the meme (Serbian latinica), renders images (PIL), turns most into Reels (`reels: true`); the 16:07 `vicevi` stays a swipeable carousel; also posts a Story. |
| `betting.py` | @tipsterko: AI with Google Search finds today's real fixtures, writes 3 safe tips + short analysis, renders a card, posts photo + Story; tracks results (state/betting.json). |
| `pink.py` | Pinkove Zvezde: clips from episodes uploaded to the `pink-inbox` release (and links in `pink.videos`, which YouTube usually blocks from GitHub; stops retrying a link after 3 failures). |
| `formats.py` | Original videos made from scratch: `quiz` (3 clues → countdown → reveal, AI fact-check pass), `wyr` (3 rounds, comment your picks), `story` (AI-written original story, free neural voice, word captions over gameplay; caption says it's fiction). Posts via Upload-Post (or direct Instagram), logs to posts.json. Test: `python -m clipper.formats <slot> --render-only`. Switch `formats`. |
| `gambling.py` | For streamers with `skip_gambling: true`: drops a clip when gambling words are said/written or Gemini sees a casino in its frames. If the check can't run, the clip is not made. Before that, `clean_parts` checks one frame every 5 minutes of the stream and only the stretches without gambling are transcribed (kept in `processed.json` → `clean_parts`). |
| `chats.py` | Chat stories (`kind: chat`, sr/en): AI writes an invented group chat and a second AI pass scores and corrects it (under 6/10 is not used), every person gets an own free edge-tts voice, our own phone design, pop sounds. No pictures. Samples: `formats-test.yml` with `chat_sr` / `chat_en`. The owner didn't like them (20 Dec): not used anywhere. |
| `commentary.py` | Instagram "commentator" version of a clip (owner, 27 Dec; Instagram flagged plavimikimaus and carczarr as "not original"): Gemini watches and hears the clip (story, funniest second); "pause and comment": the first frame is held for the voice hook, at 1–2 sentence ends (Whisper word timings, never near the punchline) the picture freezes ~2 s for a jab, the last frame holds 2.8 s for verdict + question; top meme text all clip (judge: funny 7+, Serbian 8+); one commentator voice (Gemini, Edge backup). Nothing of the original is cut or talked over. One pause in the middle (owner, 27 Dec). `komentar.yml` (Cloudflare timer 11:08, 14:08, 17:08, 20:08; `python -m clipper.commentary queue`) makes a `<clip>.ig` file in the queue for clips of streamers that go to Instagram with commentary (funny 6+ only; log `state/komentar.json`). Slots with `commentary: true` (yugomemi) only pick clips that have a `.ig` and post it; mirrors with `commentary: true` (plavimikimaus) post the `.ig` or skip. `.ig` files are deleted with their clip. Samples via `komentar-samples.yml`. |
| `depth.py` | Free "3D depth" motion for AI pictures (owner, 27 Dec): Depth Anything V2 Small (ONNX on CPU, from Hugging Face) estimates nearness, OpenCV moves near pixels more than far ones while the camera pushes in, pulls back or slides (`toons.py` scenes cycle in/right/out/left). Switch `depth_motion`; any failure falls back to the old zoom. Sample: `depth-sample.yml`. |
| `kaggle_video.py` | Free AI video on Kaggle's free GPU (owner, 27 Dec): pushes a private Kaggle script (Wan 2.2 TI2V-5B, diffusers, T4, CPU offload) that turns AI pictures (downloaded from a public release URL) into ~5 s vertical 480p moving shots, waits, downloads them to the release `kaggle-video`. Secrets `KAGGLE_API_TOKEN` (or `KAGGLE_USERNAME` + `KAGGLE_KEY`). Test: `kaggle-video.yml` mode `test`. Not yet used inside toons/Create. |
| `stories.py` | Overnight AI stories with Kaggle moving shots (owner, 28 Dec): `stories.yml` (Cloudflare timer 00:08) writes one day of scripts per `toon` slot (same series turn / used list as `toons.make`), makes the pictures, turns each story's first picture into a ~5 s moving shot in one Kaggle run (`kaggle_video.run_jobs`, square 624 px), and stores `st_<slot>_<stamp>` packages (json + pictures + shot) on the release `stories`. `toons.make` takes the slot's oldest package (switch `kaggle_video`), puts the shot in the story card for scene 1 (`shot_clip`) and uses 3D motion for the rest; no package → made the old way. |
| `dub.py` | Funny Serbian dubs of old **public-domain** cartoons for Biciklom YouTube (config `cartoon_dubs`). `dubs.yml` (daily 04:23, or `promote` for owner-approved files) tops the clip queue up to `queue_target` as streamer `crtaci`; slot `biciklom_crtaci` posts 17:07 with the AI label (`meta.ai_generated`), same dub also to yugoslovenko Instagram (named mirror `yugoslovenko_crtani`); titles get "| Crtani #N"; Sunday 19:37 `dubs.yml weekly` posts the week's dubs as one longer Biciklom YouTube video. Known characters keep one voice (`cartoon_dubs.voices`); the idea prompt gets the season and our best/worst dub titles by views. No credit/AI text on the picture (it is in the description). Steps: Internet Archive download → Whisper word timings split speech into turns at 0.35 s pauses → Gemini watches **and hears** the 25–30 s scene (who speaks each turn, mouth on screen or narrator `N`, man/woman/child voice, visual gags) → 6 story ideas (bank `dub_premises.txt`) → judge picks 2 → script on the mouth timings → strict judge (funny 8+, Serbian 8+, crude words and too-long lines fail; rewrites) → proofread → one Gemini voice per character matching the heard voice, narrator fixed; a line longer than its mouth time is shortened by the AI and re-spoken, max 1.25× speed, cut 0.35 s after the mouth stops; no two voices overlap → Demucs removes old voices → 9:16 render → **final Gemini check of the finished dub** (sync 7+, voices 7+) or it is not used. Used scenes in `state/dubs.json`. |
| `toons.py` | Animated cartoon videos: AI script in 4–7 scenes (series `vic`, `prica`, `stabi`, `auto` in Serbian; `whatif`, `aita` in English; recurring characters Mujo, Haso, Perica, deda Mile, baba Stana), one AI picture per scene (Clip Studio API `/bot/image` = Cloudflare Workers AI FLUX, free daily allowance; Pollinations as backup), Orus voice, slow zooms, captions under the picture. Factual series get an AI fact-check pass (up to 4 tries; a failed check tells the next try what was wrong and asks for a safer topic; the error says why a script failed). Look per series: cartoon (`vic`, `prica`), realistic photo (`stabi`, `auto`, `aita`), epic CGI (`whatif`). `vic` tells real jokes from `data/vicevi.json`. Max `formats.pictures_per_video` (4) new pictures per video: Cloudflare's free allowance is 10,000 "neurons"/day ≈ 40–80 pictures, then Pollinations (≈1 picture/15 s), then the previous picture is reused. |
| `reality.py` | Reality-show & Balkan viral clips (owner's request 19 Dec): every clip run checks the TikTok pages in `reality.sources`, takes the fastest-rising fresh videos (views/hour, ≤72 h), cuts to ≤60 s, reframes with blur + slight zoom, adds an AI Serbian hook (no source text on the video, owner's choice), queues them as streamer `reality`. Slot `yugo_reality` posts each clip to the reality YouTube channel (Upload-Post profile `tips`; yugoslovenko IG stopped 20 Dec) at 15:07 17:07 21:07. TV footage: removals/strikes possible, kept off the other YouTube channels. Switch `reality`. Manual: `reality-now.yml`. |
| `jokes.py` | Weekly (in `analysis.yml`): reads joke-of-the-day pages, AI keeps clean jokes, retells them in Serbian with the same punchline, adds them to `data/vicevi.json`. |
| `voice.py` | Narration. Main: Gemini TTS voice **Orus** (owner's pick; free keys; told to speak like a relaxed Balkan storyteller), captions aligned with faster-whisper `small`: script words are matched to the heard words (exact times), the rest share the time between matches, so captions show the correct script text in sync. Fallback: `edge-tts` Microsoft voices (sound robotic in Serbian). |
| `bg.py` | Pool of ~14 muted 75 s vertical gameplay backgrounds on the `bg` release, cut from Twitch VODs in `formats.bg_sources`, **only from game chapters** (never Just Chatting/IRL). Refilled each clip run; `--reset` rebuilds it. |
| `fixtures.py` | Real football schedule, form, odds and final scores from ESPN's free scoreboard (no key). Tips use it because Gemini's free tier blocks web search (Dec 2026). |
| `compile.py` | Daily YouTube Top 3 per `youtube_compilations` group: the 3 most-viewed clips of the last ~30 h from the `posted` release (fills from the `queue` release if fewer than 3), title cards, posts to YouTube. Only 21:00–23:59 Skopje unless `FORCE=1`. Also cleans the `posted` release: 8 days, winners (`winner_names`) 120 days. |
| `recycle.py` | Re-posts winners (≥ `recycle.min_views` views, after `after_hours`, max `max_per_day`) to other slots that post the same streamer. Recycled names look like `<stamp>_r_<rest>`. |
| `stats.py` | Pulls views/likes/comments/shares per post (Upload-Post analytics by request_id, Instagram Graph insights for direct posts) → state/stats.json, phone report. |
| `analysis.py` | Twice-weekly AI report (state/reports/), best posting times per slot (`apply_auto_times` writes studio.json when a slot has auto times on), hook A/B results. |
| `radar.py` | Trend radar: recent activity of current + candidate streamers, our 7-day performance, suggestions (clip more / pause / add); with switch `radar_auto` it applies them to studio.json. Writes state/radar.json (shown on radar.html). |
| `analyze_video.py` | "Analyze a video" feature: Gemini watches a YouTube/TikTok/IG link and answers a question → state/analyses/. |
| `health.py` | Twice-daily health report to the phone (clips made, queue size, failures, downloader check). |
| `downloadcheck.py` | Downloader probe inside the health run: lists the newest video of one active streamer per site (Kick, Twitch, YouTube), no download. Failure → Clip Studio Problems (`downloader/<site>`) + phone report; result in `state/downloader_health.json` (committed by health-check.yml). |
| `create.py` | The engine of the Create page (§4e): one step of one video project per run (`start`, `script`, `make`, `render`, `change`, `post`). |
| `create_rules.py` | Create page: every connected account once (`targets`), the owner's rules for what may go where and the honest platform check (`check`). |
| `watch.py` | Gemini watches a video link or file and answers in JSON (small copy, Files API for big ones, key rotation); download errors in plain words (`CantOpen`). |
| `remake.py`, `preview.py` | Re-render queued clips with the current editor; render test clips to the `preview` release. |
| `digest.py` | Small exact summary of all numbers (accounts 7 d vs the 7 d before, hours, streamers, hook A/B, top posts, errors 24 h, queue per slot, tipsterko record, radar) → state/agents/digest.json, read by every agent. |
| `captions.py` | Subtitle and text check (owner's rule, 21 Dec): Serbian Cyrillic → latinica, Whisper's made-up lines ("Hvala na gledanju", "Thanks for watching") and stuck repeats removed, then AI proofreading of the subtitle words + hook/title/caption (switch `caption_check`; cheap model `captions.models`; timings never change; a reply that changes >35 % of words is ignored). `proofread_json` checks every text in an AI reply (used by `formats.ask` and memes). |
| `history.py` | Long-term history for the Reports tab (§4d): archives every post's numbers by month, one daily row (followers/views/reach per account from Upload-Post analytics, posts, queue, errors, job results, AI quota), TikTok/Instagram audience, and phone alerts. |
| `periodic.py` | Weekly (Mon) and monthly (1st) reports from the history, with a short AI comment, saved for Reports → Reports and pushed to the phone. |
| `learning.py` | What the team learns (§4c): results of approved changes after 7 days, and the shared memory every agent reads. |
| `agents.py` | The AI agent team (§4c): runs the due Gemini agents one after another, stores their work, proposals and the daily brief; CLI for the Claude agents (`report`, `propose`, `done`). |
| `mergeposts.py` | Merges state/posts.json (newest 400 posts) when two workflows push at once. Must exit 0 when there is nothing new, or the save step never pushes. |

---

## 4. Workflows (`.github/workflows/`)

Cron times are UTC (Skopje = UTC+1 in winter). GitHub often skips or delays its own schedules, so the Clip Studio
API (Cloudflare) has an hourly **posting timer** at :08, 12:00–01:59 Skopje. It starts `post.yml` every hour,
`make-clips.yml` in odd hours, `compile.yml` at 21, 22 and 23, and `agents.yml` at 09–12 (`jobsFor()` in `worker/src/index.js`). The scripts'
own time windows decide whether anything is actually due, so extra runs are harmless. The last start and its result
are in KV `cfg:timer`, shown as `timer` in the API's `/status`.

| Workflow | Schedule | Runs |
|---|---|---|
| `make-clips.yml` | every 2 h (`23 */2 * * *`) | `clipper.make` + Pink + re-post winners. Commits state. |
| `post.yml` | hourly at :07, 11–02 UTC | `clipper.post` (all slots: clips, memes, tips). Inputs: `force`, `profile`, `clip`, `dry_run`. Also writes state/integrations.json (which secrets exist, yes/no only). |
| `compile.yml` | 20:17 UTC (+ backup) | YouTube Top 3. |
| `stats.yml` | 20:41 UTC | `clipper.stats`, then `clipper.history` (Reports history, followers, audience, alerts). |
| `analysis.yml` | Mon + Thu 07:13 UTC | AI report + suggested times. |
| `radar.yml` | daily 09:41 UTC | Trend radar. |
| `health-check.yml` | 10:47 + 22:47 UTC | Health report to phone. |
| `meme-now.yml`, `tip-now.yml`, `pink-now.yml` | manual | Post a meme / tip / Pink clip right now. |
| `analyze-video.yml` | manual (url, question) | Video breakdown. |
| `ai-check.yml` | manual | Tests Gemini (input `keys: 1` = every key and model, with web search) and prints the ESPN football schedule. |
| `formats-test.yml` | manual (slot, post, reset_bg) | Renders a quiz/story/wyr video to the `preview` release (or posts it). |
| `agents.yml` | 4× an hour 09:05–12:50 Skopje + Cloudflare timer 09–12 + manual (`agent`, `job`) | The AI agent team (§4c): runs whatever agent job is due; "Run now" in Clip Studio. One run at a time. |
| `create.yml` | started by the Create page and the Cloudflare timer (project, step) | One step of a Create project (§4e). Own concurrency group per project, so it never delays posting. |
| `create-test.yml` | manual (calls) | Tests the Create page's API routes without the website. Dry run of posting: plan a post 20+ days ahead with it, run `create.yml` (`post`, `dry_run: 1`), take it back. |
| `worker.yml` | manual | Deploys the Clip Studio API (see §8.4). |
| `speech-test.yml` | manual (models, streamer, count) | Compares speech models on waiting clips (`clipper/speechtest.py`); prints only. |
| `key-check.yml` | manual | Tests every Gemini key (GitHub secret + keys saved in Clip Studio) once and the Claude backup (`clipper/keycheck.py`); prints key numbers only. |
| `remake.yml`, `preview.yml`, `probe.yml` | manual | Maintenance / tests. |

All state-committing steps use a retry loop (`git pull --rebase -X theirs && git push`, up to 4 tries)
because several workflows push to `main` at the same time.

### GitHub releases used as storage

| Tag | Contents |
|---|---|
| `queue` | Clips waiting to be posted: `<stamp>_<nn>_<streamer>_<id>_<sec>.mp4` + `.json` (hook, caption, layout, timings...) + `.jpg` thumbnail. |
| `posted` | Copies of posted clips, kept ~8 days (Top 3 + recycling). |
| `pink-inbox` | Owner uploads Pinkove Zvezde episodes here (phone or PC); processed then deleted. |
| `preview` | Test renders. |
| `bg` | Gameplay backgrounds for stories (gameplay chapters only). |
| `create` | Create page: uploads, kept raw pieces, previews and pictures (`cr_<project>_…`), deleted after `create.keep_days` (21). |
| `media` | Temporary public image links for direct Instagram photo/carousel/Story posts (auto-cleaned after 3 days). |

---

## 4b. Claude scheduled tasks ("agents")

Besides GitHub Actions, the owner's Claude account runs scheduled tasks: each run is a fresh Claude session
with tools (it attaches this repo with `add_repo`, uses `gh`, and can commit). They are managed in Claude's
scheduled tasks list (claude.ai / Claude app), not in this repo. Times are Skopje.

| Task (id) | Schedule | What it does | Status |
|---|---|---|---|
| Clipper: Claude Director (`trig_01RRkJHrZHuaDKwRWjRyKkDj`) | 11:41 daily | Follows `agents/CLAUDE_DIRECTOR.md`: health check, fixes clear bugs, builds one owner-approved proposal a day, reports into Clip Studio → AI team, phone summary. | active (was the daily health check until 20 Dec) |
| Clipper: Claude Strategist (`trig_01HWdJHkeJngt5mah5uNKsh9`) | Mondays 08:23 | Follows `agents/CLAUDE_STRATEGIST.md`: web research, account review, up to 5 proposals, weekly section in GROWTH_PLAN.md. | active (20 Dec) |
| Clipper: backup post timer (`trig_01FZy2m8toXxB9mmDRKzatUG`) | hourly at :09, 13–23 and 00–01 | Same job as the Cloudflare posting timer (§4); switch it on only if that one stops. | paused 20 Dec (Cloudflare timer took over at 14:08) |

The tasks from the owner's earlier Claude account (backup timer, two health checks, betting picks, Nightfield) ended
when that account expired (20 Dec 2026); the two tasks above replace the clipper ones.

Related, inside the repo (not Claude): `health-check.yml` sends the phone health report (10:47 and 22:47 UTC);
`clipper/analysis.py` writes the twice-weekly AI report.

**Rules for these tasks**
- A scheduled task's prompt must tell it to read `ARCHITECTURE.md` and `CLAUDE.md` first and follow `CLAUDE.md`'s
  "never do without asking" list. Prompts that describe the system themselves go stale when the system changes.
- Only one task should be allowed to push fixes to `main` at a time; two tasks at the same minute can clash.
- When you add, change or remove a scheduled task, update this table.

---

## 4c. The AI agent team (Clip Studio → AI team)

An orchestrator plus specialists, built 20 Dec 2026 at the owner's request, so that "AI workers" check, analyse,
research, create and report every day, visibly. Gemini agents run free in GitHub Actions; two Claude agents are
Claude scheduled tasks (§4b). Settings: `config.yaml → agents` (team, schedule, models). Switch: `agents`.

| Time (Skopje) | Agent | Job |
|---|---|---|
| 09:05 | 🧭 Orchestrator | plan: sets today's focus, gives every agent a task (state/agents/plan.json) |
| 09:20 | 🛠 Ops | failed jobs, errors, missed posts, empty queues; who fixes what (bot / Claude / owner) |
| 09:35 | 📊 Analyst | what works per account / hour / streamer / hook; audience profile per account |
| 09:00 | 📑 Reporter | (code) saves the day's numbers (history.py) and sends alerts; Mon 11:50 weekly report, 1st 11:55 monthly report |
| 09:50 | ✍️ Creator | Google Trends RS/MK/HR/US + 3 stronger hooks for clips that really exist in the queue + 3 format ideas (invented characters only). Took over the Researcher's job on 25 Dec |
| 10:05 | 🎨 Designer | looks at the next 4 queue thumbnails (Gemini vision) + hooks/captions |
| 10:20 | ✅ Checker | compares every new suggestion and idea with the facts; blocks invented, repeated or vague ones; marks evidence high/medium/low and what a suggestion would replace |
| 10:35 | ⚙️ Worker | (code, no AI) applies approved settings, cancels and takes back what the owner asks, hands approved builds to Claude |
| 09:42 | 🌱 Grower | this week's winners per account (3x its median, `clipper/growth.py` → `state/agents/growth.json`); suggests the bigger moves, see below |
| hourly | 🕵️ Investigator | (code, no AI) finds problems and fixes what it can before they reach the owner, see below |
| 11:41 | 🧠 Claude Director | Claude task: health check, fixes, builds one approved proposal |
| 12:05 | 🧭 Orchestrator | brief: daily brief (state/agents/brief.json) + phone push (ntfy) |
| Mon 08:23 | ♟️ Claude Strategist | Claude task: weekly web research + proposals |

- **🌱 Grower** (built 1 Jan 2027, owner: "do more of what is working"). Code (`growth.build`): per slot the
  14-day median views, its winners of the last 7 days (≥ `growth.ratio` 3× the median and ≥ `growth.min_views`
  800, older than 24 h) and which streamer / hour / hook style / layout beats or trails the median (groups of 3+,
  slots with median ≥ 20). Automatic (owner agreed, no settings change): `recycle.py` also re-posts these winners
  to sister accounts from `recycle.relative_min_views` (800) instead of only 5,000+ views; `analyze.winners_note`
  adds "what is working this week" to the clip picker. Gemini (`agents.grower`) turns it into findings and at most
  3 suggestions (queue_target, times, pauses), which the Checker checks before the owner sees them.
- **🕵️ Investigator** (`clipper/investigator.py`, `investigator.yml`, every hour from the Cloudflare timer; built
  1 Jan 2027 at the owner's request: "catch and fix problems before they reach me"). Each problem gets one outcome:
  *fixed* (re-runs a failed job once if it is in `RERUN`, i.e. never `post.yml`; starts the maker for an account
  with less than a day of clips: `dubs.yml` for crtaci (09-22 h), `pink-now.yml` when an episode waits,
  `make-clips.yml` otherwise, `komentar.yml` when under 4 Instagram versions are ready; each at most every 3 h),
  *watch* (timeouts, yt-dlp, Upload-Post daily limit, Gemini quota), *claude* (still failing after the re-run, the
  same error 3+ times in 24 h, an account at 0 clips after its maker ran: written to
  `state/agents/investigations.json`; the Claude Director fixes these first and closes them with
  `python -m clipper.investigator close <id> "note"`), or *owner* (phone alert once a day per problem: account
  blocked/flagged, key or login broken, payment, a job still failing 4+ times (post.yml 3+), no clips left that
  nothing can make, a Pink episode to upload). Saved in `state/agents/investigator.json` (7 days).
  Switch `investigator` (off = looks and reports, never starts or re-runs). Because of it, these no longer push to
  the phone: history alerts `empty/low/zero/job/drop/quota` (still saved), "Post failed", "AI team agent failed 3×";
  the health report lists what it fixed plus only the owner items, and is silent (priority 2) when all is well.
  Still pushed directly: "Missed post" (no clip for a slot), a platform blocking an account, suggestions waiting,
  a Create video that didn't post, follower drops.
- **No overlap:** all Gemini jobs run inside `agents.yml`, which allows one run at a time and does due jobs in
  order; they finish before posting starts (13:07). A late start still runs (up to `catch_up_hours`, 6). A job that fails (for example Gemini quota used up) is tried again by the next runs, up to 3 times a day.
  Started by GitHub's schedule and by the Cloudflare timer (`jobsFor()`, hours 9–12), because GitHub skips schedules.
- **Gemini keys:** the agents first use the keys saved in Clip Studio (API `/bot/keys`, header `X-Bot-Secret`;
  masked in logs), then the GitHub secrets, so they spare the bot's quota (`agents.prefer_studio_keys`).
- **Proposals:** agents suggest at most 3 each (`settings` = a safe studio.json patch: slot times/platforms/paused,
  streamer paused/queue_target, switches except `posting`; `build` = code work for Claude; `idea`). The owner taps
  Approve/Reject in Clip Studio (saved in `studio.json → agents.decisions`, then the Worker is started). Invalid
  settings patches are turned into ideas. Pending ones expire after 10 days; at most 20 wait.
- **Checker gate:** new suggestions are saved as `checking`; the Checker turns them into `pending` (owner sees them,
  phone alert) or `blocked` (with a reason). If the Checker could not run, the Worker shows them as "Not checked".
  Answers to the owner's own questions skip the gate. Ideas need a clear "ok" or they are removed.
- **Did it work?** (`learning.py`): when a change goes live it is measured after 7 days (+1 day so views settle)
  against the 7 days before, adjusted for how all other posts moved: `worked` ≥ +20 %, `hurt` ≤ -20 %, else
  `no_effect`; `unclear` under 5 posts on either side. Builds are measured only when the suggestion names a number
  (`measure`: median_views | views | errors). `hurt` creates an "Undo" suggestion. Result in `proposal.outcome`.
- **Memory** (`state/agents/memory.json`, rebuilt by code, in every agent's prompt): owner's rules (studio.json
  `agents.lessons`, never expire), measured results (60 days), rejections (45), Checker blocks (14). Never an AI's
  own opinion. The owner removes a lesson in Clip Studio (`agents.forget`).
- **Take back / cancel:** `agents.decisions[id]` = approved | rejected | undo. `undo` restores the values saved in
  `proposal.undo`, only while nobody changed those settings since; `rejected` on an approved build cancels it; `replaces` closes the older approved suggestion.
- **Files** (state/agents/): `status.json` (state/task/summary per agent, `current`, `done_today`), `log.json`
  (activity, last 300), `latest.json` (newest output per agent), `days/<date>.json` (kept 14 days), `plan.json`,
  `brief.json`, `proposals.json`, `ideas.json`, `digest.json` (also followers and a short audience summary per account from §4d, so the Analyst describes the real audience).
- **Website:** `docs/agents.js` (data, live board, building blocks) + `docs/office.js` (the page, since 25 Dec): one
  phone screen with the live office (own SVG, moves only when an agent really works), three numbers and one
  decision card (swipe right = approve, left = reject, 5 s to undo, then saved together). Everything else opens as
  a sheet: brief, results, follow a clip (journey from stream to views), memory, ask, live feed, more. Also the
  "last 7 days" story (`stOpen`) and TV mode (`#tv`). `weekTotals()` is the one place that counts views and posts.
- **Claude agents** report with `python -m clipper.agents report <id> --state working|done|failed --summary ..`,
  propose with `propose`, close builds with `done <proposal id>`. Their instructions live in `agents/*.md`, so the
  scheduled-task prompts stay short and never go stale.
- Every AI call goes through `llm.complete()` (now also takes `images=[(mime, bytes)]`).

---

## 4d. Reports tab (dashboards, reports, alerts, goals)

Built 21 Dec 2026. `stats.json` only keeps 7 days, so `clipper/history.py` keeps everything long-term in
`state/history/`. It runs after the evening stats (`stats.yml`) and as the Reporter's morning snapshot (`agents.yml`).

- **Account** = Upload-Post profile + platform (e.g. `gta/tiktok` = @marlog2 TikTok). Names come from the slot labels
  unless set in `config.yaml → reports.accounts`. List: `state/history/accounts.json`.
- **Files:** `posts-YYYY-MM.json` (every tracked post, newest numbers; views never go down), `daily.json` (one row per
  day: `accounts` {followers, views, reach, profile_views, likes, watch_min, avg_view_s}, `made`, `totals`, `errors`,
  `jobs`), `audience.json` (TikTok: countries/ages/genders/cities/online hours/followers gained-lost via Upload-Post
  `/uploadposts/audience`; Instagram: follower + engaged demographics, 100+ followers needed; from
  `/analytics/{profile}`), `alerts.json`, `reports/<week-…|month-…>.json` + `reports/index.json`.
- **Alerts** (phone, each once a day, `reports.alerts`): an account's median views of the last 3 days fell below half
  of the 3 days before; a clip slot has nothing waiting or fewer than 4 clips (`low_queue`); any active slot posted 0 in 24 h; a job failed 3× in 24 h; 5+ AI quota errors; an account lost
  followers since yesterday.
- **Website** (`docs/reports.js`, side menu "Reports", phone: More → Reports), all numbers computed in the browser:
  Growth (followers + views over time), Accounts (scorecards vs the period before: growing/flat/falling), Content (by
  type, streamer, hook A/B, layout, source, new vs reposted; top/bottom 10), Timing (weekday × hour heatmap, best
  hours, TikTok followers online), Production (clips waiting, days left per slot, posts/day, queue), Health (jobs,
  problems, AI quota, alerts), Audience (+ the owner's notes, `studio.json → audience_notes`), AI team (agent
  success, suggestions approved), Tests (`reports.experiments`: judge dates / 14-post rule), Tips (tipsterko record),
  Goals (`studio.json → goals`: account, metric followers|views_week|median_views|posts_week, target, date),
  Reports (weekly/monthly archive, "make now"). Every table has "Download CSV".

---

## 4e. Create page (Clip Studio → Create, built 27 Dec 2026)

The owner makes one video together with the AI. **Nothing posts without his tap** on Post or Plan.

- **Flow:** paste a link / write a wish / upload → `start`: AI watches it and answers with a recipe (hook, cuts, text, sound,
  length, why), a guess where the footage is from, 6 ideas with one favourite → page asks for the footage (link, upload,
  one of our streamers' newest stream) or an original → idea → one question per screen (AI's pick and his usual pick are
  marked, own words allowed, "skip the rest") → summary → `make` (clips) or `script` (he reads and edits the text) → `render`
  → previews → `change` in plain words makes a new version (old one stays), misheard subtitle words can be corrected line by line → account + time with a check per account.
- **Where things live:** projects, answers, saved styles and learned choices in the Durable Object `CreateStore`
  (`worker/src/create.js`), not in the repo. The website may only write `start`, `draft`, `name`, posts; the bot writes the rest;
  a result from an older job is refused (`job_at`). Video files are on the public release `create`. Job logs are public too.
- **AI in the browser:** the box "Ask the AI or tell it what you want" answers at once through `/ai`; it can change answers and add ideas.
- **`make`:** sources up to 25 min are downloaded whole (up to 20 min the AI watches them), longer ones are searched by transcript,
  `create.part_minutes` (90) at a time, newest part unless he gives from-to. Each moment is kept as a raw piece with 8 s
  extra on both sides for later changes. Subtitles are translated when people speak another language than the video's.
- **`script`/`render`:** cartoon, realistic pictures, story, quiz, would you rather (`toons.render`, `formats.render_*`) and
  `dub` (`dub.make_one` with his wish; no text step, cannot be changed afterwards).
- **The pasted link is only for style:** `make` refuses the same video as footage unless he says he filmed it.
- **Rules + check** (`create_rules.py`, settings in `config.yaml → create`): `only` = kinds of footage bound to accounts
  (reality, Pinkove Zvezde, film/series = none yet, owned cartoons = never), casino blocked, `topics` = warning when the account is
  about something else; reposts without our commentary = risky on Instagram and YouTube. Checked again by the bot before posting.
- **Posting:** `posts` in the project; now = `create.yml` step `post`, planned = Cloudflare timer every 10 min (`createDue`).
  A post is claimed first, so it can't go out twice. More than 6 h late = not posted, he is told. Logged in posts.json
  with streamer `create` and a `create` field (make, voice, language ...), which feeds "his earlier videos" in the next prompts.
- **Switch:** `create` (Control). Phone message when previews are ready (switch `alerts`).

## 5. How the main flows work

### 5.1 Clip making
`make.py` → for each non-paused streamer below its `queue_target`: newest unprocessed VOD (state/processed.json)
→ download audio/video (yt-dlp, timeouts 480 s for pieces up to 10 min, 900 s for longer, 1500 s otherwise) → faster-whisper transcript (Serbian for `language: sr`)
→ AI picks moments → `edit.py` renders each → upload to `queue`. Kick VODs that start with a short inserted part
(own clock, e.g. every lux27 stream) make ffmpeg write an empty file; `download_kick_section` then cuts from a trimmed
playlist. AI failure = "retry later", never a crash loop.
Short downloads (≤ 10 min of stream) give up after 8 minutes; if one hangs, the other popular moments of that same
stream are skipped until the next run.

### 5.2 Posting
`post.yml` hourly → `post.py` checks every slot: due when this run started? paused? approval mode (`approval: manual` → only clips approved
in the website)? Picks a clip and posts. Direct accounts (studio.json `direct`) first; Upload-Post for the rest and as
backup. After posting: log to state/posts.json, copy to `posted`, delete from `queue`, ntfy push.
Switches can stop everything (see §6.2).

### 5.3 Memes and tips
Same `post.yml` run; slots with `kind: memes` call `memes.make_and_post`, `kind: betting` call `betting`.

### 5.4 Learning loop
`stats.py` (daily views) → `analysis.py` (report, best times, A/B) → `radar.py` (who to clip) → `recycle.py`
(re-post winners). The owner reviews in Clip Studio; `auto_times` / `radar_auto` let the bot apply changes itself.

### 5.5 Pinkove Zvezde
YouTube blocks downloads from GitHub servers (cookies get flagged in ~2 days), so `pink.youtube: false`.
The owner uploads an episode file to the `pink-inbox` release; `pink.py` clips it (up to `inbox_clips_max`, 30; if the AI is down the file stays and the next run retries),
slot `pink` posts them first (priority) at 20:07 and `maligangster` (TikTok) posts only these, 15:07 18:07 21:07. One
clip goes to one slot, so together they use 4 a day. Upload at `/releases/edit/pink-inbox`, in the lower "Attach
binaries" box (under 2 GB; the text box only takes 10 MB). `pink-now.yml` starts the job at once and shares the
`make-clips` queue, so one upload is never processed twice. Subtitles use `large-v3-turbo`. The AI prompt prefers
Desingerica, Karleuša and jury fights and skips children. A slot's own `hashtags` replace the clip's, and hashtags
written inside the caption are removed for that slot. Copyright risk: TV Pink footage — owner accepted it.

---

## 6. Settings: config.yaml vs studio.json

`load_config()` (Python) and `applyStudio()` (website JS) apply the same rules, in this order:

1. `studio.config` — deep-merged into the whole config (dicts merge per key; lists/numbers/text replace; `null` deletes).
2. `studio.profiles.<slot>` — keys `times, platforms, paused, approval, auto_times, upload_user, streamers`.
3. `studio.streamers_new[]` — streamers added in the website (appended if the name is new).
4. `studio.streamers.<name>` — keys `paused, queue_target, profile, hashtags, credit, url, youtube, twitch, kick,
   focus, language, facecam, tags, tag, notify, whisper_model, campaigns`.

**If you add a new overridable key, add it in BOTH `clipper/common.py` (STREAMER_KEYS / PROFILE_KEYS) and
`docs/app.js` (STREAMER_KEYS / applyStudio).**

### 6.1 Other studio.json keys

| Key | Meaning |
|---|---|
| `labels` | Display names of slots in the website. |
| `switches` | On/off switches (below). |
| `approved` | Clip names approved for slots in manual-approval mode. |
| `direct` | `{slot: {instagram: "<account id>", youtube: "<account id>"}}` — post directly through Clip Studio's connected account instead of Upload-Post. Account ids look like `ig:<instagram id>`. |

### 6.2 Switches (`common.SWITCH_DEFAULTS`)
`posting, clip_making, memes, tips, top3, pinkove_zvezde, recycle, radar, reports, formats, reality, agents` (default on) and
`radar_auto` (default off). Toggle them in Clip Studio → Control. Code checks `switch("name")`.

### 6.3 Notable config.yaml keys
`clip_min_seconds / clip_max_seconds / clips_per_vod / max_clip_age_hours`, `whisper_model`, `hook_ab_share`,
`posting.timezone / window_minutes / profiles`, `time_platforms` (per-time extra platforms, e.g.
`{"15:07": [tiktok, youtube]}`), `extra_times + extra_platforms`, `priority`, `mirror` (copy a post to another
slot; currently unused), `memes.slots / vicevi_days / reels / story`, `betting`, `pink`, `youtube_compilations`,
`recycle`, `radar.candidates / protect / min_posts`, `llm.order / gemini_models`.

---

## 7. `state/` files (committed by the bot)

| File | Content |
|---|---|
| `posts.json` | Every post: name, streamer, profile, user, platforms, links, hook, hook_style, recycled_from, direct ids. |
| `stats.json` | Last ~7 days of posts with per-platform views/likes/comments/shares; `updated`. |
| `queue.json` | Waiting clips with hook, caption, layout, thumbnail URL (for the website and `pick_clip`). |
| `posting.json` | Whose turn it is per slot, last post time. |
| `processed.json` | VODs already clipped. |
| `ai_failed.json` | Last 50 failed AI calls `{at, caller, prompt (first 120 chars), run}`, written by `llm.complete()` when every provider failed; the retry list. |
| `errors.json` | Last 300 problems `{at, source, message, count, run}`; deduped per hour. Sources like `post/<slot>`, `clips/<streamer>`, `ai`, `direct/<slot>`, `pinkove-zvezde`. Shown in the website's Problems list. |
| `memes.json`, `betting.json`, `pink.json`, `compilations.json`, `recycled.json`, `winners.json`, `facecams.json` | Memory of each feature (history, results, done links, last Top 3 day per channel, re-posts, detected facecam boxes). |
| `radar.json`, `reports/`, `analyses/`, `suggested_times.json` | Radar, AI reports, video analyses, suggested posting times. |
| `agents/` | The AI team's state, see §4c. |
| `history/` | Long-term history for the Reports tab, see §4d. |
| `test.json` | Result of the last dry run ("Test run" button). |
| `integrations.json` | Which GitHub secrets exist (true/false only). |

---

## 8. Clip Studio

### 8.1 Website (`docs/`)
Static single-page app, no build step: `app.html`, `app.css`, `app.js` (vanilla JS), `js-yaml.min.js` (vendored).
Reads repo files from `raw.githubusercontent.com`; writes through the GitHub API — via the Clip Studio API proxy
(`/gh/...`) when signed in. `docs/api.json` = `{"url": "<worker url>", "login": true}`; when `login` is true the
site requires GitHub sign-in. Design: "control room" — graphite-blue, periwinkle actions, red only for on-air/problems;
fonts Bricolage Grotesque (headings) + Manrope. Phone: top bar + bottom tabs + "More" sheet.
Light mode: "☀ Light mode" under the menu (phone: More → Light / dark mode), saved in the browser (`cs_theme`); all
colours are CSS variables in `:root` / `:root[data-theme=light]` in `app.css`, so new styles should use the variables.
On/off checkboxes (`.toggle`) look like switches everywhere.

Tabs:
- **Overview** — "next on air" strip, problems banner (count + which jobs, latest one), KPIs with today's numbers,
  views per day chart (top 6 accounts + "all other"), active account cards (2 per row on phone), paused accounts folded.
- **Queue** — waiting clips (2 per row on phone); approve, post now, share/copy caption (manual TikTok), delete.
- **Schedule** — per slot: times, platforms, pause, approval mode, auto times, suggested times.
- **Posts** — filters by days/account/platform/streamer/views, sort, search.
- **Chat** (`docs/chat.js`, bottom bar "Chat"; Posts moved to "More") — ask about the data and give commands.
  The AI (model picked in **⚙ Admin**) calls tools: *look* tools read what the page loaded (overview, posts, queue,
  problems, AI team, job runs, settings); *action* tools: post now, start a job (make clips, Pink, meme, tip,
  reality, stats, key check, radar, dry-run post, run an agent), switches, pause/resume a slot, posting times,
  approve/reject suggestions, ask an agent. Each action has a permission in Admin: "Do it", "Ask me first" (a
  Do it / Cancel card) or "Never". No tool can delete clips or touch keys, secrets or connected accounts. Admin
  also holds the owner's rules (added to every request), a daily message limit and the actions history.
  Settings changes go through `saveStudio()` like any other edit. The conversation is kept in the browser.
- **Insights & AI** — analyze a video, AI reports, hook A/B, radar link (the old Ask AI box now points to Chat).
- **Accounts** — connected Instagram/YouTube accounts, Connect buttons, "What goes where" (writes `studio.direct`).
- **Integrations** — every integration with status, where its keys live, links; who can sign in; streamers editor
  (+ add streamer); slot names and Upload-Post profiles; AI settings; clip settings; raw `config.yaml` editor.
- **Control** — switches, pause all, test run, run jobs, recent runs, keys.

Saving: `saveStudio()` re-reads the server copy of studio.json and merges, so bot changes aren't lost.
Edits made in the website take effect at the next run of each job.

### 8.2 API (`worker/src/index.js`, Cloudflare Worker `clipstudio-api`)

| Route | Purpose |
|---|---|
| `/auth/login`, `/auth/callback` | GitHub OAuth sign-in; only allowed users; returns an HMAC-signed session (`#login=` in the URL). |
| `/me` | Signed-in user. |
| `/gh/<path>` | GitHub API proxy with the server's token (CS_GH_PAT or a token saved in the app). |
| `/accounts`, `/accounts/:id` (DELETE) | Connected accounts (no tokens returned). |
| `/connect/instagram`, `/connect/youtube` + callbacks | Official OAuth. Instagram uses **Unified login** (Facebook Login for Business, `IG_CONFIG_ID`): every Instagram account shared in the login is saved; tokens are system-user tokens that never expire; API host `graph.facebook.com/v23.0`. Old "Instagram login" path still exists for apps that have it. |
| `/bot/accounts`, `/bot/token/:id` | For the bot (header `X-Bot-Secret` = `CS_SECRET`): fresh tokens (refreshes Google tokens). |
| `/keys` (GET/PUT) | Gemini keys and a GitHub token saved from the app (stored in KV, never returned). |
| `/ai` | Ask AI through all Gemini keys (KV + GitHub secrets), rotating on quota; models from the request. |
| `/chat` | Chat tab: one model call with the page's tools; adds the owner's rules; picks the model from Chat admin (Gemini keys rotate; with "backup" on: the other Gemini models, Claude last / Gemini after Claude); counts the daily limit. |
| `/chat/settings` (GET/PUT), `/chat/log` (GET/POST) | Chat admin: model, backup, rules, daily limit (max 700, KV write limit), permissions; actions history (last 150). |
| `/bot/live` | AI agents report what they're doing (POST, `X-Bot-Secret`); kept in the Durable Object `LiveBoard`. |
| `/live` | The live board for the AI team page (signed in). |
| `/bot/image` | Free AI picture (Workers AI FLUX schnell, 1024×1024) for animated videos (header `X-Bot-Secret`). |
| `/status` | What the API has configured (booleans, ids, callback URLs, users). |
| `/users` (PUT) | Who may sign in (KV list added to `ALLOWED_USERS`). |

KV namespace `TOKENS`: `acct:<id>` (connected accounts), `cfg:gemini`, `cfg:github`, `cfg:users`, `cfg:timer` (last timer start), `cfg:chat` (Chat admin), `cfg:chatlog` (chat actions), `chat:n:<day>` (chat messages used).
Vars in `worker/wrangler.toml`: `REPO`, `APP_URL`, `ALLOWED_USERS`, `IG_APP_ID`, `IG_CONFIG_ID`.
Two crons (must match `worker/wrangler.toml`): daily 03:17 UTC refreshes old-style Instagram tokens; hourly at :08 is the
posting timer (§4), which uses the same GitHub token as `/gh`.

### 8.3 Meta app (Instagram direct)
Meta app **Clip Studio** (App ID 1472860917679608), use case "Manage messaging & content on Instagram",
API setup with **Unified login**, business portfolio "Clip Studio", configuration id 1847370099860749
(system-user token, never expires). Redirect URI: `<worker>/connect/instagram/callback`.
Connected: @carczarr, @tipsterko, @yugoslovenko. App is unpublished (fine: own accounts, no App Review needed).
Instagram accounts must be Professional and in the business portfolio.

### 8.4 Deploying the API
Actions → "Deploy Clip Studio API" (`worker.yml`): creates/looks up the KV namespace, ensures a workers.dev
subdomain, `wrangler deploy`, pushes secrets from GitHub secrets, writes `docs/api.json`.
Run it after changing any API secret or `worker/`.

---

## 9. Secrets (GitHub → Settings → Secrets → Actions)

Values are never shown anywhere; Clip Studio → Integrations shows set / missing.

| Secret | Used for |
|---|---|
| `UPLOAD_POST_API_KEY` | Upload-Post posting + analytics |
| `GEMINI_API_KEYS` (and/or `GEMINI_API_KEY`, `_2`, `_3`) | AI (free tier) |
| `ANTHROPIC_API_KEY` | Backup AI; also given to the API by `worker.yml` for Claude in the Chat tab |
| `YTDLP_COOKIES` | YouTube downloads (Netscape cookies; YouTube blocks GitHub anyway) |
| `NTFY_TOPIC`, `ALERT_EMAIL` | Phone push / email |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Deploying the API |
| `CS_SECRET` | Shared secret bot ↔ API (also session signing base) |
| `CS_GH_PAT` | GitHub token the API uses for `/gh` |
| `CS_GITHUB_CLIENT_ID`, `CS_GITHUB_CLIENT_SECRET` | GitHub sign-in OAuth app "Clip Studio" (callback `<worker>/auth/callback`) |
| `IG_APP_SECRET` | Meta app secret |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | YouTube direct (not set up yet) |

---

## 10. Platform limits and decisions (why things are the way they are)

- **TikTok direct posting** needs TikTok's audit of an own app; unaudited apps can only post private. So TikTok stays on
  Upload-Post. **Never build TikTok browser automation** (against TikTok's terms).
- **YouTube Data API** uploads from unverified projects are private until Google's audit; ~100 uploads/day quota.
  YouTube stays on Upload-Post until audited.
- **Instagram**: Standard Access works for own accounts without App Review; 100 API posts / 24 h per account.
- **Cloudflare free**: 100k requests/day, KV 100k reads / 1k writes per day — plenty.
- **Repo must stay public** (free unlimited Actions minutes). Never commit secrets or tokens.
- **AI**: Gemini free tier first (switched 11–13 Dec after Anthropic credits ran out and posting stopped). Each clip run
  checks AI first so a dead key doesn't waste hours of transcription.
- **Content rules**: no reposting of Zadruga footage (memes about it are original images); Pinkove Zvezde clips were
  requested by the owner despite copyright risk. Only clip streamers who allow clipping.

### Performance notes (14 Dec 2026, 7-day data)
Balkan TikTok is the engine (Ljatif mean ~10K with a 69K hit, Zile median ~1.25K). Kai TikTok ~500, Kai YouTube Top 3
~760–850. Instagram ~120–230 everywhere. Balkan Top 3 on carczarr YouTube ~1 view (stopped). Just-chatting (`irl`)
clips ~180 median vs ~500 split/gameplay. Best hours 16–17 and 22; 23–01 weakest. Changes made that day: carczarr IG/YT
switched to Balkan clips, Lacy paused, US mirrors to carczarr IG removed, Kai 15:07 + Balkan 17:07 also to YouTube,
Zile queue 5, irl clips posted last, memes mostly "relatable" + a daily `vicevi` carousel at 16:07.

---

## 11. Common tasks

| Task | How |
|---|---|
| Post something now | Website → Queue → "Post now", or Actions → Post clip → `force: 1`, `profile`, `clip`. |
| Test without posting | Website → Control → Test run (or `post.yml` with `dry_run: 1`) → state/test.json. |
| Pause a slot / everything | Website → Schedule (slot) or Control (switches). |
| Add a streamer | Website → Integrations → Streamers → Add a streamer → Save. |
| Re-clip a VOD | Remove it from state/processed.json. |
| Remove a bad clip | Website → Queue → Delete (or delete its 3 files from the `queue` release). |
| Pinkove Zvezde episode | Upload the video file to the `pink-inbox` release. |
| Check AI keys | Actions → AI check. |
| Connect an Instagram account | Website → Accounts → Connect Instagram → tick the accounts → then "What goes where" → Save. |
| Something broke | Website → Overview problems banner → Control → recent runs; state/errors.json; Actions logs. |

---

## 12. History (short)

- Nov 2026: started as a GTA 6 clipper (repo name geTeAKlips), Upload-Post + Claude.
- Late Nov–early Dec: Balkan streamers, memes (yugoslovenko), football tips (@tipsterko), Top 3 compilations, health/stats.
- 9–13 Dec: Pinkove Zvezde inbox, Gemini with key rotation, Clip Studio website, analytics reports, radar, recycling,
  hook A/B, approval mode, switches, GitHub sign-in, Cloudflare API, direct Instagram (Unified login).
- 18 Dec: tips switched to ESPN data (Gemini free tier lost web search); Kai 18:07 also to YouTube; four test
  slots with original formats (quiz, stories, would-you-rather) added next to the existing content.
- 14 Dec: Integrations & settings page (everything editable), redesign, analytics-driven slot changes, this document.
- 19 Dec: cartoon/photo story series, reality clips (yugoslovenko + reality YouTube), Orus voice. `GROWTH_PLAN.md`
  written: research, one genre per account, tipsterko plan, roadmap (nothing switched until the owner agrees).
- 20 Dec: posting timer moved to Cloudflare (hourly at :08) after the owner's old Claude account expired; one daily
  Claude health check. New TikTok MaliGangster (`maligangster`): Pinkove Zvezde from uploaded episodes, up to 30 clips
  each, automatic. Uploads are kept when the AI is down. Pinkove Zvezde subtitles switched from `small` to
  `large-v3-turbo`. Rule: every run that changes something updates the docs.
- 20 Dec: the bot hides email addresses in job logs; the old posting logs that showed the owner's address were deleted.
- 20 Dec: MaloGaze TikTok switched from Kai clips to original videos (2 "What if", 1 story, 1 would-you-rather a day); Kai
  stays on YouTube. "What if" left Biciklom. Chat stories built (`chats.py`) but rejected by the owner.
- 20 Dec (second research, owner agreed): original AI stories get 0–160 views, Balkan clips thousands; Instagram stops
  recommending pages that mostly repost (30-day window). So: Balkan clips, reality and Pinkove Zvezde off Instagram,
  carczarr YouTube paused, Baka Prase test on carczarr TikTok instead of car videos. @marlog2, `balkan2`, Kai YouTube
  and the memes were left exactly as they were. "What if" on MaloGaze is judged on 2 Jan.
- 20 Dec: AI agent team (§4c): Gemini orchestrator + Ops, Analyst, Researcher, Creator, Designer, Worker every
  morning (agents.yml), Claude Director (replaces the daily health check) and weekly Claude Strategist; new
  Clip Studio tab "AI team" with proposals to approve; API route `/bot/keys`; timer also starts agents 09–12.
- 21 Dec: Reports tab (§4d): long-term history (posts archive, daily followers/views per account, audience),
  12 dashboard pages with CSV download, weekly + monthly reports, phone alerts, goals; new 📑 Reporter agent.
- 21 Dec: Clip Studio "Gemini key" box checks a pasted key with Google instead of requiring it to start with
  "AIza" (Google's newer keys can look different).
- 21 Dec: fix: the agents' in-between saves now include state/history (they were failing and a run hung ~25 min).
- 27 Dec: Create page (§4e): make single videos with the AI from a link, a wish or an upload; saved styles, versions, account
  check, post now or plan. Existing makers got reusable `render` functions (same output as before); commentator also speaks English;
  posts without a credit no longer end with an empty 🎥.
- 25 Dec: smarter AI team (owner agreed to all steps): new ✅ Checker, results measured after 7 days, shared memory,
  take back / cancel; Researcher merged into Creator, which may only use real clips (24 invented ideas about real
  streamers removed). New Team page (live office, one screen, swipe), weekly story, clip journey, TV mode. Fixed:
  posts per day in the history (days were frozen at their morning value), one shared 7-day total on all pages
  (memes included), views never go down, squashed chart labels on phones. Banner at 22 % cancelled: split clips
  already have it on the line between camera and game (33 %).
- 21 Dec: FUTURE_PLAN step 3.5 recorded: new RISK account with automatic film/series recaps (studied @djmovie269);
  owner chose real films and series on a new account only; not built yet.
- 21 Dec: FUTURE_PLAN step 0.5 recorded (free AI backups: Groq + Cloudflare Workers AI) and offered as a build
  proposal in Clip Studio → Team; nothing built yet.
- 21 Dec: subtitles and captions checked before every video (`captions.py`, owner: "extra careful, English and
  above all Serbian"): stream-clip subtitles now use `large-v3-turbo` (Serbian was `small`, English `small.en`),
  Cyrillic → latinica, Whisper's made-up lines removed, AI proofreading of subtitles + hook/title/caption for stream
  clips, Pinkove Zvezde, and every AI-written script/quiz/story/meme text (`formats.ask`, memes); narration
  subtitles matched word by word to the voice. Queue shows "✓ text checked". Switch `caption_check`.
- 21 Dec: AI team fails fast on Gemini quota (`GEMINI_NO_WAIT=1`, no 35 s waits per key) and the Researcher no
  longer tries web search (blocked on free Gemini); failed jobs retry in the next run.
- 21 Dec: Claude Director: long clip downloads now give up after 15 min instead of 25 (approved build ops8006670).
- 21 Dec: Baka Prase casino filter switched off at the owner's request (`skip_gambling: false`); every clip had a casino on screen.
  `gambling.py` stays available for other streamers.
- 21 Dec: owner added 15 Gemini keys (3 accounts) to `GEMINI_API_KEYS`; new `key-check.yml` tests them. Logs show key numbers, not key endings.
- 21 Dec (owner): Baka Prase clips kept as made (his stream's casino sponsor panel stays in the frame), up to 6 waiting, moments with Marko Jack first.
- 21 Dec (owner): Delić clips also put moments with Marko Jack first (he has no Kick channel; TikTok @marko.jack is not reposted).
- 21 Dec: AI team page is live: agents report every step (`agents.live()` → API `/bot/live`, a Durable Object
  `LiveBoard`, no KV writes); the page asks `/live` every 4 s and repaints only the live parts (hero, cards with
  progress, live feed, timeline). Restyled as a control room.
- 21 Dec: AI team page got a health strip (posting, clip making, AI keys, Claude backup, post timer, Pinkove Zvezde
  stock), "Today's posts" (every slot: posted / missed + why / later), "Ask the team" (studio.json `agents.requests`
  → job `ask` → `state/agents/answers.json`), and before/after median views on applied settings changes. The Worker
  closes duplicate and already-done suggestions (`tidy_proposals`, uses recent commit titles); agents also see recent
  changes so they stop re-suggesting them. Proposal IDs are now unique (three shared one before). Phone alerts
  (`common.alert`, switch `alerts`, max once per key per day, `state/alerts.json`): missed or failed post, an AI job
  failing 3×, new suggestions waiting. Approved builds are built by the daily Claude task "Clipper: daily health
  check + fixes" (one a day).
- 21 Dec: Chat tab: an AI chat that answers from the live data and does things (jobs, switches, pause, times,
  suggestions, ask an agent) with per-action permissions, the owner's rules, model choice (free Gemini by default,
  Claude optional), daily limit and history in **⚙ Admin** (API `/chat`, `/chat/settings`, `/chat/log`).
- 21 Dec: website redesign: light mode, switch-style toggles, Overview with today's numbers, a shorter problems
  banner, a chart that no longer repeats colours, paused accounts folded, 2-per-row cards on phone, a clearer phone
  bottom bar.
- 21 Dec: Tutz and Stale (two of the most-watched Serbian Kick streamers) added to @marlog2; "Probe sources" now
  downloads only 30 seconds per page (with ffmpeg), so long stream recordings can't hang it.
- 21 Dec: honest clip texts (owner: a Kai clip said "GTA 6" but wasn't GTA). The AI prompt (`analyze.py`) now names a
  game only if the clip itself shows it and returns a `game` field; the default focus is "any game, IRL or just
  chatting" (Dom keeps a GTA 6 focus for his campaign); the general `#gta6 #gtavi` tags go only on GTA clips
  (`post.is_gta_clip`). Clips already queued get corrected titles/captions from `state/text_fixes.json` at posting
  (queue files can't be edited from Claude sessions).
- 21 Dec: new job "Fix GTA titles on YouTube" (`retitle.yml`, `clipper/retitle.py`): Gemini watches each of our YouTube
  Shorts whose title says GTA and, if the video isn't GTA, Upload-Post's edit API sets an honest title + description
  (names only the streamer). Checked videos are kept in `state/retitled.json`. First run: 19 Kai Shorts checked,
  14 renamed, 5 real GTA moments kept.
- 21 Dec: `FUTURE_PLAN.md` (owner's plan: GROW accounts with lightly edited clips, ORIGINAL accounts, isolated RISK
  reality accounts, stages G1→O, proposed account map) and the research behind it in `research/`.
- 22 Dec: Claude Director: `toons.script` retries up to 4 times with the fact-check complaint fed back, and its error now says why (fix for "no whatif script passed").
- 22 Dec: a failed upload (e.g. Upload-Post's shared YouTube daily limit, hit at the 18:07 Kai slot on 21 and 22 Dec)
  is now listed in Clip Studio "Problems" instead of only in the job log.
- 22 Dec: Kai (MaloGaze YouTube) posts at 12:07 and 15:07 instead of 15:07 and 18:07 (owner): the evening upload hit
  Upload-Post's shared YouTube daily limit on 21 and 22 Dec. 12:07 is the first posting run of the day.
- 23 Dec: new Instagram account yugomemi (on the Upload-Post profile `kai`) posts Baka Prase clips 4 a day (slot
  `yugomemi_baka`); Baka now keeps 12 clips waiting and takes 5 per stream (each clip still goes to one account only).
- 23 Dec: new Instagram plavimikimaus (Upload-Post profile `dom`) posts Pinkove Zvezde clips 3 a day (slot `plavimikimaus`),
  sharing the Pink clip pool with MaliGangster (each clip goes to one account); reality rule in CLAUDE.md updated.
- 23 Dec (fix, owner): plavimikimaus Instagram gets the **same** clip as MaliGangster at the same time (`mirror` on the
  `maligangster` slot, Upload-Post profile `dom`) instead of its own slot. A failed copy now shows in Problems.
- 23 Dec: a `mirror` with a `name` (plavimikimaus) is logged in posts.json as its own account (`mirror_of`), so its
  views are tracked and it has its own card on the Overview and its own rows in Posts/Reports.
- 23 Dec: animated videos (`kind: toon`: stories, cars, What if) are uploaded with the AI label (`is_ai_generated`,
  `facebook_is_ai_generated`) after TikTok held back an unlabelled AI car video from non-followers.
- 23 Dec: Claude Director built proposal ops8653481: a meme/tips slot that posts nothing and a slot skipped because all platforms are blocked now log a Problem; failed AI calls are listed in `state/ai_failed.json`.
- 23 Dec: one waiting Ljatif clip had an English caption; corrected to Serbian via `state/text_fixes.json`.
- 23 Dec: "Check AI keys" (`key-check.yml`) also tests the Groq key (secret GROQ_API_KEY).
- 23 Dec: AI safety + frame check before each new streamer / Pink clip is edited (`clipper/safety.py`, switch
  `clip_safety` in Control): Gemini looks at 6 frames and picks the frame ("vertical" = cut as before, "wide" = the
  whole 16:9 picture in the middle on a blurred background, new layout `wide`), blurs fixed risky areas (casino /
  betting ads and promo codes, QR codes, phone numbers, plates, nudity, other platforms' logos) and skips clips that
  can't be posted at all. Files stay 9:16 (Shorts/Reels/TikTok need vertical). A failed check never blocks a clip.
- 24 Dec: new editing options in `edit.render(style=...)`, **off for real clips until the owner approves**: A backstory
  card, B karaoke captions (active word bigger, money/numbers green), E zoom + shake on the loudest moment, F progress
  bar, G loop ending (last 0.4 s fades into the first frame), H "Ko je u pravu? 1/2" end card. Samples: Actions →
  "Style samples (review only)" (`style-samples.yml`, `clipper/style_samples.py`) → GitHub release `samples`.
- 24 Dec: the AI "wide" frame no longer replaces the face cam + game split layout (the split already shows both).
- 24 Dec: the owner approved all six new edits (A backstory, B karaoke, E zoom + shake, F progress bar, G loop,
  H "Ko je u pravu?") for every new streamer and Pink clip (`clipper/style.py`, switch `edit_style` in Control).
  The AI texts for A and H are proofread like all on-screen text; clips already waiting keep the old look.
- 24 Dec: Claude Director built the Groq free AI backup (`llm.py`, order gemini → groq → claude, `GROQ_API_KEY` passed to the workflows, Control tab order list); AI error messages are no longer cut at 200 characters. Cloudflare Workers AI backup is still to do.
- 24 Dec: the AI's clip list is read more forgivingly (extra commas, curly quotes), after a Genije stream part was
  skipped because of one stray comma.
- 25 Dec: Claude Director: AI error reasons are now the short API message (e.g. "credit balance is too low") instead of a cut-off JSON; checked that posting never uses AI (proposal ops9305680440).
- 25 Dec: research report "Views and followers growth plan" saved in `research/` (own-data diagnosis per account + plan).
- 25 Dec: growth plan switched on (owner: "i agree with all"): @marlog2 (`gta` slot) gives ~3 of 4 posts to its winners
  Ljatif, Genije, Zile (`favor:` key, `post.pick_clip`), Ljatif/Genije queue 5; no casino-centred clips anywhere
  (clip-finding prompt + safety skip; sponsor panels still only blurred); @tipsterko and MaloGaze AITA paused (studio.json);
  yugoslovenko joke carousel only Wed + Sat; repeated AI titles blocked (`formats.unique_title`); reports judge by
  median and "% above the account's median", real comments without our own (`analysis.py`); posts tagged
  `edit_style`; health report warns when a clip slot has less than a day of clips waiting.
- 26 Dec: cartoon dubs started (owner): `dub.py` + `dub-samples.yml` make Serbian funny dubs of public-domain cartoons
  (Popeye 1936–57 PD shorts, Fleischer Superman, Casper 1945, Falling Hare) for Biciklom YouTube; samples only,
  nothing posted. Tom & Jerry / Scooby-Doo excluded (still owned). `voice.gemini_speak` takes an acting style.
- 26 Dec: phone alerts also warn when a clip slot has fewer than 4 clips waiting and when an active slot posted 0 times in 24 h
  (owner-approved proposal ops9305680441; `history.alerts`, `reports.alerts.low_queue`).
- 26 Dec: cartoon dubs: lines must fit the mouth time, only clips that pass the funny (7+) and Serbian (8+) check are
  kept, crude words fail the check, old Yugoslav dub names (Popaj, Olivija, Badža). 3 samples sent to the owner.
- 26 Dec: cartoon dubs live (owner OK'd the first 3): slot `biciklom_crtaci` 17:07 Biciklom YouTube, `dubs.yml`
  daily top-up; much stricter making: speech split into turns, Gemini hears who talks (man/woman/child, narrator),
  6 ideas → best 2 → script, funny 8+ needed, lines shortened to fit the mouth time, final check of the finished dub.
- 26 Dec: cartoon dubs faster and sturdier: a busy Gemini key is skipped at once for video checks (waiting 35 s per
  key once took 43 min), AI replies retried when the JSON is broken, talkiest cartoons first, samples uploaded one by one.
- 26 Dec: cartoon dubs (owner agreed to all): no credit/AI line on the picture; copy to yugoslovenko Instagram;
  episode numbers; same voice per character; seasonal story hints; learns from our best/worst dub titles;
  Sunday weekly compilation video on Biciklom YouTube.
- 26 Dec: backup ladder so accounts always have something to post (owner): an account with less than a day of clips
  (`health.low_accounts`) makes `make.py` go back up to `backup_look_back_vods` (8) streams of its streamers (step 1);
  reserve streamers (`reserve: true`, first: Galaksy for @marlog2) are clipped only while the account is still low
  (step 2); if a slot still has no clip, `post.throwback` re-posts the account's best clip from 21+ days ago with a
  new AI title, once per clip (step 3, switch `backup_repost`, `state/throwbacks.json`). Winners (2x the account
  median) stay in the "posted" release 120 days instead of 8. Each backup use shows in Clip Studio Problems.
- 27 Dec: cartoon dubs are started by the Cloudflare timer (GitHub's cron for `dubs.yml` never fired): daily 10:08
  Skopje, after the Gemini quota resets (voices ran out of quota late in the day), and Sunday 19:08 `mode=weekly`;
  the timer can now pass inputs (`file?mode=x`). Daily check counts meme posts from `state/memes.json` (false
  "tips posted 0 times" alert).
- 27 Dec: AI pictures from the Pollinations backup are made 80 px taller and the bottom is cut off: its
  "pollinations.ai" mark (printed even with nologo) made Instagram flag carczarr's own AI videos as not original.
- 27 Dec: `commentary.py` (Instagram commentator version) built; samples only. carczarr's streamer slot stays paused.
- 27 Dec: plavimikimaus copy paused (`mirror.paused`), Instagram marked the account "not original"; it restarts with
  commentator versions once the owner approves the samples.
- 27 Dec: Claude Director built the approved HUD-safe hook position (`des9342582110`): gameplay-layout hook moved from y=210 to 175 so it ends above the game picture; split banner stays at the camera/game line.
- 27 Dec: commentator versions live (owner agreed): yugomemi slot and the plavimikimaus copy post only the `.ig`
  commentator version (one pause + ending); `komentar.yml` makes them 4×/day. Fixed: the slot setting `favor`
  (@marlog2 winners Ljatif/Genije/Zile) was never passed to posting, so the 3-of-4 rule did not work until now.
- 27 Dec: cartoon dubs + commentator: AI text calls skip busy Gemini keys at once (then Groq / Claude) instead of
  waiting 35 s per key; fixed a crash saving the `.ig` file.
- 27 Dec: AI picture videos (cartoon/picture stories, Create page) move with free 3D depth motion (`depth.py`,
  switch `depth_motion`) instead of a flat zoom. Paid real AI video waits for the owner's fal.ai key.
- 27 Dec: `kaggle_video.py` + `kaggle-video.yml`: free AI moving shots on Kaggle's GPU (waits for the owner's Kaggle key).
- 27 Dec: Kaggle video: the first test ran out of GPU memory; the text encoder now runs on Kaggle's CPU and the
  T4 only holds the video model. Kaggle's free GPU queue took ~80 min before the run started.
- 27 Dec: first free Kaggle AI shot works (5 s, 480x832, 14 min on the T4 after ~50 min queue): real motion (stirring,
  steam, smile); fixed afterwards: Wan's own negative prompt against fake letters, no "at the camera" in prompts.
- 28 Dec: AI stories get free Kaggle moving shots: `stories.py` prepares them overnight, `toons.make` uses them
  (switch `kaggle_video`); Kaggle shots are now square to fit the story card.
- 29 Dec: cartoon dubs pass at funny 7+ / Serbian 7+ (8+ let none through for 2 days, Biciklom missed posts) and stop
  starting new cartoons after 95 min; reality reads the upload time from TikTok ids, accepts unknown lengths and
  logs per source why videos are skipped (it made 0 clips since 28 Dec).
- 29 Dec: Kick video listing (`make.list_vods`) retries 3 times with a wait (yt-dlp "Read timed out" on Ljatif and
  Zile no longer costs a whole run); approved agent proposal ops4492241570 closed.
- 29 Dec: reality takes fan-page videos up to 7 days old (was 3): over the holidays 66 of 84 listed videos were older
  than 3 days and the rest were already used.
- 29 Dec (owner, option b): casino moments are allowed again when the streamer's reaction / words are the point; the
  safety check blurs the whole casino game area (face cam stays), hooks/captions never mention casino or betting.
  Baka Prase had run out of clips because most of his stream time is casino.
- 29 Dec: Claude daily budget (owner): `llm._claude` stops for the day after `llm.claude_daily_usd` ($0.50) and the
  bot waits for Gemini / Groq; spend per day in `state/claude_usage.json`, shown in the twice-daily report.
- 29 Dec (owner): reality gets 5 new TikTok fan pages (@republika.rijaliti @zadrugari9 @light..or..dark
  @mambasanja @lena_elita7; @elita_klipovi and @elita10_uzivo were unreadable; hashtag feeds were tried first but yt-dlp can't read them) because its 6 fan pages were used up; @carczarr (balkan2) times
  14:07 16:07 21:07 (15:07 + 16:07 were too close for the 75-min rule, so 16:07 never posted).
- 30 Dec: morning alerts ("only N clips waiting", "posted 0 times") recount the queue and posts.json live instead of
  trusting digest.json, which can be ~13 h old (gave false alerts for kai, yugo_reality, maligangster, biciklom_crtaci).
- 31 Dec: cartoon dubs (crtaci) stay in the queue up to 30 days (`cartoon_dubs.max_age_hours`, 720) instead of the
  36 h stale rule for stream clips; 3 finished dubs had been thrown away, leaving Biciklom with 0.
- 1 Jan 2027: downloader health check (approved proposal ops7081454400): the twice-daily health run now tests Kick/Twitch/YouTube listing and warns on the phone if a site stops working (`clipper/downloadcheck.py`).
- 1 Jan: commentator (komentar) stops after 60 min and saves its log after every clip; a run with many new Pink
  clips had hit the 80-min limit and lost its log, so it would have redone the same clips.
- 1 Jan 2027 (owner): 🕵️ Investigator agent, hourly: re-runs failed jobs once, starts clip makers for low accounts,
  hands code bugs to the Claude Director (`state/agents/investigations.json`), phones the owner only for what needs
  him; noisy alerts (low queue, failed jobs, post failed, agent failed) no longer push; health report quieter.
- 1 Jan 2027 (owner): 🌱 Grower agent (09:42): finds each account's winners (3x its median), re-posts them to sister
  accounts (recycle from 800 views for these), tells the clip picker what works, suggests bigger moves.
- 2 Jan: recycle.py skips a clip whose re-post copy already exists (queue, posted or posts.json); two runs at once
  had re-posted the same Baka clip twice to yugomemi.
- 2 Jan: clip length is now saved (`duration` in the clip's json by make.py, copied into state/posts.json by post.py)
  and the daily stats report shows "Avg views by clip length" (under 20s / 20-35s / 35s+). Older posts have no length.
- 2 Jan (owner): yugomemi (yugomemi_baka) posts at 20:07 and 22:07 (17:07 posts got 0-7 views; 20:07/22:07 got most hits).
