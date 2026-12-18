"""Football fixtures and results from ESPN's free public scoreboard (no key).

Used by the tips page when AI web search is unavailable (Gemini's free tier stopped allowing
Google Search grounding in Dec 2026): the AI gets the real list of today's matches with form,
records and odds, and yesterday's final scores, so it never has to search or guess.

Run `python -m clipper.fixtures` to print today's list.
"""
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

LEAGUES = {                         # ESPN code: name shown in the post
    "uefa.champions": "Liga šampiona", "uefa.europa": "Liga Evrope", "uefa.europa.conf": "Liga konferencije",
    "eng.1": "Premijer liga", "esp.1": "La Liga", "ita.1": "Serija A", "ger.1": "Bundesliga",
    "fra.1": "Liga 1", "ned.1": "Eredivizi", "por.1": "Liga Portugal", "tur.1": "Turska liga",
    "eng.2": "Čempionšip", "sco.1": "Škotska liga", "bel.1": "Belgijska liga", "srb.1": "Superliga Srbije",
    "eng.fa": "FA kup", "esp.copa_del_rey": "Kup kralja", "ita.coppa_italia": "Kup Italije", "ger.dfb_pokal": "DFB pokal",
}
URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{code}/scoreboard"


def _day(code, day):
    try:
        r = requests.get(URL.format(code=code), params={"dates": day.strftime("%Y%m%d")}, timeout=20)
        return r.json().get("events", []) if r.ok else []
    except (requests.RequestException, ValueError):
        return []


def matches(day, tz):
    """All matches on `day` (a date in tz) in the leagues above."""
    out = []
    for code, league in LEAGUES.items():
        # ESPN dates are US-based: ask for the day before too and keep what falls on `day` locally
        for ev in _day(code, day - timedelta(days=1)) + _day(code, day):
            try:
                ko = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(tz)
            except (KeyError, ValueError):
                continue
            if ko.date() != day:
                continue
            comp = (ev.get("competitions") or [{}])[0]
            teams = {c.get("homeAway"): c for c in comp.get("competitors", [])}
            home, away = teams.get("home", {}), teams.get("away", {})
            odds = (comp.get("odds") or [{}])[0] or {}     # ESPN sends [null] for matches without odds
            st = (ev.get("status") or {}).get("type", {})
            out.append({
                "id": ev.get("id"), "league": league, "kickoff": ko.strftime("%H:%M"), "ko": ko,
                "home": home.get("team", {}).get("displayName", "?"), "away": away.get("team", {}).get("displayName", "?"),
                "home_form": home.get("form", ""), "away_form": away.get("form", ""),
                "home_record": ((home.get("records") or [{}])[0]).get("summary", ""),
                "away_record": ((away.get("records") or [{}])[0]).get("summary", ""),
                "odds": odds.get("details", ""), "over_under": odds.get("overUnder", ""),
                "finished": bool(st.get("completed")), "status": st.get("description", ""),
                "score": f'{home.get("score", "")}:{away.get("score", "")}' if st.get("completed") else "",
            })
    seen, uniq = set(), []
    for m in sorted(out, key=lambda m: m["ko"]):
        if m["id"] not in seen:
            seen.add(m["id"])
            uniq.append(m)
    return uniq


def listing(ms):
    """Text list for the AI prompt."""
    lines = []
    for m in ms:
        extra = ", ".join(x for x in (
            f'forma domaćin {m["home_form"]}' if m["home_form"] else "", f'forma gost {m["away_form"]}' if m["away_form"] else "",
            f'učinak {m["home_record"]} / {m["away_record"]}' if m["home_record"] else "",
            f'kvote {m["odds"]}' if m["odds"] else "", f'O/U {m["over_under"]}' if m["over_under"] else "") if x)
        res = f' — KRAJ {m["score"]}' if m["finished"] else ""
        lines.append(f'- {m["kickoff"]} {m["league"]}: {m["home"]} - {m["away"]}{res}' + (f" ({extra})" if extra else ""))
    return "\n".join(lines)


if __name__ == "__main__":
    tz = ZoneInfo("Europe/Skopje")
    d = datetime.now(tz).date() + timedelta(days=int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    ms = matches(d, tz)
    print(f"{len(ms)} matches on {d}")
    print(listing(ms))
