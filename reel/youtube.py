"""Uploads a finished video to YouTube with the official YouTube Data API.

The keys are read from the environment (on GitHub: Settings > Secrets and variables > Actions):
    YT_CLIENT_ID, YT_CLIENT_SECRET   the OAuth client from console.cloud.google.com
and the permission to upload, in one of two ways:
    the "4. Connect YouTube" workflow, done from a phone: Google's device sign-in. It keeps the permission
        encrypted with YT_CLIENT_SECRET in a draft release that only the owner can see (YT_CONNECTION_FILE)
    or YT_REFRESH_TOKEN, made on a computer with:  python auto.py youtube-login
Optional: YT_PRIVACY (public, unlisted or private; public if not set).
Optional: YT_CHANNEL, the name of the YouTube channel to upload to (the channel's "name" in channel.json if not set).
    Nothing is uploaded to any other channel, so a sign-in with the wrong channel can never post there.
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
DEVICE_SCOPE = "https://www.googleapis.com/auth/youtube"  # the device sign-in allows only this one; it includes uploading
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
DEVICE_URL = "https://oauth2.googleapis.com/device/code"
TOKEN_URL = "https://oauth2.googleapis.com/token"
STORE_TAG, STORE_FILE = "youtube-connection", "youtube-connection.json"  # a draft release: hidden from the public
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
EDUCATION = "27"  # YouTube's category id for Education
EXPIRED = ("YouTube refused the saved permission: it was cancelled or it expired. If your Google Cloud app is still in "
           "'Testing', Google ends it after 7 days: open Google Auth Platform > Audience and press 'Publish app'. "
           "Then run Actions > 4. Connect YouTube again (or replace YT_REFRESH_TOKEN if you use the computer way).")
NOT_CONNECTED = ("YouTube is not connected yet. Follow the YouTube steps in the README (section يوتيوب): save YT_CLIENT_ID "
                 "and YT_CLIENT_SECRET, then run Actions > 4. Connect YouTube from your phone.")


def wanted_channel():
    """The channel that videos may go to: YT_CHANNEL, or the name of the channel in channels/asl/channel.json."""
    name = os.environ.get("YT_CHANNEL", "").strip()
    if not name:
        try:
            with open(os.path.join(P.ROOT, "channels", "asl", "channel.json"), encoding="utf-8-sig") as f:
                name = json.load(f).get("name", "")
        except (OSError, ValueError):
            name = ""
    return name.strip()


def _same(name):
    """A channel name without vowel marks, spaces, quotes or punctuation, and with one form of alef, ta marbuta and ya."""
    name = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", name or "")
    name = re.sub(r"[\W_]+", "", name).lower()
    return name.translate(str.maketrans("أإآٱةى", "ااااهي"))


def right_channel(names):
    """True if one of these YouTube channel names is the wanted channel (or no wanted channel is known)."""
    want = _same(wanted_channel())
    return not want or any(want in _same(n) for n in names if _same(n))


def channel_names(token):
    r = requests.get(API + "/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": "Bearer " + token}, timeout=60)
    return [c["snippet"]["title"] for c in r.json().get("items", [])] if r.ok else None


def wrong_channel():
    """Why the connected YouTube channel must not be used, in words; empty when it is the right one."""
    names = channel_names(access_token())
    if names is None:
        return ("a check of the channel: YouTube did not say which channel is connected, so nothing was uploaded "
                "(it is tried again with the next video)")
    if not right_channel(names):
        return ("the right channel: YouTube is connected to «%s», not «%s». Run Actions > 4. Connect YouTube again and "
                "choose «%s» at google.com/device" % ("، ".join(names) or "no channel", wanted_channel(), wanted_channel()))
    return ""


def connection_file():
    path = os.environ.get("YT_CONNECTION_FILE", "").strip()
    return path if path and os.path.exists(path) else ""


def missing():
    """What is still needed before YouTube can be used, in words. Empty when everything is there."""
    need = [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET") if not os.environ.get(k, "").strip()]
    if not os.environ.get("YT_REFRESH_TOKEN", "").strip() and not connection_file():
        need.append("the connection (Actions > 4. Connect YouTube)")
    return need


def ready():
    return not missing()


def _box():
    """The lock for the saved permission. Its key comes from YT_CLIENT_SECRET, which only GitHub's secrets hold."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"asl-alsalfa youtube connection v1",
               info=b"refresh token").derive(os.environ["YT_CLIENT_SECRET"].strip().encode())
    return AESGCM(key), os.environ["YT_CLIENT_ID"].strip().encode()


def seal(token, channel, path):
    box, client = _box()
    nonce = secrets.token_bytes(12)
    data = {"version": 1, "channel": channel, "saved": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
            "nonce": base64.b64encode(nonce).decode(), "data": base64.b64encode(box.encrypt(nonce, token.encode(), client)).decode()}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def unseal(path):
    from cryptography.exceptions import InvalidTag
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    box, client = _box()
    try:
        token = box.decrypt(base64.b64decode(data["nonce"]), base64.b64decode(data["data"]), client).decode()
    except (InvalidTag, KeyError, ValueError):
        raise P.Problem("The saved YouTube connection does not match YT_CLIENT_ID and YT_CLIENT_SECRET (were they changed?). "
                        "Run Actions > 4. Connect YouTube again.")
    return secret(token)


def refresh_token():
    """The phone connection wins: it is the newer way, and running it again is how a broken permission is replaced."""
    if connection_file():
        return unseal(connection_file())
    own = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if own:
        return own
    raise P.Problem(NOT_CONNECTED)


def secret(value):
    """Keeps a token out of the GitHub log."""
    if os.environ.get("GITHUB_ACTIONS") and value:
        print("::add-mask::" + value)
    return value


def access_token():
    r = requests.post(TOKEN_URL, timeout=60, data={
        "client_id": os.environ["YT_CLIENT_ID"].strip(), "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
        "refresh_token": refresh_token(), "grant_type": "refresh_token"})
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
    title = (name + " | " + (wanted_channel() or "ما وراء السالفة"))[:100]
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
    wanted = os.environ.get("YT_PRIVACY", "").strip() or "public"
    if state.get("privacyStatus") and state["privacyStatus"] != wanted:
        raise P.Problem("YouTube uploaded the video (id %s) but made it %s instead of %s. Open YouTube Studio to see why."
                        % (data.get("id"), state["privacyStatus"], wanted))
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
        print("YouTube: NOT CONNECTED. Missing: %s. See the README, section يوتيوب." % ", ".join(missing()))
        return False
    token = access_token()
    info = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"access_token": token}, timeout=60).json()
    if "youtube.upload" not in info.get("scope", "") and "auth/youtube " not in info.get("scope", "") + " ":
        raise P.Problem("The YouTube token cannot upload. Make a new one with: python auto.py youtube-login")
    names = channel_names(token) or []
    if names and not right_channel(names):
        raise P.Problem("YouTube is connected to «%s», not «%s», so nothing will be uploaded. Run Actions > 4. Connect "
                        "YouTube again and choose «%s» at google.com/device." % ("، ".join(names), wanted_channel(), wanted_channel()))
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
          "«" + wanted_channel() + "» if Google asks, and allow access.\nIf the browser does not open, copy this link into it:\n\n" + url + "\n")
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


def connect_start(state_path):
    """Step 1 of the phone sign-in: asks Google for a code and shows it. Nothing secret is shown."""
    P.load_env()
    cid, csecret = os.environ.get("YT_CLIENT_ID", "").strip(), os.environ.get("YT_CLIENT_SECRET", "").strip()
    if not cid or not csecret:
        raise P.Problem("Save YT_CLIENT_ID and YT_CLIENT_SECRET in GitHub first (README, section يوتيوب, steps 1 to 5).")
    r = requests.post(DEVICE_URL, timeout=60, data={"client_id": cid, "scope": DEVICE_SCOPE})
    data = r.json() if r.content else {}
    if data.get("error") == "invalid_client" or r.status_code == 401:
        raise P.Problem("Google does not accept this client here. In Google Cloud, Clients > Create client, the type must be "
                        "'TVs and Limited Input devices'. Put its Client ID and secret in YT_CLIENT_ID and YT_CLIENT_SECRET.")
    if not r.ok or "device_code" not in data:
        raise P.Problem("Google gave no sign-in code (%s): %s. Is YouTube Data API v3 enabled in the project?"
                        % (r.status_code, data.get("error_description") or data.get("error") or "no details"))
    secret(data["device_code"])
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    minutes = int(data.get("expires_in", 1800)) // 60
    lines = ["## Your YouTube code: `%s`" % data["user_code"], "",
             "1. On your phone open **%s**" % data["verification_url"],
             "2. Type the code **%s** exactly (capital letters and the dash)." % data["user_code"],
             "3. Choose the Google account of the channel, then the channel «%s» if it asks." % wanted_channel(),
             "4. If you see *Google hasn't verified this app*: press **Advanced**, then **Go to ...**. Press **Allow** / **Continue**.",
             "", "Do it within %d minutes. This run waits and finishes by itself with the name of the channel." % minutes]
    print("\n" + "=" * 50 + "\n  YOUR CODE: %s\n  open %s on your phone and type it\n" % (data["user_code"], data["verification_url"]) + "=" * 50 + "\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print("::notice title=Your YouTube code::%s at %s" % (data["user_code"], data["verification_url"]))


def connect_finish(state_path, out_path):
    """Step 2: waits until the owner has allowed access, then saves the permission, encrypted."""
    P.load_env()
    with open(state_path, encoding="utf-8") as f:
        start = json.load(f)
    secret(start["device_code"])
    cid, csecret = os.environ["YT_CLIENT_ID"].strip(), os.environ["YT_CLIENT_SECRET"].strip()
    wait, until = int(start.get("interval", 5)), time.time() + int(start.get("expires_in", 1800))
    print("Waiting for you to allow access on google.com/device ...", flush=True)
    while True:
        if time.time() > until:
            raise P.Problem("The code expired before access was allowed. Run 4. Connect YouTube again.")
        time.sleep(wait)
        try:
            r = requests.post(TOKEN_URL, timeout=60, data={"client_id": cid, "client_secret": csecret, "device_code": start["device_code"],
                                                           "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        except requests.RequestException:
            continue
        data = r.json() if r.content else {}
        if "refresh_token" in data:
            break
        err = data.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            wait += 5
            continue
        if err == "access_denied":
            raise P.Problem("Access was refused on the Google page. Run 4. Connect YouTube again and press Allow.")
        if err == "invalid_client":
            raise P.Problem("YT_CLIENT_SECRET does not belong to YT_CLIENT_ID. Copy both again from Google Cloud > Clients.")
        raise P.Problem("Google did not connect YouTube (%s): %s" % (r.status_code, data.get("error_description") or err or "no details"))
    refresh, access = secret(data["refresh_token"]), secret(data["access_token"])
    r = requests.get(API + "/channels", params={"part": "snippet", "mine": "true"}, headers={"Authorization": "Bearer " + access}, timeout=60)
    names = [c["snippet"]["title"] for c in r.json().get("items", [])] if r.ok else []
    if r.ok and not names:
        raise P.Problem("This Google account has no YouTube channel. Run 4. Connect YouTube again and pick the account "
                        "(or brand account) of the channel «%s»." % wanted_channel())
    if names and not right_channel(names):
        raise P.Problem("You chose the channel «%s», but videos go only to «%s», so this connection was not saved. Run "
                        "4. Connect YouTube again. At google.com/device, Google lists the account and its channels: choose «%s» "
                        "(it can be listed under its own name, as a brand account). If that channel belongs to another "
                        "Google account, sign in with that one. (To use another channel on purpose, set the variable "
                        "YT_CHANNEL to its exact name.)" % ("، ".join(names), wanted_channel(), wanted_channel()))
    channel = ", ".join(names) or "(name could not be read)"
    seal(refresh, channel, out_path)
    print("Connected to the YouTube channel: %s" % channel)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Connected to YouTube: %s\n\nIf this is not your channel, run 4. Connect YouTube again with the right account.\n" % channel)
    return channel
