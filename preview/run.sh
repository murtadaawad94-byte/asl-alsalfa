# A sample of the mix: episode 007 (glass) with real photos and animated explanations, as a Reel and as a YouTube video.
set -e
python - <<'PY'
import json
p = "channels/asl/episodes/007-glass.json"
b = json.load(open(p, encoding="utf-8"))
sc = b["scenes"]
for i in (3, 6, 8, 9):
    sc[i].pop("image", None); sc[i].pop("map", None)
sc[3]["anim"] = {"kind": "mix", "items": [{"icon": "grain", "text": "رمل"}, {"icon": "salt", "text": "صودا"},
                                          {"icon": "mountain", "text": "حجر جيري"}, {"icon": "window", "text": "زجاج"}]}
sc[6]["anim"] = {"kind": "compare", "items": [{"icon": "gauge", "text": "سحب أسرع", "sub": "أقل من 1 ملم"},
                                              {"icon": "hourglass", "text": "سحب أبطأ", "sub": "حتى 25 ملم"}]}
sc[8]["anim"] = {"kind": "timeline", "items": [{"year": 1952, "text": "بدأ التجارب"}, {"year": 1959, "text": "أعلن الطريقة"}]}
sc[8]["headline"] = "سبع سنوات من التجارب"
sc[9]["anim"] = {"kind": "steps", "items": [{"icon": "grain", "text": "رمل"}, {"icon": "flame", "text": "يذوب في النار"},
                                            {"icon": "ripple", "text": "يطفو على القصدير"}, {"icon": "snowflake", "text": "يبرد ببطء"},
                                            {"icon": "window", "text": "نافذة"}]}
b["thumbnail"] = "كيف يصير الرمل نافذة؟"
b["scenes"][0]["chapter"] = "رمل ونار"
b["scenes"][5]["chapter"] = "سر حوض القصدير"
json.dump(b, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
python auto.py make --number 7 --look gold --silent 2>&1 | tee preview-out/mix-reel.log
cp output/video.mp4 preview-out/mix-reel-007.mp4
python auto.py make --number 7 --format landscape --look teal --silent 2>&1 | tee preview-out/mix-youtube.log
cp output/video.mp4 preview-out/mix-youtube-007.mp4
cp output/thumbnail.jpg preview-out/mix-youtube-007-thumbnail.jpg
