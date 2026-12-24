"""Arabic and Latin text drawn as pictures with transparent backgrounds, for titles, labels and the end card.
Pillow joins the Arabic letters and orders right-to-left text with libraqm."""
import os
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

from . import project as P

FONTS = {w: os.path.join(P.ROOT, "assets", "fonts", "Vazirmatn-%s.ttf" % w)
         for w in ("Regular", "Medium", "Bold", "ExtraBold", "Black")}
ARABIC = re.compile("[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")


def check():
    if not features.check("raqm"):
        raise P.Problem("Pillow cannot join Arabic letters on this machine (libraqm is missing). "
                        "On Ubuntu: sudo apt-get install libraqm0 libfribidi0")


@lru_cache(maxsize=64)
def font(weight, size):
    return ImageFont.truetype(FONTS[weight], int(size), layout_engine=ImageFont.Layout.RAQM)


def _opts(text):
    return {"direction": "rtl", "language": "ar"} if ARABIC.search(text) else {"direction": "ltr", "language": "en"}


def width(text, weight, size):
    f = font(weight, size)
    box = f.getbbox(text, **_opts(text))
    return box[2] - box[0]


def wrap(text, weight, size, most):
    """Splits into lines no wider than `most` pixels, keeping the lines balanced."""
    words = text.split()
    if not words or width(text, weight, size) <= most:
        return [text]
    lines, row = [], []
    for w in words:
        if row and width(" ".join(row + [w]), weight, size) > most:
            lines.append(" ".join(row))
            row = []
        row.append(w)
    lines.append(" ".join(row))
    if len(lines) == 2 and len(lines[1].split()) == 1 and len(lines[0].split()) > 2:  # no lonely last word
        a = lines[0].split()
        lines = [" ".join(a[:-1]), a[-1] + " " + lines[1]]
    return lines


def render(text, weight="Black", size=80, fill=(255, 255, 255, 255), most=None, align="center", spacing=1.18,
           shadow=(0, 0, 0, 150), blur=10, offset=(0, 5), stroke=0, stroke_fill=(0, 0, 0, 255)):
    """Returns an RGBA picture of the text, with a soft shadow, cropped close around it."""
    f = font(weight, size)
    lines = wrap(text, weight, size, most) if most else [text]
    step = int(size * spacing)
    pad = blur * 3 + max(abs(offset[0]), abs(offset[1])) + stroke + 4
    widths = [width(line, weight, size) for line in lines]
    w = max(widths) + 2 * pad
    h = step * (len(lines) - 1) + int(size * 1.45) + 2 * pad
    ink = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ink)
    for i, line in enumerate(lines):
        x = {"center": w / 2, "right": w - pad, "left": pad}[align]
        anchor = {"center": "ma", "right": "ra", "left": "la"}[align]
        d.text((x, pad + i * step), line, font=f, fill=fill, anchor=anchor, stroke_width=stroke,
               stroke_fill=stroke_fill, **_opts(line))
    if shadow:
        a = ink.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * shadow[3] // 255)
        shade = Image.new("RGBA", (w, h), shadow[:3] + (0,))
        shade.putalpha(a)
        base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        base.alpha_composite(shade, offset)
        base.alpha_composite(ink)
        ink = base
    box = ink.getbbox()
    return ink.crop(box) if box else ink
