"""Posts a finished video to a Facebook Page, an Instagram professional account and YouTube.

Uses Meta's official API. The keys are read from the environment:
    META_TOKEN    the system user token; the Page and Instagram are looked up with it
or, instead of that one: FB_PAGE_ID, FB_PAGE_TOKEN, IG_USER_ID
YouTube has its own keys: see youtube.py.
"""
import os
import time
from urllib.parse import urlparse

import requests

from . import project as P
from . import youtube

PERMISSIONS = ("pages_show_list", "pages_read_engagement", "pages_manage_posts",
               "instagram_basic", "instagram_content_publish",
               "ads_read")  # Instagram asks for it when the Page role comes from a business account; it only reads
API = "https://graph.facebook.com/" + os.environ.get("META_API_VERSION", "v26.0")


def call(method, url, **kw):
    r = requests.request(method, url, timeout=600, **kw)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if not r.ok or "error" in data:
        e = data.get("error", {})
        hint = {190: " The token is wrong or was cancelled: make a new one and replace META_TOKEN.",
                200: " The token is missing a permission: see the list in the README.",
                10: " The token is missing a permission: see the list in the README."}.get(e.get("code"), "")
        why = (e.get("error_user_msg") or e.get("message") or (data.get("debug_info") or {}).get("message")
               or " ".join(r.text.split())[:300] or "no details")  # rupload answers with debug_info, not error
        raise P.Problem("Meta said no (%s) at %s: %s%s" % (r.status_code, urlparse(url).path, why, hint))
    return data


def look_up():
    """With only META_TOKEN set, finds the Page, its own token and the linked Instagram account."""
    token = os.environ.get("META_TOKEN", "").strip()
    if not token or os.environ.get("FB_PAGE_TOKEN"):
        return
    pages = call("GET", API + "/me/accounts", headers={"Authorization": "Bearer " + token}, params={
        "fields": "id,name,access_token,instagram_business_account{id,username}"}).get("data", [])
    if len(pages) != 1:
        raise P.Problem("The token should see exactly one Page, but it sees %d." % len(pages))
    page = pages[0]
    if os.environ.get("GITHUB_ACTIONS"):
        print("::add-mask::" + page["access_token"])  # keeps it out of the logs
    ig = page.get("instagram_business_account", {})
    print("Page: %s. Instagram: %s" % (page["name"], "@" + ig["username"] if ig.get("username") else ig.get("id", "not linked")))
    os.environ.update(FB_PAGE_ID=page["id"], FB_PAGE_TOKEN=page["access_token"])
    if ig.get("id"):
        os.environ["IG_USER_ID"] = ig["id"]


def check():
    """Looks at the keys without posting anything."""
    P.load_env()
    look_up()
    if not os.environ.get("FB_PAGE_TOKEN"):
        raise P.Problem("There is no Meta token yet.")
    token = os.environ.get("META_TOKEN", "").strip() or os.environ["FB_PAGE_TOKEN"]
    auth = {"Authorization": "Bearer " + token}
    if os.environ.get("META_TOKEN"):
        have = {p["permission"] for p in call("GET", API + "/me/permissions", headers=auth).get("data", [])
                if p.get("status") == "granted"}
        missing = [p for p in PERMISSIONS if p not in have]
        if missing:
            raise P.Problem("The token is missing these permissions: " + ", ".join(missing))
        print("Permissions: all there")
    try:
        ends = call("GET", API + "/debug_token", params={"input_token": os.environ["FB_PAGE_TOKEN"]}, headers=auth).get("data", {}).get("expires_at")
    except P.Problem:
        ends = None
    print("The token %s" % ("never expires" if ends == 0 else "EXPIRES, make a new one with 'Never'" if ends else "expiry: Meta did not say"))
    if not os.environ.get("IG_USER_ID"):
        raise P.Problem("Instagram is not linked to this Page, or the token cannot see it.")
    left = call("GET", "%s/%s/content_publishing_limit" % (API, os.environ["IG_USER_ID"]),
                headers={"Authorization": "Bearer " + os.environ["FB_PAGE_TOKEN"]}).get("data", [{}])
    print("Instagram: ready to publish, used today: %s" % (left or [{}])[0].get("quota_usage", "?"))


def upload(url, token, video):
    host = urlparse(url)
    if host.scheme != "https" or host.hostname != "rupload.facebook.com":
        raise P.Problem("Unexpected upload address, nothing was sent: " + str(host.hostname))
    with open(video, "rb") as f:
        call("POST", url, data=f, headers={"Authorization": "OAuth " + token, "offset": "0",
                                           "file_size": str(os.path.getsize(video))})


REEL_MAX = 90  # seconds: the Reels API takes no longer video; a longer one is posted as a normal Page video


def seconds(video):
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.count_frames_and_secs(video)[1]
    except Exception:  # if it cannot be measured, try it as a Reel
        return 0


def facebook(video, text, generated_voice=False):
    page, token = os.environ["FB_PAGE_ID"], os.environ["FB_PAGE_TOKEN"]
    auth = {"Authorization": "Bearer " + token}
    if generated_voice:  # Meta asks for this; the Reels API has no documented switch for it on Pages
        text += "\n\n🎙️ التعليق الصوتي مولّد رقمياً."
    if seconds(video) > REEL_MAX:
        return facebook_video(video, text, page, token)
    start = call("POST", "%s/%s/video_reels" % (API, page), json={"upload_phase": "start"}, headers=auth)
    upload(start["upload_url"], token, video)
    call("POST", "%s/%s/video_reels" % (API, page), headers=auth, json={
        "upload_phase": "finish", "video_id": start["video_id"], "video_state": "PUBLISHED", "description": text})
    return start["video_id"]


def facebook_video(video, text, page, token):
    """A video longer than a Reel, posted as a normal Page video (Facebook shows new videos in Reels as well).
    With VIDEO_URL Facebook fetches the file itself; otherwise the bytes are sent in one request."""
    link = os.environ.get("VIDEO_URL", "").strip()
    if link:
        done = call("POST", "%s/%s/videos" % (API, page), data={"file_url": link, "description": text},
                    headers={"Authorization": "Bearer " + token})
    else:
        with open(video, "rb") as f:
            done = call("POST", "https://graph-video.facebook.com/%s/%s/videos" % (API.rsplit("/", 1)[1], page),
                        data={"description": text}, files={"source": (os.path.basename(video), f, "video/mp4")},
                        headers={"Authorization": "Bearer " + token})
    print("  Facebook: longer than %d seconds, posted as a Page video" % REEL_MAX)
    return done.get("id")


def instagram(video, text, generated_voice=False, wait=10):
    user, token = os.environ["IG_USER_ID"], os.environ["FB_PAGE_TOKEN"]
    auth = {"Authorization": "Bearer " + token}
    base = {"media_type": "REELS", "caption": text[:2200], "share_to_feed": True, "thumb_offset": 1600,
            **({"is_ai_generated": True} if generated_voice else {})}
    link = os.environ.get("VIDEO_URL", "").strip()
    if link:  # Instagram fetches the video itself; sending the bytes to rupload failed with "Request processing failed"
        box = call("POST", "%s/%s/media" % (API, user), headers=auth, json=dict(base, video_url=link))
    else:
        box = call("POST", "%s/%s/media" % (API, user), headers=auth, json=dict(base, upload_type="resumable"))
        upload(box["uri"], token, video)
    for _ in range(60):  # Instagram needs a moment to process the video
        state = call("GET", "%s/%s" % (API, box["id"]), params={"fields": "status_code,status"}, headers=auth)
        if state.get("status_code") == "FINISHED":
            return call("POST", "%s/%s/media_publish" % (API, user), headers=auth, json={"creation_id": box["id"]})["id"]
        if state.get("status_code") in ("ERROR", "EXPIRED"):
            raise P.Problem("Instagram could not process the video: " + str(state.get("status", "")))
        time.sleep(wait)
    raise P.Problem("Instagram is still processing the video after 10 minutes. Try again later.")


def everywhere(video, text, to=("facebook", "instagram", "youtube"), generated_voice=False, title=""):
    """Posts to each place that has keys. One failing does not stop the others."""
    P.load_env()
    done, bad = [], []
    if "facebook" in to or "instagram" in to:
        try:
            look_up()
        except (P.Problem, requests.RequestException) as e:  # Meta is down or the token is wrong: YouTube still goes
            print("meta: FAILED. %s" % (e if isinstance(e, P.Problem) else type(e).__name__))
            bad += [p for p in to if p in ("facebook", "instagram")]
            to = [p for p in to if p not in ("facebook", "instagram")]
    need = {"facebook": ("FB_PAGE_ID", "FB_PAGE_TOKEN"), "instagram": ("IG_USER_ID", "FB_PAGE_TOKEN")}
    send = {"facebook": facebook, "instagram": instagram,
            "youtube": lambda video, text, generated_voice: youtube.upload(video, text, title, generated_voice)}
    here = os.path.dirname(os.path.abspath(video))
    for place in to:
        if place == "youtube" and not youtube.ready():
            # not a quiet skip: the workflow opens an issue that tells the owner how to connect YouTube
            print("youtube: NOT CONNECTED, so not posted there. Missing: %s" % ", ".join(youtube.missing()))
            with open(os.path.join(here, "youtube-missing.txt"), "w", encoding="utf-8") as f:
                f.write(", ".join(youtube.missing()))
            continue
        if place == "youtube":
            try:
                wrong = youtube.wrong_channel()
            except (P.Problem, requests.RequestException):
                wrong = ""  # the upload below meets the same problem and reports it as a failure
            if wrong:
                # never upload to another channel: say so in the same issue as "not connected"
                print("youtube: NOT POSTED. Missing: %s" % wrong)
                with open(os.path.join(here, "youtube-missing.txt"), "w", encoding="utf-8") as f:
                    f.write(wrong)
                continue
        missing = [k for k in need.get(place, ()) if not os.environ.get(k, "").strip()]
        if missing:
            print("%s: skipped, no %s" % (place, " or ".join(missing)))
            continue
        try:
            print("%s: posted, id %s" % (place, send[place](video, text, generated_voice)))
            done.append(place)
        except (P.Problem, requests.RequestException, KeyError) as e:
            bad.append(place)
            # never print the request itself: it can hold the token
            print("%s: FAILED. %s" % (place, e if isinstance(e, P.Problem) else type(e).__name__))
    if done:  # tells the scheduler that this episode is used up
        with open(os.path.join(here, "posted.txt"), "w") as f:
            f.write("\n".join(done))
    if bad:
        raise P.Problem("Not posted to: %s. Posted to: %s. To try again, post only to the one that failed."
                        % (", ".join(bad), ", ".join(done) or "nothing"))
    if not done:
        raise P.Problem("Nothing was posted because no keys are set up yet (META_TOKEN, or the YT_ keys for YouTube). See the README.")
