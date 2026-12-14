# geTeAKlips + Clip Studio

Automatic short-form content business on free infrastructure: streamer clips (Kick / Twitch / YouTube → TikTok,
Instagram Reels, YouTube Shorts), Serbian memes, Pinkove Zvezde clips, football tips, daily YouTube Top 3,
stats and AI reports — all running on GitHub Actions, managed from the **Clip Studio** website.

- **Clip Studio:** https://tralesmile.github.io/geTeAKlips/app.html (sign in with GitHub)
- **Trend radar:** https://tralesmile.github.io/geTeAKlips/radar.html

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)**: how everything works (accounts, jobs, settings, website, API, secrets, decisions).
- **[CLAUDE.md](CLAUDE.md)**: rules for AI assistants and anyone changing the code.
- **`config.yaml`**: every setting, with comments. Changes made in Clip Studio are saved in `studio.json` and win over it.

## Quick reference

| Want to… | Do this |
|---|---|
| See what's posting, views, problems | Clip Studio → Overview |
| Change times, platforms, pause an account | Clip Studio → Schedule |
| Add or change streamers, AI and clip settings | Clip Studio → Integrations |
| Connect Instagram / choose direct posting | Clip Studio → Accounts |
| Stop everything / test run / start a job | Clip Studio → Control |
| Clip a Pinkove Zvezde episode | Upload the video to the `pink-inbox` release |
