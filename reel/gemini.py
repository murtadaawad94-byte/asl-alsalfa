"""Everything that talks to the Gemini API: ideas, scripts and the voice."""
import base64
import difflib
import json
import os
import re
import threading
import time

from . import project as P

STYLE = {
    "ar": "Iraqi Arabic (Baghdadi dialect), written exactly the way young people in Iraq talk. Arabic script, no vowel marks.",
    "msa": "simple modern standard Arabic, without vowel marks.",
    "ku": "Central Kurdish (Sorani), written in Kurdish Arabic script.",
    "en": "simple spoken English.",
}
# Google's guide says not to ask for an accent here: the language of the text decides it.
ACCENT = {"ar": "natural Iraqi Arabic accent from Baghdad, ", "msa": "", "ku": "natural Sorani Kurdish, ", "en": ""}
NUMBER = ("صفر واحد احد اثن ثلاث اربع خمس ست سبع ثمان تسع عشر مئة مئت مئات مائة الف الاف مليون مليار "
          "حادي ثاني ثالث رابع خامس سادس سابع ثامن تاسع عاشر").split()

IDEAS = {"type": "array", "items": {"type": "object", "properties": {
    "title": {"type": "string"}, "hook": {"type": "string"}, "summary": {"type": "string"}},
    "required": ["title", "hook", "summary"]}}


def board_schema():
    text, words = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
    return {"type": "object", "properties": {
        "title": text,
        "theme": {"type": "string", "enum": list(P.THEMES)},
        "music": {"type": "string", "enum": list(P.MUSIC)},
        "voice_style": text,
        "scenes": {"type": "array", "items": {"type": "object", "properties": {
            "narration": text, "headline": text, "keywords": words,
            "template": {"type": "string", "enum": list(P.TEMPLATES)},
            "objects": words,
            "values": {"type": "array", "items": {"type": "number"}}, "value_labels": words,
            "winner": {"type": "integer"}, "count": {"type": "integer"},
            "camera": {"type": "string", "enum": list(P.CAMERAS)},
            "effect": {"type": "string", "enum": list(P.EFFECTS)}},
            "required": ["narration", "headline", "keywords", "template", "objects", "camera", "effect"]}},
        "post_text": text, "hashtags": words, "claims_to_check": words},
        "required": ["title", "theme", "music", "voice_style", "scenes", "post_text", "hashtags", "claims_to_check"]}


GUIDE = """You write short vertical videos (TikTok, Instagram Reels, YouTube Shorts) that are animated in 3D.

Writing rules
- Scene 1 is the hook: at most 10 words, concrete, and it makes people want the answer. No greetings.
- One idea per scene. One or two short spoken sentences. Say something specific, never filler.
- The last scene gives the payoff, then one short call to action.
- Never invent statistics, studies, prices or quotes. List every factual claim a person should verify in claims_to_check.
- headline: 2 to 5 words on screen. Use it in scene 1 and wherever the number or step matters. Otherwise leave it "".
- keywords: one or two words copied exactly from that narration, to highlight in the captions.

Pictures. Each scene uses one template:
- hero: one object on a pedestal. objects: 1
- versus: two objects compared. objects: 2. winner: 0 or 1 makes that one grow halfway through, -1 for a tie
- swarm: one big object, many small ones falling around it. objects: [big, small]
- chart: growing bars, only for real numbers from the brief or simple arithmetic. values: 2 to 5 numbers, value_labels: short, digits and Latin letters only. objects: 0 or 1
- steps: a ball climbs a staircase, one object per step. objects: 2 to 4, in the order the narration mentions them
- count: the same object appears one more time for each number, for counting lessons. objects: 1, count: 1 to 10. The narration must say the numbers in order, separated by commas
- reveal: a gift box opens and the object comes out. objects: 1. Use once at most, for the payoff
Objects you can use: %(objects)s.
You can also use one 3D letter or number: "letter:ب", "letter:A", "number:7". A letter lesson works well as versus with the letter and an object whose name starts with it.
Pick objects whose meaning is obvious without sound. Do not repeat a template twice in a row. Vary the camera.
Effects: confetti for a win, sparkles for something new, rings for impact, bubbles for calm, none when the picture is busy."""


def guide(rules=""):
    text = GUIDE % {"objects": ", ".join(list(P.OBJECTS) + list(P.custom_models()))}
    return text + ("\n\nRules for this channel. They matter more than anything above:\n" + rules if rules else "")


def bare(text):
    """Only the letters that matter when comparing what was written with what was heard."""
    text = re.sub("[\u0640\u064b-\u0652\u0670]", "", text)
    for a, b in (("[أإآٱ]", "ا"), ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي"), ("ء", "")):
        text = re.sub(a, b, text)
    return re.findall(r"[^\W_]+", text.lower())


def is_number(word):
    short = re.sub("^(و|ب)?(ال)?", "", word)
    return not short or short.isdigit() or any(w.startswith(n) for w in (word, short) for n in bare(" ".join(NUMBER)))


def different_words(script, heard, names=()):
    """Words that were said differently from the script. Digits for number words, small spelling
    differences and foreign names written another way do not count."""
    a, b, out = bare(script), bare(heard), []
    names = set(bare(" ".join(names)))
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        x, y = a[i1:i2], b[j1:j2]
        if x and y and all(map(is_number, x)) and all(map(is_number, y)):
            continue
        if x and y and len(y) <= 2 * len(x) and all(w in names for w in x):
            continue
        same = difflib.SequenceMatcher(None, "".join(x), "".join(y), autojunk=False).ratio()
        if same < (0.75 if max(len("".join(x)), len("".join(y))) > 4 else 0.67):
            out.append("%s -> %s" % (" ".join(x) or "(nothing)", " ".join(y) or "(nothing)"))
    return out


def only_names(words, names):
    """True if every word in which the listener heard a dialect or an accent is one of the episode's foreign names
    (written the same way or nearly), so only a foreign name sounded foreign. An Arabic word among them keeps it a fault."""
    heard, known = bare(" ".join(words)), bare(" ".join(names))
    if not heard or not known:
        return False
    return all(any(w == n or (len(w) > 3 and difflib.SequenceMatcher(None, w, n, autojunk=False).ratio() >= 0.75)
                   for n in known) for w in heard)


def no_answer(e):
    """True for a timeout or a lost connection, which usually works on the next try."""
    while e is not None:
        if isinstance(e, (TimeoutError, ConnectionError)):
            return True
        if any(w in c.__name__ for c in type(e).__mro__ for w in ("Timeout", "ConnectError", "ConnectionError",
                                                                    "RemoteProtocolError", "ReadError")):
            return True
        e = e.__cause__
    return False


def limited(call, seconds):
    """Runs call() but gives up after this many seconds, whatever the library does inside. The library's own
    timeout covers one request only, and a voice call can go on with request after request ("continuation")
    without ever ending: that is how a make hung for two hours. A call given up on is left in a background
    thread that never keeps the program alive."""
    box = {}

    def run():
        try:
            box["value"] = call()
        except BaseException as e:
            box["error"] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError("no answer after %d seconds" % seconds)
    if "error" in box:
        raise box["error"]
    return box["value"]


class Gemini:
    def __init__(self, cfg):
        key = os.environ.get("GEMINI_API_KEY")
        if not key or key.startswith("paste"):
            raise P.Problem("No Gemini key yet. Copy .env.example to .env and put your key from aistudio.google.com in it.")
        try:
            from google import genai
        except ImportError:
            raise P.Problem("The Gemini library is missing. Run: pip install -r requirements.txt")
        base = os.environ.get("GEMINI_BASE_URL")
        # the voice models are only on v1beta; the library uses v1 unless told.
        # Without a timeout the library waits forever when Gemini never answers, and the whole make hangs
        # until GitHub kills it. A normal call takes a few seconds.
        options = {"api_version": "v1beta", "timeout": int(float(cfg.get("gemini_timeout", 120)) * 1000)}
        if base:
            options["base_url"] = base
        self.client = genai.Client(api_key=key, http_options=options)
        self.cfg = cfg
        self.timeout = float(cfg.get("gemini_timeout", 120))
        self.limit = self.timeout + 60  # the hard limit for one call, with every retry the library makes inside it
        self.silent = set()  # models that stopped answering during this video: the next model is used instead

    def _try(self, models, call):
        """Waits when the API is busy, and moves to the next model if one is not available."""
        last = None
        live = [m for m in models if m not in self.silent] or list(models)
        for model in live:
            quiet, spare = 0, model != live[-1]  # a spare model can wait while another one is tried
            for wait in (5, 20, 45, 0):
                try:
                    return limited(lambda: call(model), self.limit)
                except Exception as e:
                    last, code = e, getattr(e, "code", None) or getattr(e, "status_code", None)
                    if code in (401, 403) or "API key" in str(e):
                        raise P.Problem("Gemini refused the key. Check GEMINI_API_KEY in .env.\n  " + str(e)[:300])
                    if code in (429, 500, 502, 503, 504) and wait:
                        print("  Gemini is busy or your limit is reached, trying again in %d seconds..." % wait)
                        time.sleep(wait)
                        continue
                    if no_answer(e) and wait:
                        quiet += 1
                        if spare and quiet >= 2:
                            # twice no answer: waiting longer cost about 13 minutes a scene, so move on and
                            # leave this model alone for the rest of the video
                            self.silent.add(model)
                            print("  %s does not answer; the next model is used for the rest of this video." % model)
                            break
                        print("  Gemini did not answer in time, trying again in %d seconds..." % wait)
                        time.sleep(wait)
                        continue
                    break
            print("  %s did not work (%s), trying the next model." % (model, str(last)[:120]))
        skipped = [m for m in models if m not in live]
        if skipped and no_answer(last):
            # every model still in use went quiet too: the ones set aside earlier get one more chance
            self.silent.difference_update(skipped)
            print("  Trying %s again." % ", ".join(skipped))
            return self._try(skipped, call)
        raise P.Problem("Gemini did not answer. Last message:\n  " + str(last)[:400])

    def _json(self, prompt, schema, system):
        from google.genai import types

        def call(model):
            r = self.client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(
                system_instruction=system, response_mime_type="application/json", response_json_schema=schema))
            return json.loads(r.text)
        return self._try(self.cfg["text_models"], call)

    def ideas(self, topic, lang, count=5):
        return self._json(
            "Topic or niche: %s\nAudience: %s\nGive %d video ideas that are clearly different from each other: "
            "a myth, a mistake, a comparison, a how-to, a surprising fact, and so on. Each one must be explainable "
            "in %d seconds with simple 3D objects.\nWrite title, hook and summary in %s"
            % (topic, self.cfg["audience"], count, self.cfg["seconds"], STYLE[lang]),
            IDEAS, guide())

    def storyboard(self, idea, lang, rules=""):
        secs = self.cfg["seconds"]
        board = self._json(
            "Idea: %s\nAudience: %s\nLength: about %d seconds, so %d to %d spoken words in %d to %d scenes.\n"
            "Language of narration, headline, post_text: %s\nvoice_style: in English, how the narrator should sound.\n"
            "post_text: the caption for the post, 1 or 2 sentences. hashtags: 4 to 6."
            % (idea, self.cfg["audience"], secs, secs * 1.9, secs * 2.4, max(secs // 7, 3), max(secs // 4, 4), STYLE[lang]),
            board_schema(), guide(rules))
        board["language"] = lang
        return board

    def speak(self, text, lang, style, path):
        def call(model):
            r = self.client.interactions.create(
                model=model,
                input=[{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [
                    {"type": "speech_metadata", "style": ACCENT.get(lang, "") + style}]}]}],
                response_format={"type": "audio"}, api_version="v1beta",
                generation_config={"speech_config": [{"voice": self.cfg["voice"]}]},
                timeout=self.timeout)  # a number here limits the whole call, continuations included
            return base64.b64decode(r.output_audio.data)
        data = self._try(self.cfg["voice_models"], call)
        with open(path, "wb") as f:
            f.write(data)

    # -- the strict check: what did the voice really say? ------------------------
    def listen(self, path, script, names=()):
        """Returns the problems found in one recording. Two separate listeners: one writes down what it hears,
        and the other looks for dialect, accent and wrong vowels."""
        from google.genai import types
        with open(path, "rb") as f:
            sound = types.Part.from_bytes(data=f.read(), mime_type="audio/wav")

        def write(model):
            text = self.client.models.generate_content(model=model, contents=[sound]).text
            if not text:
                raise P.Problem("the listener wrote nothing")
            return text

        # which words are foreign or ancient names (from the episode's "names"), so their sound is not taken for an accent
        present = [n for n in names if set(bare(n)) & set(bare(script))]
        foreign = ("These words are foreign or ancient names: %s. They may sound foreign: that is not a dialect or an accent.\n"
                   % "، ".join(present)) if present else "Foreign names may sound foreign. "

        def judge(model):
            r = self.client.models.generate_content(model=model, contents=[
                sound, "This should be the following text, read in Modern Standard Arabic (فصحى):\n%s\n\nListen strictly. %s"
                "dialect_or_accent: true only if you clearly hear a regional dialect or a regional accent (for example Egyptian g "
                "for ج, or q spoken as a glottal stop). dialect_words: the words of the text in which you hear it (empty if none). "
                "wrong_words: the words that are read wrongly, with a wrong letter or a wrong "
                "vowel compared with the marks. Dropping the last vowel at a pause is correct. "
                "Do not guess: list only what you clearly hear." % (script, foreign)],
                config=types.GenerateContentConfig(response_mime_type="application/json", response_json_schema={
                    "type": "object", "properties": {"dialect_or_accent": {"type": "boolean"},
                                                     "dialect_words": {"type": "array", "items": {"type": "string"}},
                                                     "wrong_words": {"type": "array", "items": {"type": "string"}}},
                    "required": ["dialect_or_accent", "dialect_words", "wrong_words"]}))
            return json.loads(r.text)
        wrong = different_words(script, self._try(self.cfg["transcribe_models"], write), names)
        opinion = self._try(self.cfg["check_models"], judge)
        dialect, where = bool(opinion["dialect_or_accent"]), [w for w in opinion.get("dialect_words") or [] if w.strip()]
        name_only = dialect and only_names(where, present)
        return {"different": wrong, "dialect": dialect and not name_only, "dialect_words": where,
                "name_accent": name_only, "doubtful": opinion["wrong_words"]}

    # -- research, so that new episodes are based on sources and not on memory ----
    def research(self, topic):
        from google.genai import types

        def call(model):
            r = self.client.models.generate_content(
                model=model, config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
                contents="Research this for a 30-second video: %s\nSearch the web. Give 6 to 10 short facts, each followed by "
                         "the name of the source you found it in. Prefer museums, encyclopedias, universities and UNESCO. "
                         "Mark anything disputed or legendary. Leave out what you could not find in a source." % topic)
            meta = getattr(r.candidates[0], "grounding_metadata", None)
            links = [c.web.uri for c in (getattr(meta, "grounding_chunks", None) or []) if getattr(c, "web", None)]
            if not r.text or not links:
                raise P.Problem("no sources found")
            return r.text, links
        return self._try(self.cfg["text_models"], call)

    def unsupported(self, board, notes):
        """A second, separate reading: which statements are not in the notes?"""
        said = "\n".join("%d. %s | %s" % (i, s["narration"], s["headline"]) for i, s in enumerate(board["scenes"], 1))
        return self._json("Research notes:\n%s\n\nScript:\n%s\n\nList every factual statement, number, date or word origin in the "
                          "script that the notes do not clearly support, or that the notes call disputed while the script states it as "
                          "certain. Return an empty list if everything is supported." % (notes, said),
                          {"type": "array", "items": {"type": "string"}},
                          "You are a strict fact checker. You did not write this script.")
