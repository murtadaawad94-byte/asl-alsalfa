"""Where the narration comes from, best first:
1. Your own recording (channels/asl/my-voice/003.m4a or projects/.../voice/scene_01.mp3)
2. Microsoft's Iraqi voices, Bassel or Rana (needs AZURE_SPEECH_KEY and AZURE_SPEECH_REGION)
3. Gemini, asked for a Baghdad accent
"""
import os
from xml.sax.saxutils import escape, quoteattr

import requests

from . import audio
from . import project as P


def azure_ready():
    return bool(os.environ.get("AZURE_SPEECH_KEY") and os.environ.get("AZURE_SPEECH_REGION"))


def azure(text, path, voice="ar-IQ-BasselNeural", rate="+6%"):
    region = os.environ["AZURE_SPEECH_REGION"].strip().lower().replace(" ", "")
    if not region.isalnum():
        raise P.Problem("AZURE_SPEECH_REGION should look like: westeurope")
    body = ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="ar-IQ"><voice name=%s>'
            "<prosody rate=%s>%s</prosody></voice></speak>" % (quoteattr(voice), quoteattr(rate), escape(text)))
    r = requests.post("https://%s.tts.speech.microsoft.com/cognitiveservices/v1" % region, data=body.encode("utf-8"), timeout=120,
                      headers={"Ocp-Apim-Subscription-Key": os.environ["AZURE_SPEECH_KEY"], "Content-Type": "application/ssml+xml",
                               "X-Microsoft-OutputFormat": "riff-48khz-16bit-mono-pcm", "User-Agent": "reel-maker"})
    if r.status_code in (401, 403):
        raise P.Problem("Microsoft refused the speech key. Check the key and the region.")
    if not r.ok or len(r.content) < 1000:
        raise P.Problem("Microsoft speech did not answer (%s)." % r.status_code)
    with open(path, "wb") as f:
        f.write(r.content)


def split_recording(path, parts):
    """Cuts one recording into scenes at the longest pauses."""
    a = audio.clean_voice(path)
    gaps = sorted(sorted(audio.pauses(a, 0.35), key=lambda g: g[0] - g[1])[:parts - 1])
    if len(gaps) < parts - 1:
        raise P.Problem("%s needs a clear pause of about 2 seconds between the %d lines." % (os.path.basename(path), parts))
    out, start = [], 0.0
    for a0, a1 in gaps + [(len(a) / audio.SR, 0)]:
        out.append(a[int(start * audio.SR):int(min(a0 + .06, len(a) / audio.SR) * audio.SR)])
        start = max(a1 - .04, 0)
    return out
