"""Chat stories: an invented group chat plays out on screen, message by message (kind: chat).

The AI writes the chat (free, llm.py), every character gets an own free voice (edge-tts, other
pitch per person), the hook is read by Orus, and the phone screen is our own design (no app logos).
No pictures are needed, so it costs nothing of the Cloudflare picture allowance.

`series` is not used; a slot only needs `kind: chat` and `language: sr | en`.
Test without posting: workflow "Test a new format" with slot chat_sr or chat_en.
"""
import asyncio
import os
import random
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import voice
from .common import run

W, H, FPS = 1080, 1920, 30
PX0, PY0, PX1, PY1 = 50, 370, 1030, 1500      # the phone panel (below it: TikTok's own caption and buttons)
HEAD = 130                                    # its header
EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50]")
JUNK = re.compile("[\uFE0F\u200D\U0001F3FB-\U0001F3FF\U0001F1E6-\U0001F1FF]")
ME = {"sr": "Ja", "en": "Me"}

THEMES = [   # wallpaper, panel, header, their bubble, my bubble, text, my text, muted
    dict(bg=((46, 26, 84), (14, 12, 30)), panel=(24, 22, 38), head=(38, 34, 62), other=(52, 48, 78),
         mine=(124, 92, 255), text=(245, 244, 250), mytext=(255, 255, 255), muted=(160, 156, 185)),
    dict(bg=((10, 78, 84), (6, 22, 30)), panel=(236, 242, 243), head=(18, 110, 118), other=(255, 255, 255),
         mine=(188, 236, 222), text=(24, 32, 36), mytext=(16, 44, 40), muted=(110, 124, 128)),
    dict(bg=((120, 40, 30), (30, 12, 16)), panel=(250, 243, 236), head=(196, 78, 52), other=(255, 255, 255),
         mine=(255, 214, 178), text=(44, 28, 22), mytext=(62, 32, 16), muted=(142, 122, 110)),
]
PEOPLE = [(255, 120, 120), (80, 170, 255), (255, 176, 60), (80, 205, 140), (214, 120, 255), (255, 110, 190)]

VOICES = {"sr": {"m": ["sr-RS-NicholasNeural"], "f": ["sr-RS-SophieNeural"]},
          "en": {"m": ["en-US-AndrewNeural", "en-US-BrianNeural", "en-US-ChristopherNeural"],
                 "f": ["en-US-AvaNeural", "en-US-EmmaNeural", "en-US-JennyNeural"]}}
PITCH = ["+0Hz", "-18Hz", "+22Hz", "-30Hz", "+36Hz"]

SETTINGS = {
    "sr": ["porodična grupa pred slavu", "svekrva i snajka", "komšije iz iste zgrade (grupa ulaza)",
           "momci iz kraja planiraju more", "rodbina iz Beča dolazi za praznike", "baba dobila prvi pametni telefon",
           "ćale prodaje stari auto preko oglasa", "školski drugari posle 10 godina", "svadba i spisak gostiju",
           "sin krije od roditelja da je pao ispit", "kolege i gazda koji je greškom u grupi",
           "devojka prvi put dolazi na ručak", "majstor koji 'dolazi za pola sata'", "podela računa posle kafane",
           "tetka koja sve zna o svima", "cimeri i nestali ajvar"],
    "en": ["petty revenge on a roommate who steals food", "a landlord who picked the wrong tenant",
           "a group project where one person did nothing", "the boss accidentally added to the employee chat",
           "a wedding guest list war", "a neighbor and a parking spot", "someone texts the wrong number and commits to it",
           "a family reunion money request", "a cheating boyfriend exposed by a shared account",
           "a coworker who takes credit for everything", "a scammer who meets someone with free time",
           "an HOA that goes too far", "the ex who wants a hoodie back", "a best friend's suspicious birthday surprise",
           "siblings splitting the bill for mom's gift"]}

PROMPT = {
    "sr": """Pišeš IZMIŠLJEN dopis (čet) za kratak video od 45 sekundi. Publika: Balkan. Situacija: {setting}.
Prvo u sebi smisli 5 ideja i izaberi onu sa NAJBOLJIM obrtom, pa napiši samo nju.

Pravila:
- 11 do 14 poruka, svaka najviše 80 znakova, ukupno 85-125 reči. Srpski, LATINICOM, gramatički ispravno,
  onako kako ljudi stvarno pišu poruke (kratko, prirodno).
- 2 do 4 osobe sa opštim imenima (Mama, Ćale, Baba, Tetka Rada, Komšija Mile...). Jedna osoba je "Ja".
- Prva poruka odmah otvara problem. Napetost raste, svaka poruka dodaje nešto novo (bez praznog "dobro", "ok").
- Najviše jednom sme da stoji prelaz vremena: {{"who": "*", "text": "2 sata kasnije"}}.
- Poslednja poruka je obrt ili poenta: kratka, jasna i smešna i nekome ko prvi put gleda.
- Najviše 3 emojija ukupno. Bez psovki, politike, rata, vere, nacija i stvarnih poznatih ljudi ili firmi.
- Već korišćeno, ne ponavljaj: {used}

Vrati SAMO JSON:
{{"title": "udica na ekranu, max 8 reči, budi radoznalost, ne odaje kraj",
  "group": "ime grupe ili osobe, max 22 znaka",
  "people": [{{"name": "Mama", "sex": "f"}}, {{"name": "Ja", "sex": "m"}}],
  "chat": [{{"who": "Mama", "text": "..."}}],
  "caption": "1 rečenica + pitanje za komentare", "hashtags": "5 tagova", "topic": "tema u 4 reči"}}""",
    "en": """You write a FICTIONAL text-message story for a 45-second video (US audience). Situation: {setting}.
First think of 5 ideas silently, pick the one with the BEST twist, and write only that one.

Rules:
- 11 to 14 messages, each max 85 characters, 90-130 words in total. Text like real people do: short, natural.
- 2 to 4 people with ordinary first names or roles (Mom, Landlord, Jake...). One person is "Me".
- The first message opens the conflict immediately. Every message adds something new (no empty "ok").
- At most one time jump: {{"who": "*", "text": "2 hours later"}}.
- The last message is the twist or payoff: short, clear and satisfying for a first-time viewer.
- Max 3 emojis in total. No swearing, politics, religion, violence, sex, real celebrities or brands.
- Already used, don't repeat: {used}

Return ONLY JSON:
{{"title": "on-screen hook, max 8 words, makes people curious, doesn't reveal the ending",
  "group": "chat name, max 22 characters",
  "people": [{{"name": "Landlord", "sex": "m"}}, {{"name": "Me", "sex": "f"}}],
  "chat": [{{"who": "Landlord", "text": "..."}}],
  "caption": "1 sentence + a question for the comments", "hashtags": "5 hashtags", "topic": "topic in 4 words"}}""",
}

CHECK = {
    "sr": """Ti si urednik. Ovo je čet za kratak video: {chat}
Oceni strogo: da li je kraj jasan i smešan nekome ko prvi put gleda, da li je sve logično, i da li je srpski
ispravan (padeži, prirodan govor)? Popravi tekst poruka gde treba (isti broj poruka, iste osobe, isti redosled).
Vrati SAMO JSON: {{"score": 1-10, "why": "kratko", "texts": ["tekst poruke 1", "tekst poruke 2", "..."]}}""",
    "en": """You are the editor. This is a text-message story for a short video: {chat}
Judge strictly: is the ending clear and satisfying for a first-time viewer, and does everything make sense?
Improve the message texts where needed (same number of messages, same people, same order).
Return ONLY JSON: {{"score": 1-10, "why": "short", "texts": ["message 1", "message 2", "..."]}}""",
}


# ── script ─────────────────────────────────────────────────────────────

def usable(s, lang):
    """The chat as clean messages, or None when the AI broke the rules."""
    chat = [{"who": str(m.get("who", "")).strip(), "text": str(m.get("text", "")).strip()}
            for m in s.get("chat") or [] if isinstance(m, dict) and str(m.get("text", "")).strip()]
    names = {m["who"] for m in chat if m["who"] != "*"}
    if not 8 <= len(chat) <= 17 or not 2 <= len(names) <= 5 or not s.get("title"):
        return None
    if ME[lang] not in names or chat[-1]["who"] == "*" or max(len(m["text"]) for m in chat) > 130:
        return None
    return chat


def script(cfg, lang, used, setting):
    import json
    from .formats import ask
    best = None
    for _ in range(3):
        s = ask(cfg, PROMPT[lang].format(setting=setting, used="; ".join(used[-40:]) or "-"))
        chat = usable(s, lang)
        if not chat:
            print("[chat] script broke the rules, again")
            continue
        c = ask(cfg, CHECK[lang].format(chat=json.dumps(chat, ensure_ascii=False)))
        texts = c.get("texts") or []
        if len(texts) == len(chat) and all(isinstance(t, str) and 0 < len(t.strip()) <= 130 for t in texts):
            chat = [dict(m, text=t.strip()) for m, t in zip(chat, texts)]
        try:
            score = float(c.get("score", 0))
        except (TypeError, ValueError):
            score = 0
        print(f"[chat] score {score}: {c.get('why')}")
        s["chat"] = chat
        if best is None or score > best[0]:
            best = (score, s)
        if score >= 8:
            break
    if not best or best[0] < 6:
        raise RuntimeError("no chat story was good enough")
    return best[1]


# ── voices ─────────────────────────────────────────────────────────────

def cast(people, names, lang):
    """name -> (voice, pitch): everybody sounds different."""
    sex = {str(p.get("name", "")): ("f" if str(p.get("sex", "m")).lower().startswith("f") else "m")
           for p in people or [] if isinstance(p, dict)}
    count, out = {"m": 0, "f": 0}, {}
    for n in names:
        s = sex.get(n, "m")
        pool = VOICES[lang][s]
        i = count[s]
        out[n] = (pool[i % len(pool)], PITCH[(i // len(pool)) % len(PITCH)])
        count[s] += 1
    return out


def speak(text, voice_name, pitch, out):
    import edge_tts
    spoken = re.sub(r"\s+", " ", JUNK.sub("", EMOJI.sub("", text))).strip()
    if not re.search(r"\w", spoken):
        return None
    for attempt in range(3):
        try:
            asyncio.run(edge_tts.Communicate(spoken, voice_name, rate="+12%", pitch=pitch).save(str(out)))
            return out
        except Exception as e:
            if attempt == 2:
                raise RuntimeError(f"voice failed: {e}")


# ── drawing ────────────────────────────────────────────────────────────

_emoji = {}


def emoji_img(ch, size):
    if (ch, size) not in _emoji:
        im = None
        if os.path.exists(EMOJI_FONT):
            im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((0, 0), ch, font=ImageFont.truetype(EMOJI_FONT, 109), embedded_color=True)
            im = im.resize((int(size * 136 / 128), size), Image.LANCZOS) if im.getbbox() else None
        _emoji[ch, size] = im
    return _emoji[ch, size]


def runs(text):
    """Split into normal text and single emojis."""
    return [p for p in re.split(f"({EMOJI.pattern})", JUNK.sub("", text)) if p]


def width(d, text, f):
    size = int(f.size * 1.1)
    total = 0
    for p in runs(text):
        if EMOJI.fullmatch(p):
            im = emoji_img(p, size)
            total += im.width + 4 if im else 0
        else:
            total += d.textlength(p, font=f)
    return total


def write(img, d, xy, text, f, fill):
    x, y = xy
    size = int(f.size * 1.1)
    for p in runs(text):
        if EMOJI.fullmatch(p):
            im = emoji_img(p, size)
            if im:
                img.paste(im, (int(x), int(y + f.size * 0.08)), im)
                x += im.width + 4
        else:
            d.text((x, y), p, font=f, fill=fill)
            x += d.textlength(p, font=f)


def lines_of(d, text, f, limit):
    out, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if cur and width(d, t, f) > limit:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + [cur]


class Screen:
    """Draws the phone; add() puts a message under the others, frame() returns what is visible."""

    def __init__(self, title, group, names, lang, handle, theme):
        from .formats import FONT_BODY, FONT_HEAVY, fitted, font
        self.t, self.lang = theme, lang
        self.f, self.small, self.name_f = font(FONT_BODY, 45), font(FONT_BODY, 32), font(FONT_HEAVY, 32)
        self.avatar_f = font(FONT_HEAVY, 36)
        self.color = {n: PEOPLE[i % len(PEOPLE)] for i, n in enumerate(n for n in names if n != ME[lang])}
        self.view = PY1 - PY0 - HEAD
        self.paper = Image.new("RGB", (PX1 - PX0, 6000), theme["panel"])
        self.d = ImageDraw.Draw(self.paper)
        self.y, self.last = 26, None

        base = Image.new("RGB", (1, H))
        a, b = theme["bg"]
        base.putdata([tuple(int(a[i] + (b[i] - a[i]) * y / H) for i in range(3)) for y in range(H)])
        base = base.resize((W, H))
        d = ImageDraw.Draw(base)
        tf, tl = fitted(d, EMOJI.sub("", JUNK.sub("", title)).strip().upper(), FONT_HEAVY, W - 190, 2, 66, 40)
        lh = int(tf.size * 1.25)
        y = 340 - len(tl) * lh
        for ln in tl:                                   # white hook boxes, like our clips
            w = d.textlength(ln, font=tf)
            d.rounded_rectangle(((W - w) / 2 - 26, y, (W + w) / 2 + 26, y + lh), radius=10, fill=(255, 255, 255))
            d.text((W / 2, y + lh / 2), ln, font=tf, fill=(15, 15, 18), anchor="mm")
            y += lh - 1
        d.rounded_rectangle((PX0, PY0, PX1, PY1), radius=44, fill=theme["panel"])
        d.rounded_rectangle((PX0, PY0, PX1, PY0 + HEAD), radius=44, fill=theme["head"])
        d.rectangle((PX0, PY0 + 60, PX1, PY0 + HEAD), fill=theme["head"])
        d.ellipse((PX0 + 30, PY0 + 22, PX0 + 116, PY0 + 108), fill=(255, 255, 255))
        g = EMOJI.sub("", JUNK.sub("", group)).strip() or "Chat"
        d.text((PX0 + 73, PY0 + 65), g[0].upper(), font=font(FONT_HEAVY, 46), fill=theme["head"], anchor="mm")
        gf, gl = fitted(d, g, FONT_HEAVY, 700, 1, 44, 30)
        d.text((PX0 + 142, PY0 + 48), gl[0], font=gf, fill=(255, 255, 255), anchor="lm")
        sub = ", ".join(names) if len(names) > 2 else "online"
        while d.textlength(sub, font=self.small) > 760:
            sub = sub[:-2].rstrip(" ,.") + "…"
        d.text((PX0 + 142, PY0 + 96), sub, font=self.small, fill=(225, 228, 236), anchor="lm")
        if handle:
            d.text((W / 2, PY1 + 44), handle, font=self.small, fill=(215, 215, 225), anchor="mm")
        self.base = base
        mask = Image.new("L", (PX1 - PX0, self.view), 0)        # keeps the rounded bottom corners
        ImageDraw.Draw(mask).rounded_rectangle((0, -80, PX1 - PX0 - 1, self.view - 1), radius=44, fill=255)
        self.mask = mask

    def _bubble(self, who, lines, w, typing=False):
        """Draw one bubble at self.y; returns the y under it."""
        d, t, pw = self.d, self.t, PX1 - PX0
        mine = who == ME[self.lang]
        y = self.y + (6 if who == self.last else 22)
        lh = 58
        show_name = not mine and who != self.last
        h = len(lines) * lh + 34 + (40 if show_name else 0)
        bw = w + 56
        x = pw - 96 - bw if mine else 112        # TikTok's buttons cover the right edge
        d.rounded_rectangle((x, y, x + bw, y + h), radius=32, fill=t["mine"] if mine else t["other"])
        ty = y + 15
        if not mine:
            c = self.color.get(who, PEOPLE[0])
            if show_name:
                d.ellipse((22, y, 96, y + 74), fill=c)
                d.text((59, y + 37), who[:1].upper(), font=self.avatar_f, fill=(255, 255, 255), anchor="mm")
                d.text((x + 28, ty + 2), who, font=self.name_f, fill=c)
                ty += 40
        if typing:
            for i in range(3):
                d.ellipse((x + 30 + i * 34, ty + 20, x + 50 + i * 34, ty + 40), fill=t["muted"])
        else:
            for ln in lines:
                write(self.paper, d, (x + 28, ty), ln, self.f, t["mytext"] if mine else t["text"])
                ty += lh
        return y + h

    def typing(self, who):
        """Show the three dots; returns the y the view must reach. Nothing is kept."""
        show_name = who != ME[self.lang] and who != self.last
        w = max(112, self.d.textlength(who, font=self.name_f) if show_name else 0)
        return self._bubble(who, [""], int(w), typing=True)

    def wipe(self):
        self.d.rectangle((0, self.y, PX1 - PX0, self.y + 900), fill=self.t["panel"])

    def add(self, who, text):
        self.wipe()
        d, pw = self.d, PX1 - PX0
        if who == "*":
            w = d.textlength(text, font=self.small)
            y = self.y + 30
            d.rounded_rectangle(((pw - w) / 2 - 28, y, (pw + w) / 2 + 28, y + 56), radius=28, fill=self.t["other"])
            d.text((pw / 2, y + 28), text, font=self.small, fill=self.t["muted"], anchor="mm")
            self.y, self.last = y + 64, None
            return self.y
        ls = lines_of(d, text, self.f, 640)
        show_name = who != ME[self.lang] and who != self.last
        w = max([width(d, l, self.f) for l in ls] + [d.textlength(who, font=self.name_f) if show_name else 0])
        self.y = self._bubble(who, ls, int(w))
        self.last = who
        return self.y

    def frame(self, scroll):
        img = self.base.copy()
        part = self.paper.crop((0, int(scroll), PX1 - PX0, int(scroll) + self.view))
        img.paste(part, (PX0, PY0 + HEAD), self.mask)
        return img.tobytes()


# ── video ──────────────────────────────────────────────────────────────

def pops(folder):
    """Two short soft message sounds (theirs, mine)."""
    out = {}
    for name, f1, f2 in (("other", 620, 930), ("mine", 880, 1180)):
        p = folder / f"pop_{name}.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f={f1}:d=0.06", "-f", "lavfi", "-i",
             f"sine=f={f2}:d=0.09", "-filter_complex",
             "[0:a][1:a]concat=n=2:v=0:a=1,afade=t=out:st=0.06:d=0.09,volume=0.5[a]", "-map", "[a]",
             "-ar", "48000", str(p)], timeout=60)
        out[name] = p
    return out


def build(screen, chat, hook_audio, voices, folder):
    """voices: per message an audio file or None. Draws the frames and mixes the sound."""
    pop = pops(folder)
    sounds, silent = [], folder / "silent.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                            "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    n, scroll = 0, 0.0

    def hold(seconds, target_y):
        """Show the screen for `seconds`, gliding to keep target_y in view."""
        nonlocal n, scroll
        goal = max(0, target_y + 30 - screen.view)
        still = None
        for _ in range(max(1, round(seconds * FPS))):
            if abs(goal - scroll) > 0.6:
                scroll += (goal - scroll) * 0.28
                still = None
            else:
                scroll = goal
            if still is None:
                still = screen.frame(scroll)
            enc.stdin.write(still)
            n += 1

    try:
        # the first message is on screen from frame 1 (no empty opening) while the hook is read
        y = screen.add(chat[0]["who"], chat[0]["text"])
        sounds.append((0.0, pop["other"]))
        if hook_audio:
            sounds.append((0.1, hook_audio))
            hold(voice.duration(str(hook_audio)) + 0.25, y)
        for i, m in enumerate(chat):
            mine = m["who"] in ME.values()
            if i:
                if m["who"] != "*":
                    ty = screen.typing(m["who"])
                    hold(0.28 if mine else 0.4, ty)
                if i == len(chat) - 1:
                    hold(0.45, ty)                       # a beat before the punchline
                y = screen.add(m["who"], m["text"])
                sounds.append((n / FPS, pop["mine" if mine else "other"]))
            a = voices[i]
            if a:
                sounds.append((n / FPS + 0.08, a))
                hold(voice.duration(str(a)) + 0.12, y)
            else:
                hold(1.3, y)
        hold(1.8, y)                                     # time to read the ending
    finally:
        enc.stdin.close()
        enc.wait(timeout=300)
    total = n / FPS
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(silent)]
    for _, p in sounds:
        cmd += ["-i", str(p)]
    mix = "".join(f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={int(at * 1000)}:all=1[s{i}];"
                  for i, (at, _) in enumerate(sounds))
    mix += "".join(f"[s{i}]" for i in range(len(sounds)))
    mix += f"amix=inputs={len(sounds)}:normalize=0:duration=longest,apad,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
    out = folder / "chat.mp4"
    run(cmd + ["-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "copy",
               "-c:a", "aac", "-b:a", "160k", str(out)], timeout=900)
    return out


def make(cfg, acct, folder, state):
    from .formats import VOICE_OF, say
    lang = acct.get("language", "sr")
    used = state.setdefault(f"chat_used_{lang}", [])
    recent = state.setdefault(f"chat_settings_{lang}", [])
    setting = random.choice([x for x in SETTINGS[lang] if x not in recent[-10:]])
    s = script(cfg, lang, used, setting)
    chat, title = s["chat"], s["title"].strip()
    names = list(dict.fromkeys(m["who"] for m in chat if m["who"] != "*"))
    who = cast(s.get("people"), names, lang)
    VOICE_OF[lang] = VOICES[lang]["m"][0]
    hook, _ = say(title, lang, folder, "hook")
    voices = [None if m["who"] == "*" else speak(m["text"], *who[m["who"]], folder / f"m{i}.mp3")
              for i, m in enumerate(chat)]
    screen = Screen(title, s.get("group") or names[0], names, lang, acct.get("handle", ""), random.choice(THEMES))
    out = build(screen, chat, hook, voices, Path(folder))
    used.append(s.get("topic") or title)
    recent.append(setting)
    del used[:-80], recent[:-20]
    note = "Izmišljena priča." if lang == "sr" else "Fictional story."
    tags = " ".join(re.findall(r"#\w+", str(s.get("hashtags", "")))[:5])
    return out, {"title": title, "hook": title, "topic": s.get("topic") or setting, "category": "23",
                 "caption": f"{s.get('caption', '')} {note}\n{tags}".strip(),
                 "comment": "Šta biste vi odgovorili? 👇" if lang == "sr" else "What would you have replied? 👇"}
