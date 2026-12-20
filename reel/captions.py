"""Short captions that follow the voice. Arabic and Kurdish are joined and
ordered correctly by the subtitle engine (libass)."""
import re

from .audio import SR, pauses

BREAK = "،؛؟.!?,;:…"


def phrases(text, keywords=(), max_words=3, max_chars=19):
    """Splits into clauses at punctuation, and each clause into short phrases. Keywords stay in one piece."""
    for k in keywords:
        k = k.strip(BREAK + " ")
        if " " in k and len(k) <= max_chars + 4:
            text = text.replace(k, k.replace(" ", "\u00a0"))
    clauses, words = [], []
    for w in text.split(" "):
        words.append(w)
        if w and w[-1] in BREAK:
            clauses.append(words)
            words = []
    if words:
        clauses.append(words)
    out = []
    for c in clauses:
        rows, row = [], []
        for w in c:
            if row and (len(row) >= max_words or len(" ".join(row + [w])) > max_chars):
                rows.append(row)
                row = []
            row.append(w)
        rows.append(row)
        if len(rows) > 1 and len(rows[-1]) == 1 and len(rows[-2]) > 2:
            rows[-1].insert(0, rows[-2].pop())  # no lonely last word
        out.append([" ".join(r).replace("\u00a0", " ") for r in rows])
    return out


def spoken(p):
    """Roughly how long a phrase takes to say. A digit is a whole word when spoken."""
    return len(p) + 2 + 4 * len(re.findall(r"\d", p))


def match_pauses(guess, gaps, total):
    """Finds the pause that belongs to each clause end, keeping both in order."""
    best = {(-1, -1): (0.0, [])}  # (clause end, last used pause) -> (cost, choices)
    for i, g in enumerate(guess):
        step = {}
        for (_, used), (cost, picks) in best.items():
            options = [(used, None, 0.25 * total)]
            options += [(j, gaps[j], abs((gaps[j][0] + gaps[j][1]) / 2 - g) - 0.8 * min(gaps[j][1] - gaps[j][0], 0.5))
                        for j in range(used + 1, len(gaps))]
            for j, gap, extra in options:
                if (i, j) not in step or cost + extra < step[(i, j)][0]:
                    step[(i, j)] = (cost + extra, picks + [gap])
        best = step
    return min(best.values(), key=lambda v: v[0])[1]


def timing(scene, voice):
    """[(start, end, phrase)] for one scene. Clause ends are matched to real pauses in the voice."""
    total = len(voice) / SR
    clauses = phrases(scene["narration"], scene["keywords"])
    weight = [sum(map(spoken, c)) for c in clauses]
    guess = [total * sum(weight[:i + 1]) / sum(weight) for i in range(len(clauses) - 1)]
    found = match_pauses(guess, pauses(voice), total) + [(total, total)]
    out, t, i = [], 0.0, 0
    while i < len(clauses):
        j = next(k for k in range(i, len(found)) if found[k])  # clauses i..j share this stretch of voice
        group = [p for c in clauses[i:j + 1] for p in c]
        span, size = max(found[j][0] - t, 0.1), sum(map(spoken, group))
        for p in group:
            d = span * spoken(p) / size
            out.append([t, t + d, p])
            t += d
        out[-1][1] = t = found[j][1]
        i = j + 1
    return out


NUMBERS = {
    "en": "one two three four five six seven eight nine ten",
    "ar": "واحد اثنين ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة عشرة",
    "msa": "واحد اثنان ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة عشرة",
    "ku": "یەک دوو سێ چوار پێنج شەش حەوت هەشت نۆ دە",
}


def beats(scene, voice, lang="en"):
    """When each number is spoken, so that bars and counted objects appear on cue."""
    if scene["template"] == "count":
        words, found = NUMBERS.get(lang, NUMBERS["en"]).split()[:scene["count"]], []
        for a, b, p in timing(scene, voice):
            said = [w.strip(BREAK).lower() for w in p.split()]
            while len(found) < len(words) and (words[len(found)] in said or str(len(found) + 1) in said):
                w = words[len(found)] if words[len(found)] in said else str(len(found) + 1)
                found.append(a + (b - a) * said.index(w) / len(said))
        return found if len(found) == len(words) else None
    at = [a for a, _, p in timing(scene, voice) if re.search(r"\d", p)]
    return at if len(at) == len(scene.get("values") or []) else None


def stamp(t):
    t = max(t, 0)
    return "%d:%02d:%05.2f" % (t // 3600, t // 60 % 60, t % 60)


def clean(p):
    return re.sub(r"[،؛.,;:…]+$", "", p).replace("{", "(").replace("}", ")").replace("\\", "/")


def write_ass(path, scenes, accent, dark, brand=""):
    """scenes: [(scene, voice start, voice samples, scene start, scene end)]"""
    def color(h):
        h = h.lstrip("#")
        return "&H00%s%s%s" % (h[4:6], h[2:4], h[0:2])
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Say,Vazirmatn ExtraBold,126,&H00FFFFFF,&H00FFFFFF,%(dark)s,&H96000000,0,0,0,0,100,100,0,0,1,9,3,5,110,110,0,-1
Style: Key,Vazirmatn ExtraBold,140,&H0040CCFF,&H00FFFFFF,%(dark)s,&H96000000,0,0,0,0,100,100,0,0,1,9,3,5,110,110,0,-1
Style: Head,Vazirmatn ExtraBold,112,&H00FFFFFF,&H00FFFFFF,%(accent)s,&H00000000,0,0,0,0,100,100,0,0,3,26,0,5,100,100,0,-1
Style: Brand,Vazirmatn ExtraBold,70,&H00FFFFFF,&H00FFFFFF,%(dark)s,&H96000000,0,0,0,0,100,100,0,0,1,5,0,5,100,100,0,-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % dict(accent=color(accent), dark=color(dark))
    rows = []

    def line(a, b, style, effect, text):
        rows.append("Dialogue: 0,%s,%s,%s,,0,0,0,,{%s}%s" % (stamp(a), stamp(b), style, effect, text))

    if brand:
        line(0, scenes[-1][4], "Brand", r"\pos(540,140)", clean(brand))
    for scene, at, voice, start, end in scenes:
        items = timing(scene, voice)
        for i, (a, b, p) in enumerate(items):
            b = items[i + 1][0] if i + 1 < len(items) else min(b + 0.3, end - at)
            hot = any(k and k.strip(BREAK) in p for k in scene["keywords"]) or bool(re.search(r"\d", p))
            line(at + a, at + b, "Key" if hot else "Say",
                 r"\pos(540,1450)\fscx72\fscy72\t(0,90,\fscx106\fscy106)\t(90,160,\fscx100\fscy100)", clean(p))
        if scene["headline"]:
            line(start + 0.12, end - 0.1, "Head", r"\fad(120,120)\move(540,200,540,265,0,180)", clean(scene["headline"]).replace("\u064b", ""))  # this mark breaks the coloured box
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(rows) + "\n")
