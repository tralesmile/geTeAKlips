# Rules for AI assistants working on this repo

Read `ARCHITECTURE.md` first: it explains every part of the system. `GROWTH_PLAN.md` is the content strategy. `FUTURE_PLAN.md` is the owner's plan from 21 Dec 2026 (GROW / ORIGINAL / RISK accounts, step by step); follow it
and only switch on its steps when he agrees. This file is the short list of rules.

## The owner
- GitHub `tralesmile`, North Macedonia, **Skopje time** (Europe/Skopje). Talk in plain, short language; he is not a
  programmer by trade and mostly uses his phone. Explain what changed and what he needs to do, not the code.
- Budget: free first. A domain per year is fine; ~$20/month only as an edge case. Upload-Post is the only paid service.

## Never do without the owner asking
- Delete queued clips, rewrite git history, force-push, or touch secrets.
- Change streamers, accounts, posting times, platforms or caption style on your own (suggest, then do it when he agrees).
- Make the repo private (Actions minutes are free only because it is public).
- Put keys, tokens or secret values in code, commits, docs or chat. Keys go in GitHub secrets or the Clip Studio app.
- Build TikTok browser automation or other ways around a platform's rules.
- Add reality-show footage to any account other than yugoslovenko and the reality YouTube channel (the owner
  asked for reality clips on 19 Dec 2026, knowing the copyright risk, and only there). Exception (owner, 20 Dec):
  MaliGangster TikTok gets Pinkove Zvezde clips, cut by us from episodes in `pink-inbox`. Exception (owner, 23 Dec):
  plavimikimaus Instagram gets the same Pinkove Zvezde clips.
- Use cartoon footage except old public-domain cartoons for Biciklom YouTube dubs (owner, 26 Dec 2026; `cartoon_dubs`
  in config.yaml). Never cartoons someone still owns (Tom & Jerry, Scooby-Doo, Disney, Looney Tunes that are not PD).
- Put film or series footage on any account except the planned new film-recap RISK account (owner chose real films
  and series for that new account only, 21 Dec 2026; FUTURE_PLAN.md step 3.5; not built yet).

## How to work here
- Settings: `config.yaml` is the base, `studio.json` (written by the website) overrides it. If you add an overridable
  key, update both `clipper/common.py` and `docs/app.js` (see ARCHITECTURE.md §6).
- Every AI call goes through `clipper/llm.py → complete()` (Gemini first, Claude backup). Don't call AI APIs directly.
- Every subtitle, on-screen text and post caption goes through `clipper/captions.py` (owner's rule, 21 Dec 2026:
  be extra careful with English and above all Serbian text; Serbian is always latinica with č ć š ž đ).
- Errors the owner should see: `common.log_error(source, message)` → shows in Clip Studio "Problems".
- New on/off behaviour: add a switch to `common.SWITCH_DEFAULTS` and the Control tab, check it with `switch(name)`.
- Workflows that commit state must use the pull-rebase-push retry loop already used everywhere.
- Long commands need timeouts (`common.run` has defaults); a stuck download must not block a run for hours.
- Website is plain HTML/CSS/JS with no build step. Keep it working on phone (bottom bar layout under 860 px).
- After changing `worker/`, deploy with Actions → "Deploy Clip Studio API" (`worker.yml`).
- Test posting changes with a dry run (`post.yml`, `dry_run: 1`) before relying on them.
- **Every session or scheduled run that changes anything updates the documentation before it ends** (owner's rule,
  20 Dec 2026): the part of ARCHITECTURE.md that describes it, plus one dated line in its §12 History. Put it in the
  same commit as the change. A run that changes nothing adds nothing.
- Write commit messages that say what changed for the owner ("Kai 15:07 clip also to YouTube"), and update
  ARCHITECTURE.md when you change how something works.
