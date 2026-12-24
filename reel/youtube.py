"""Uploads a finished video to YouTube with the official YouTube Data API.

The keys are read from the environment (on GitHub: Settings > Secrets and variables > Actions):
    YT_CLIENT_ID, YT_CLIENT_SECRET   the OAuth client ("Desktop app") from console.cloud.google.com
    YT_REFRESH_TOKEN                 made once on your computer with:  python auto.py youtube-login
Optional: YT_PRIVACY (public, unlisted or private; public if not set).
"""
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
import webbrowser

import requests

from . import project as P

KEYS = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
EDUCATION = "27"  # YouTube's category id for Education
EXPIRED = ("YouTube refused the refresh token: it was cancelled or it expired. If your Google Cloud app is still in "
           "'Testing', Google ends its tokens after 7 days: open Google Auth Platform > Audience and press 'Publish app'. "
           "Then run 'python auto.py youtube-login' on your computer and replace YT_REFRESH_TOKEN on GitHub.")


def ready():
    return all(os.environ.get(k, "").strip() for k in KEYS)


def secret(value):
    """Keeps a token out of the GitHub log."""
    if os.environ.get("GITHUB_ACTIONS") and value:
        print("::add-mask::" + value)
    return value


def access_token():
    r = requests.post(TOKEN_URL, timeout=60, data={
        "client_id": os.environ["YT_CLIENT_ID"].strip(), "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["YT_REFRESH_TOKEN"].strip(), "grant_type": "refresh_token"})
    data = r.json() if r.content else {}
    if data.get("error") == "invalid_grant":
        raise P.Problem(EXPIRED)
    if data.get("error") == "invalid_client":
        raise P.Problem("Google does not know this OAuth client: check YT_CLIENT_ID and YT_CLIENT_SECRET.")
    if not r.ok or "access_token" not in data:
        raise P.Problem("Google gave no YouTube access (%s): %s" % (r.status_code, data.get("error_description") or data.get("error") or "no details"))
    return secret(data["access_token"])


def why(r):
    """The reason YouTube gives, without anything that could hold a token."""
    try:
        e = r.json().get("error", {})
        reasons = ", ".join(x.get("reason", "") for x in e.get("errors", []) if x.get("reason"))
        return "%s %s%s" % (r.status_code, e.get("message", ""), " (%s)" % reasons if reasons else "")
    except ValueError:
        return "%s %s" % (r.status_code, " ".join(r.text.split())[:200])


def details(text, title, generated_voice):
    """Title, description and tags for YouTube, from the post text of the episode."""
    tags = re.findall(r"#([^\s#]+)", text)
    words = [t.replace("_", " ") for t in tags]
    name = (title or text.split("\n")[0]).strip()
    title = (name + " | أصل السالفة")[:100]
    description = text.replace("<", "").replace(">", "")
    if generated_voice:
        description += "\n\n🎙️ التعليق الصوتي مولّد رقمياً."
    return {
        "snippet": {"title": title.replace("<", "").replace(">", ""), "description": description[:5000],
                    "tags": [t for t in words if len(t) > 1][:15], "categoryId": EDUCATION,
                    "defaultLanguage": "ar", "defaultAudioLanguage": "ar"},
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "").strip() or "public", "selfDeclaredMadeForKids": False,
                   "embeddable": True, "license": "youtube", "containsSyntheticMedia": bool(generated_voice)},
    }


def upload(video, text, title="", generated_voice=False):
    """Uploads with YouTube's resumable protocol, so a broken connection continues where it stopped."""
    token = access_token()
    size = os.path.getsize(video)
    r = requests.post(UPLOAD, timeout=120, params={"uploadType": "resumable", "part": "snippet,status"},
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8",
                               "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
                      data=json.dumps(details(text, title, generated_voice)).encode("utf-8"))
    if r.status_code in (401, 403):
        raise P.Problem("YouTube said no to the upload: %s" % why(r))
    if not r.ok or not r.headers.get("Location"):
        raise P.Problem("YouTube did not start the upload: %s" % why(r))
    session, sent, tries = r.headers["Location"], 0, 0
    while True:
        try:
            with open(video, "rb") as f:
                f.seek(sent)
                headers = {"Authorization": "Bearer " + token, "Content-Type": "video/mp4"}
                if sent:
                    headers["Content-Range"] = "bytes %d-%d/%d" % (sent, size - 1, size)
                r = requests.put(session, data=f, headers=headers, timeout=900)
            if r.status_code in (200, 201):
                break
            if r.status_code not in (308, 500, 502, 503, 504):
                raise P.Problem("YouTube stopped the upload: %s" % why(r))
        except requests.RequestException as e:
            print("  youtube: the connection broke (%s), continuing" % type(e).__name__)
        tries += 1
        if tries > 5:
            raise P.Problem("YouTube upload did not finish after 5 tries.")
        time.sleep(min(2 ** tries, 30))
        sent = progress(session, token, size)
    data = r.json()
    state = data.get("status", {})
    if state.get("uploadStatus") in ("failed", "rejected"):
        raise P.Problem("YouTube did not accept the video: %s" % (state.get("failureReason") or state.get("rejectionReason")))
    return data.get("id")


def progress(session, token, size):
    """How many bytes YouTube already has."""
    r = requests.put(session, timeout=60, headers={"Authorization": "Bearer " + token, "Content-Range": "bytes */%d" % size})
    if r.status_code == 308:
        got = re.match(r"bytes=0-(\d+)", r.headers.get("Range", ""))
        return int(got.group(1)) + 1 if got else 0
    if r.status_code in (200, 201):
        return size
    raise P.Problem("YouTube lost the upload: %s" % why(r))


def check():
    """Looks at the YouTube keys without uploading anything."""
    if not ready():
        print("YouTube: not set up (no %s)" % " or ".join(k for k in KEYS if not os.environ.get(k, "").strip()))
        return False
    token = access_token()
    info = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"access_token": token}, timeout=60).json()
    if "youtube.upload" not in info.get("scope", "") and "auth/youtube " not in info.get("scope", "") + " ":
        raise P.Problem("The YouTube token cannot upload. Make a new one with: python auto.py youtube-login")
    r = requests.get(API + "/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": "Bearer " + token}, timeout=60)
    names = [c["snippet"]["title"] for c in r.json().get("items", [])] if r.ok else []
    print("YouTube: ready to upload to %s" % (", ".join(names) or "your channel (its name could not be read)"))
    return True


def login():
    """Run once on your own computer: signs in to Google in the browser and prints the refresh token."""
    P.load_env()
    cid = os.environ.get("YT_CLIENT_ID", "").strip() or input("YT_CLIENT_ID (Client ID): ").strip()
    csecret = os.environ.get("YT_CLIENT_SECRET", "").strip() or input("YT_CLIENT_SECRET (Client secret): ").strip()
    if not cid or not csecret:
        raise P.Problem("The Client ID and Client secret are both needed. See the README.")
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(16)
    got = {}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q or "error" in q:
                got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Done. You can close this tab and go back to the black window.</h2>".encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Answer)
    redirect = "http://127.0.0.1:%d" % server.server_port
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state, "code_challenge_method": "S256",
        "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()})
    print("\nYour browser opens now. Sign in with the Google account of the YouTube channel, pick the channel "
          "«أصل السالفة» if Google asks, and allow access.\nIf the browser does not open, copy this link into it:\n\n" + url + "\n")
    threading.Thread(target=lambda: webbrowser.open(url), daemon=True).start()
    while not got:
        server.handle_request()
    server.server_close()
    if got.get("state") != state or "code" not in got:
        raise P.Problem("Google did not give access: %s" % got.get("error", "the answer did not match"))
    r = requests.post(TOKEN_URL, timeout=60, data={"client_id": cid, "client_secret": csecret, "code": got["code"],
                                                   "code_verifier": verifier, "grant_type": "authorization_code",
                                                   "redirect_uri": redirect})
    data = r.json()
    if "refresh_token" not in data:
        raise P.Problem("Google gave no refresh token: %s" % (data.get("error_description") or data.get("error") or r.status_code))
    print("Done. On GitHub, open Settings > Secrets and variables > Actions > New repository secret.\n"
          "Name: YT_REFRESH_TOKEN\nSecret: the line below. Do not send it to anyone, and do not paste it in a chat.\n")
    print(data["refresh_token"])
    print("\nAlso save YT_CLIENT_ID and YT_CLIENT_SECRET there if you have not yet.")
