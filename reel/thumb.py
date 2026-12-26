"""The YouTube thumbnail: the strongest photo of the story, a few big words and the channel's mark.
1280x720, as YouTube asks. On a phone it is seen tiny, so the words are few, very big and high in contrast."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import film
from . import text as T

TW, TH = 1280, 720


def make(photo, words, out, focus=(0.5, 0.45), accent=None, brand="ما وراء السالفة"):
    """photo: a picture file. words: 2 to 5 words; the last one is coloured."""
    accent = accent or film.GOLD
    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    s = max(TW * 1.08 / img.width, TH * 1.08 / img.height)
    img = img.resize((int(img.width * s) + 1, int(img.height * s) + 1), Image.LANCZOS)
    cx = min(max(int(focus[0] * img.width - TW * 0.35), 0), img.width - TW)  # the subject sits on the left
    cy = min(max(int(focus[1] * img.height - TH / 2), 0), img.height - TH)
    base = Image.fromarray(film.grade(img.crop((cx, cy, cx + TW, cy + TH))))
    a = np.asarray(base, np.float32)
    a = np.clip((a - 128) * 1.12 + 128 + 6, 0, 255)  # a little more punch than in the video
    xx = np.linspace(0, 1, TW)[None, :, None]
    yy = np.linspace(0, 1, TH)[:, None, None]
    shade = np.clip((xx - 0.35) * 1.6, 0, 0.78) + np.clip(yy - 0.75, 0, 1) * 0.6  # dark on the right, for the words
    base = Image.fromarray((a * (1 - np.clip(shade, 0, 0.85))).astype(np.uint8)).convert("RGBA")

    parts = words.split()
    lines = [" ".join(parts[:len(parts) // 2 + len(parts) % 2]), " ".join(parts[len(parts) // 2 + len(parts) % 2:])]
    lines = [x for x in lines if x]
    size = 150 if max(len(x) for x in lines) <= 9 else 118
    y = 150 if len(lines) == 2 else 230
    for i, line in enumerate(lines):
        colour = accent + (255,) if i == len(lines) - 1 else (255, 255, 255, 255)
        ink = T.render(line, "Black", size, fill=colour, stroke=9, stroke_fill=(10, 10, 12, 255),
                       shadow=(0, 0, 0, 255), blur=18, offset=(0, 10))
        base.alpha_composite(ink, (TW - 60 - ink.width, y))
        y += int(size * 1.18)
    tag = T.render(brand, "Black", 40, fill=(20, 20, 22, 255), shadow=None)
    pill = Image.new("RGBA", (tag.width + 44, tag.height + 24), (0, 0, 0, 0))
    ImageDraw.Draw(pill).rounded_rectangle((0, 0, pill.width - 1, pill.height - 1), radius=pill.height // 2, fill=accent + (255,))
    pill.alpha_composite(tag, (22, 12))
    base.alpha_composite(pill, (TW - 60 - pill.width, 50))
    edge = Image.new("L", (TW, TH), 0)
    ImageDraw.Draw(edge).rectangle((0, 0, TW - 1, TH - 1), outline=255, width=10)
    base.paste(accent + (255,), mask=edge.filter(ImageFilter.GaussianBlur(1)))
    base.convert("RGB").save(out, quality=92)
    return out
