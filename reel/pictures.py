"""Real photos for each scene, from Wikimedia Commons, with the author and licence of every one.

A scene names its picture in "image":
    "image": {"file": "File:Ziggurat of ur.jpg", "focus": [0.5, 0.45], "mode": "fill"}
or lets the program search for one:
    "image": {"search": "Ziggurat of Ur"}
"file" is tried first, then "search". If nothing can be downloaded the scene still works with the
picture of the scene before it, so a missing photo never stops a video.
"""
import hashlib
import html
import json
import os
import re
import time

import requests

from . import project as P

API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks every program to say who it is
AGENT = {"User-Agent": "asl-alsalfa/2.0 (https://github.com/murtadaawad94-byte/asl-alsalfa; daily history videos)"}
BIG = 3840  # width asked for; the original is used when it is smaller


_last = [0.0]


def _get(url, **kw):
    """Polite: API calls at most about one a second, and a longer wait when Wikimedia says it is busy."""
    r = None
    gap = 1.0 if "/w/api.php" in url else 0.2
    for wait in (3, 10, 30, 0):
        time.sleep(max(0.0, gap - (time.time() - _last[0])))
        _last[0] = time.time()
        try:
            r = requests.get(url, headers=AGENT, timeout=90, **kw)
            if r.status_code == 200:
                return r
            print("    Wikimedia answered %s for %s" % (r.status_code, url.split("?")[0][-60:]))
            if r.status_code not in (429, 500, 502, 503, 504) or not wait:
                return r
            wait = min(max(wait, int(r.headers.get("Retry-After", "0") or 0)), 60)
        except requests.RequestException as e:
            print("    connection problem: %s" % type(e).__name__)
            if not wait:
                raise
        time.sleep(wait)
    return r


def _plain(value, most=70):
    text = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def _info(titles, width=BIG):
    """Size, address, author and licence of up to 20 files."""
    r = _get(API, params={"action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                          "titles": "|".join(titles), "prop": "imageinfo", "iiurlwidth": str(width),
                          "iiprop": "url|size|mime|extmetadata"})
    out = []
    for page in (r.json().get("query", {}).get("pages", []) if r.ok else []):
        ii = (page.get("imageinfo") or [None])[0]
        if not ii:
            continue
        meta = ii.get("extmetadata", {})
        out.append({
            "title": page["title"], "page": ii.get("descriptionurl", ""), "width": ii.get("width", 0),
            "height": ii.get("height", 0), "mime": ii.get("mime", ""), "url": ii.get("url", ""),
            "thumb": ii.get("thumburl", ""), "bytes": ii.get("size", 0),
            "author": _plain(meta.get("Artist", {}).get("value")) or _plain(meta.get("Credit", {}).get("value")) or "unknown",
            "license": _plain(meta.get("LicenseShortName", {}).get("value"), 40) or "see Commons",
        })
    return out


def _usable(f, small=1100):
    return f["mime"] in ("image/jpeg", "image/png", "image/tiff", "image/webp") and min(f["width"], f["height"]) >= small


def search(query, n=12):
    data = {}
    for wait in (8, 20, 45, 0):  # "Search is currently too busy" passes after a little while
        r = _get(API, params={"action": "query", "format": "json", "list": "search", "srnamespace": "6",
                              "srsearch": query + " filetype:bitmap", "srlimit": str(n)})
        data = r.json() if r.ok else {}
        if "error" not in data:
            break
        print("    search error: %s" % data["error"].get("info", "")[:120])
        time.sleep(wait)
    titles = [x["title"] for x in data.get("query", {}).get("search", [])]
    found = {f["title"]: f for f in (_info(titles) if titles else [])}
    return [found[t] for t in titles if t in found and _usable(found[t])]


def download(f, folder):
    """Saves the picture once; the same file is not downloaded twice."""
    os.makedirs(folder, exist_ok=True)
    name = hashlib.sha1(f["title"].encode()).hexdigest()[:12] + ".img"
    path = os.path.join(folder, name)
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path
    small_enough = f["mime"] in ("image/jpeg", "image/png") and f["bytes"] <= 30e6 and f["width"] <= BIG * 1.6
    for url in ([f["url"]] if small_enough else []) + [f["thumb"], f["url"]]:
        if not url:
            continue
        r = _get(url)
        if r.status_code == 200 and len(r.content) > 1000:
            with open(path, "wb") as out:
                out.write(r.content)
            return path
    return None


def credit(f):
    who = "" if "unknown" in f["author"].lower() else f["author"]
    lic = f["license"]
    return " · ".join(x for x in (who, lic, "Wikimedia Commons") if x)


def fetch(spec, folder):
    """Returns {"path", "credit", "title", "page"} for a scene's picture, or None."""
    if isinstance(spec, str):
        spec = {"file": spec} if spec.lower().startswith("file:") else {"search": spec}
    tried = []
    try:
        if spec.get("file"):
            title = spec["file"] if spec["file"].lower().startswith("file:") else "File:" + spec["file"]
            for f in _info([title]):
                tried.append(f["title"])
                path = download(f, folder)
                if path:
                    return {"path": path, "credit": credit(f), "title": f["title"], "page": f["page"]}
        if spec.get("search"):
            for f in search(spec["search"])[:4]:
                tried.append(f["title"])
                path = download(f, folder)
                if path:
                    print("    found by search: %s" % f["title"])
                    return {"path": path, "credit": credit(f), "title": f["title"], "page": f["page"]}
    except (requests.RequestException, ValueError, KeyError) as e:
        print("    picture problem: %s" % type(e).__name__)
    print("    no picture for %s (tried: %s)" % (json.dumps(spec, ensure_ascii=False), ", ".join(tried) or "nothing"))
    return None
