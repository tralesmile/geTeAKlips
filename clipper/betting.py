"""Serbian football tips page: 3 tips a day with a short analysis, built from
today's real fixtures that Claude looks up with web search. Every post carries
an 18+ / play-responsibly note, and the first post of the day shows yesterday's
honest record. Posted to Instagram via Upload-Post.

Called by clipper/post.py for profiles with `kind: betting`.
"""
import json
import os
import random
import re
import time
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw

from .common import ROOT, WORK
from .memes import FONT_BODY, FONT_HEAVY, H, W, _fit, _font, _gradient, _pill, story_version

STATE = ROOT / "state" / "betting.json"
DISCLAIMER = "18+ · Igraj odgovorno · Tip nije garancija"


def _claude(cfg, prompt, searches=8):
    """Claude with live web search; returns the parsed JSON object it answers with."""
    for attempt in range(3):
        from .llm import complete
        text = complete(cfg, prompt, 4000, search=searches)
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                pass
        print(f"betting reply not usable (attempt {attempt + 1}): {text[-500:]}")
    raise RuntimeError("no usable reply")


def load_state():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"tips": []}


TIP_PROMPT = """Danas je {today} ({weekday}), sada je {now} po srednjoevropskom vremenu.
Ti si analitičar srpske Instagram stranice sa fudbalskim tipovima.

{fixture_rule}
Već objavljeni tipovi danas (NE ponavljaj utakmicu):
{used}

Izaberi JEDNU utakmicu i JEDAN SIGURAN tip. Stranica živi od visokog procenta
pogodaka, ne od visoke kvote: biraj tipove sa kvotom oko 1.30-1.70, npr. dupla šansa
(1X, X2), 1-3 golova / 2+ golova kada oba tima daju golove, favorit pobeđuje (1 ili 2)
samo kad je favorit jasno jači i u formi, "domaćin daje gol". IZBEGAVAJ: X (nerešeno),
tačan rezultat, kombinacije ("1 & 3+"), 3+ i 4+, autsajdere i utakmice gde je favorit
oslabljen povredama ili rotacijom. Ako danas posle {earliest} nema dovoljno sigurnog
tipa, vrati samo {{"skip": true}} - bolje da preskočimo nego da promašimo. Analiza na srpskom, LATINICOM: 3 kratke činjenice (forma, međusobni
dueli, povrede/izostanci, motivacija), svaka max 90 znakova.

Vrati SAMO JSON:
{{"league": "liga", "home": "domaćin", "away": "gost", "kickoff": "HH:MM",
  "tip": "kratak tip, npr. 1 ili 3+ ili GG", "tip_name": "objašnjenje tipa, npr. Pobeda domaćina",
  "confidence": 1-5, "reasons": ["...", "...", "..."],
  "caption": "2-3 rečenice analize za opis objave + pitanje pratiocima (npr. 'Igrate li i vi ovaj tip?')",
  "sources": ["url", "url"]}}"""

FIXTURE_RULE = """Koristi web pretragu da nađeš STVARNE utakmice koje se igraju DANAS i počinju posle
{earliest} (top lige: Engleska, Španija, Italija, Nemačka, Francuska, Liga šampiona,
Liga Evrope, Superliga Srbije...). Ne izmišljaj utakmice, rezultate ni povrede:
koristi samo ono što si našao."""

LIST_RULE = """Ovo su STVARNE utakmice koje se igraju danas posle {earliest} (zvanični raspored, sa formom
timova - W pobeda, D nerešeno, L poraz, poslednja utakmica desno - učinkom i kvotama kad postoje):
{fixtures}
Biraj SAMO sa ove liste i prepiši imena timova i vreme tačno. Ne izmišljaj povrede ni
izostanke: oslanjaj se na formu, učinak, kvote i ono što opšte znaš o timovima."""

RESULT_PROMPT_LIST = """Ovo su konačni rezultati utakmica od {day}:
{results}
Za svaki tip reci da li je prošao. Ako utakmice nema na listi, stavi "unknown".
{tips}
Vrati SAMO JSON: {{"results": [{{"id": "...", "score": "2:1", "won": true|false|"unknown"}}]}}"""

RESULT_PROMPT = """Pronađi KONAČNE rezultate ovih fudbalskih utakmica (igrane {day}) i za svaki
tip reci da li je prošao. Koristi web pretragu. Ako ne nađeš rezultat, stavi "unknown".
{tips}
Vrati SAMO JSON: {{"results": [{{"id": "...", "score": "2:1", "won": true|false|"unknown"}}]}}"""


def settle_yesterday(cfg, state, tz):
    """Check yesterday's tips; returns (wins, total) or None."""
    yday = (datetime.now(tz) - timedelta(days=1)).strftime("%Y-%m-%d")
    open_tips = [t for t in state["tips"] if t["date"] == yday and "won" not in t]
    if open_tips:
        listing = "\n".join(f'- id {t["id"]}: {t["home"]} - {t["away"]} ({t["league"]}), tip {t["tip"]}'
                            for t in open_tips)
        try:
            from . import fixtures
            done_ms = [m for m in fixtures.matches(datetime.now(tz).date() - timedelta(days=1), tz) if m["finished"]]
            if done_ms:       # real final scores: no web search needed
                res = _claude(cfg, RESULT_PROMPT_LIST.format(day=yday, results=fixtures.listing(done_ms),
                                                             tips=listing), searches=0)
            else:
                res = _claude(cfg, RESULT_PROMPT.format(day=yday, tips=listing), searches=6)
            for r in res.get("results", []):
                for t in open_tips:
                    if t["id"] == str(r.get("id")) and r.get("won") in (True, False):
                        t["won"], t["score"] = r["won"], r.get("score", "")
        except Exception as e:
            print(f"settling failed: {e}")
    done = [t for t in state["tips"] if t["date"] == yday and t.get("won") in (True, False)]
    return (sum(t["won"] for t in done), len(done)) if done else None


def render(tip, record, handle, base):
    pal = random.choice([((15, 23, 42), (30, 64, 120)), ((10, 40, 30), (20, 110, 70)),
                         ((40, 10, 60), (110, 30, 120))])
    img = _gradient(*pal)
    d = ImageDraw.Draw(img)
    gold = (255, 205, 60)
    _pill(d, "TIP DANA", (W / 2, 110), gold, (20, 20, 20))
    d.text((W / 2, 190), f"{tip['league'].upper()} · {tip['kickoff']}", font=_font(FONT_BODY, 36, 700),
           fill=(200, 210, 230), anchor="mm")
    font, lines, lh = _fit(d, f"{tip['home']}\nvs\n{tip['away']}".upper(), FONT_HEAVY, W - 140,
                           330, 84, 44, spacing=1.1)
    y = 250
    for line in lines:
        d.text((W / 2, y), line, font=font, fill=(255, 255, 255), anchor="ma")
        y += lh
    y += 30
    d.rounded_rectangle([W / 2 - 300, y, W / 2 + 300, y + 150], 36, fill=gold)
    tfont, tl, _ = _fit(d, tip["tip"].upper(), FONT_HEAVY, 540, 90, 90, 40)
    d.text((W / 2, y + 52), tl[0], font=tfont, fill=(20, 20, 20), anchor="mm")
    d.text((W / 2, y + 118), tip.get("tip_name", "")[:34], font=_font(FONT_BODY, 30, 700),
           fill=(40, 40, 40), anchor="mm")
    y += 185
    stars = int(tip.get("confidence") or 3)
    label_font = _font(FONT_BODY, 36, 700)
    lw = d.textlength("Sigurnost:", font=label_font)
    x = W / 2 - (lw + 20 + 5 * 44) / 2
    d.text((x, y), "Sigurnost:", font=label_font, fill=gold, anchor="lm")
    x += lw + 20
    for i in range(5):  # 5 dots, filled = confidence
        box = [x + i * 44, y - 15, x + i * 44 + 30, y + 15]
        d.ellipse(box, fill=gold if i < stars else None, outline=gold, width=4)
    y += 50
    for reason in (tip.get("reasons") or [])[:3]:
        f2, l2, lh2 = _fit(d, "• " + reason, FONT_BODY, W - 180, 130, 38, 28, weight=600, spacing=1.25)
        for line in l2:
            d.text((90, y), line, font=f2, fill=(235, 240, 250))
            y += lh2
        y += 14
    if record:
        d.text((W / 2, H - 165), f"Juče: {record[0]}/{record[1]} pogođeno",
               font=_font(FONT_BODY, 36, 800), fill=gold, anchor="mm")
    d.text((W / 2, H - 110), DISCLAIMER, font=_font(FONT_BODY, 30, 700), fill=(200, 210, 230), anchor="mm")
    d.text((W / 2, H - 60), handle, font=_font(FONT_BODY, 32, 700), fill=(255, 255, 255), anchor="mm")
    path = f"{base}.jpg"
    img.save(path, "JPEG", quality=93)
    return path


def make_and_post(profile, acct, cfg):
    b = cfg.get("betting", {})
    tz = ZoneInfo(cfg["posting"].get("timezone", "UTC"))
    now = datetime.now(tz)
    today = now.strftime("%Y-%m-%d")
    state = load_state()
    used = [t for t in state["tips"] if t["date"] == today]
    record = settle_yesterday(cfg, state, tz) if not used else None
    days = ["ponedeljak", "utorak", "sreda", "četvrtak", "petak", "subota", "nedelja"]
    earliest = (now + timedelta(minutes=60)).strftime("%H:%M")
    from . import fixtures
    try:
        todays = [m for m in fixtures.matches(now.date(), tz)
                  if m["ko"] >= now + timedelta(minutes=60) and not m["finished"]
                  and f"{m['home']} - {m['away']}" not in {f"{t['home']} - {t['away']}" for t in used}]
    except Exception as e:
        print(f"[{profile}] fixtures failed: {e}")
        todays = None
    if todays == []:
        print(f"[{profile}] no matches left today in the tracked leagues; skipping")
        return True
    rule = (LIST_RULE.format(earliest=earliest, fixtures=fixtures.listing(todays[:40])) if todays
            else FIXTURE_RULE.format(earliest=earliest))
    prompt = TIP_PROMPT.format(
        today=today, weekday=days[now.weekday()], now=now.strftime("%H:%M"), earliest=earliest, fixture_rule=rule,
        used="\n".join(f"- {t['home']} - {t['away']}" for t in used) or "- (nema)")
    print(f"[{profile}] {len(todays or [])} real matches from the schedule")
    tip = _claude(cfg, prompt, searches=0 if todays else 8)
    print(f"[{profile}] tip: {json.dumps(tip, ensure_ascii=False)[:500]}")
    if tip.get("skip"):
        print(f"[{profile}] no safe enough tip right now; skipping this slot")
        return True
    WORK.mkdir(exist_ok=True)
    img = render(tip, record, b.get("handle", ""), str(WORK / f"tip_{int(time.time())}"))
    lines = [f"⚽ {tip['home']} - {tip['away']} ({tip['league']}, {tip['kickoff']})",
             f"🎯 Tip: {tip['tip']} ({tip.get('tip_name', '')})", "", tip.get("caption", "")]
    if record:
        lines += ["", f"📊 Juče: {record[0]}/{record[1]} pogođenih tipova"]
    lines += ["", f"🔞 {DISCLAIMER}. Kladi se samo onoliko koliko možeš da izgubiš.",
              "", b.get("hashtags", "")]
    caption = "\n".join(lines).strip()
    data = [("user", acct.get("upload_user", profile)), ("instagram_title", caption[:2200]),
            ("title", caption[:2200]),
            ("first_comment", "Koji je vaš tip za ovu utakmicu? 👇")]
    data += [("platform[]", p) for p in acct["platforms"]]
    from . import direct
    rest, done = direct.try_instagram(cfg, profile, list(acct["platforms"]), photos=[img], caption=caption[:2200],
                                      comment="Koji je vaš tip za ovu utakmicu? 👇")
    data = [d for d in data if d[0] != "platform[]"] + [("platform[]", p) for p in rest]
    if not rest:
        r = direct.Resp({"instagram": done["instagram"].get("link") or ""})
    else:
        with open(img, "rb") as f:
            r = requests.post("https://api.upload-post.com/api/upload_photos",
                              headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                                       "Idempotency-Key": str(uuid.uuid4())},
                              data=data, files=[("photos[]", (os.path.basename(img), f, "image/jpeg"))],
                              timeout=300)
    print(f"[{profile}] post:", r.status_code, r.text[:400])
    if r.status_code >= 300:
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
        return False
    if b.get("story", True):
        try:
            story = story_version(img, img + "_story.jpg")
            rest_s, _ = direct.try_instagram(cfg, profile, ["instagram"], photos=[story], story=True)
            if rest_s:
                with open(story, "rb") as f:
                    requests.post("https://api.upload-post.com/api/upload_photos",
                                  headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}"},
                                  data=[("user", acct.get("upload_user", profile)), ("media_type", "STORIES"),
                                        ("platform[]", "instagram")],
                                  files=[("photos[]", ("story.jpg", f, "image/jpeg"))], timeout=300)
        except Exception as e:
            print(f"story failed: {e}")
    state["tips"].append(dict(tip, id=str(int(time.time())), date=today, direct=done or None))
    state["tips"] = state["tips"][-300:]
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    return True


def main():
    from .common import load_config
    from .post import profiles
    cfg = load_config()
    name = next(k for k, v in profiles(cfg).items() if v["kind"] == "betting")
    if not make_and_post(name, profiles(cfg)[name], cfg):
        raise SystemExit("tip not posted")


if __name__ == "__main__":
    main()
