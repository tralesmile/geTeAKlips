"""Keeps data/vicevi.json (the joke bank for yugoslovenko's animated jokes) topped up.

Weekly: reads joke-of-the-day pages, the AI keeps only clean jokes that work as a short animated story
(no sex, vulgarity, insults to nations or religions, violence), retells each in Serbian latinica in its
own words with the same punchline, and adds the new ones to the bank.
Run: python -m clipper.jokes
"""
import html
import json
import re

import requests

from .common import ROOT, load_config, log_error

BANK = ROOT / "data" / "vicevi.json"
SOURCES = ["https://www.tportal.hr/funbox/clanak/vic-dana"]

PROMPT = """Ovo su vicevi sa jednog sajta. Izaberi do 10 koji su:
- čisti (bez seksa, vulgarnosti, psovki, vređanja naroda ili vera, nasilja nad ženama i decom),
- stvarno smešni i jasni kad se ispričaju za 20-30 sekundi,
- dobri kao kratak crtani film (likovi: Mujo, Haso, Fata, Perica, učiteljica, deda, baba, punica, doktor...).
Već imamo ove (ne ponavljaj iste šale): {have}
Svaki prepričaj na SRPSKOM, latinicom, svojim rečima, ali sa ISTOM poentom.
Vrati SAMO JSON: {{"jokes": [{{"id": "kratak-id-crtice", "cast": "likovi, zarezom", "joke": "vic"}}]}}

Vicevi:
{text}"""


def fetch(url):
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    text = html.unescape(re.sub(r"<[^>]+>", "\n", r.text))
    parts = [re.sub(r"\s+", " ", p).strip() for p in text.split("☺")[1:]]
    return [p[:600] for p in parts if 40 < len(p) < 900]


def main():
    cfg = load_config()
    bank = json.loads(BANK.read_text())
    have = {j["id"] for j in bank}
    found = []
    for url in SOURCES:
        try:
            found += fetch(url)
        except Exception as e:
            print(f"[jokes] {url}: {e}")
    if not found:
        print("[jokes] nothing fetched")
        return
    from .formats import ask
    try:
        res = ask(cfg, PROMPT.format(have="; ".join(j["joke"][:60] for j in bank),
                                     text="\n---\n".join(found[:40])))
    except Exception as e:
        log_error("jokes", f"could not refresh the joke bank: {e}")
        return
    added = 0
    for j in res.get("jokes", []):
        if j.get("id") and j.get("joke") and j["id"] not in have:
            bank.append({"id": j["id"], "cast": j.get("cast", ""), "joke": j["joke"]})
            have.add(j["id"])
            added += 1
    BANK.write_text(json.dumps(bank, ensure_ascii=False, indent=1))
    print(f"[jokes] added {added}, bank has {len(bank)}")


if __name__ == "__main__":
    main()
