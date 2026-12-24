"""For Claude, when writing episodes: searches Wikimedia Commons and makes contact sheets of the results.

    python tools/find_pictures.py queries.json out/
queries.json: {"key": "search words", ...}. Each sheet shows up to 8 pictures with their number; out/found.json
lists their file names, sizes and licences, so the chosen ones can be written into an episode.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from reel import pictures as C  # noqa: E402
from reel import text as T  # noqa: E402


def thumb(f):
    from io import BytesIO
    img = C._get(f["thumb"])
    return Image.open(BytesIO(img.content)).convert("RGB")


def candidates(q):
    """"en:Article title" = the pictures in that Wikipedia article; "cat:Name" = a Commons category;
    a list = these exact files; anything else = a Commons search (often "too busy" from GitHub)."""
    if isinstance(q, list):
        titles = q
    elif q.startswith(("en:", "ar:")):
        r = C._get("https://%s.wikipedia.org/w/api.php" % q[:2], params={
            "action": "query", "format": "json", "formatversion": "2", "titles": q[3:], "redirects": "1",
            "prop": "images", "imlimit": "60"})
        pages = r.json().get("query", {}).get("pages", [])
        titles = [i["title"].replace("Fichier:", "File:").replace("ملف:", "File:") for p in pages for i in p.get("images", [])]
        titles = [t for t in titles if t.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"))]
    elif q.startswith("cat:"):
        r = C._get(C.API, params={"action": "query", "format": "json", "list": "categorymembers", "cmtype": "file",
                                  "cmtitle": "Category:" + q[4:], "cmlimit": "60"})
        titles = [m["title"] for m in r.json().get("query", {}).get("categorymembers", [])]
    else:
        return C.search(q, 16)
    out = []
    for i in range(0, len(titles), 20):
        out += C._info(titles[i:i + 20], 330)
    return out


def main(src, out):
    os.makedirs(out, exist_ok=True)
    queries = json.load(open(src, encoding="utf-8"))
    found = {}
    for key, q in queries.items():
        try:
            hits = [h for h in candidates(q) if C._usable(h, 700)]
            hits.sort(key=lambda h: -min(h["width"], h["height"]))
            hits = hits[:12]
        except Exception as e:  # a search that fails should not stop the others
            print(key, "failed", type(e).__name__)
            continue
        sheet = Image.new("RGB", (4 * 310, 3 * 360), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        rows = []
        for i, h in enumerate(hits):
            try:
                t = thumb(h)
            except Exception:
                continue
            t.thumbnail((300, 300))
            x, y = (i % 4) * 310 + 5, (i // 4) * 360 + 5
            sheet.paste(t, (x, y))
            d.rectangle((x, y, x + 44, y + 34), fill=(0, 0, 0))
            d.text((x + 8, y + 4), str(i), fill=(255, 220, 90), font=T.font("Bold", 26))
            d.text((x, y + 305), "%dx%d %s" % (h["width"], h["height"], h["license"][:18]), fill=(220, 220, 220), font=T.font("Regular", 18))
            rows.append({"n": i, "title": h["title"], "w": h["width"], "h": h["height"], "license": h["license"], "author": h["author"]})
        sheet.save(os.path.join(out, "%s.jpg" % key), quality=80)
        found[key] = {"query": q, "hits": rows}
        print(key, len(rows))
    json.dump(found, open(os.path.join(out, "found.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
