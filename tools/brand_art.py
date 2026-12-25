"""Draws the channel's profile picture, Facebook cover and YouTube banner: a keyhole with light behind it, in the dark.

    python tools/brand_art.py        writes brand/profile-picture.png, brand/facebook-cover.png, brand/youtube-banner.png

The name comes from channels/asl/channel.json, so a new name only needs this script run again.
"""
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

from reel import project as P  # noqa: E402
from reel import text as T  # noqa: E402

DARK = (9, 10, 14)
GOLD = (236, 178, 92)
WARM = (255, 226, 170)


def background(w, h, seed=7):
    """Near black, a faint cold fog, a dark vignette and fine grain."""
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h), DARK)
    fog = Image.new("L", (w // 8, h // 8), 0)
    d = ImageDraw.Draw(fog)
    for _ in range(40):
        x, y, r = rnd.uniform(0, w / 8), rnd.uniform(0, h / 8), rnd.uniform(w / 60, w / 18)
        d.ellipse((x - r, y - r, x + r, y + r), fill=rnd.randint(8, 22))
    fog = fog.filter(ImageFilter.GaussianBlur(w / 70)).resize((w, h), Image.BICUBIC)
    img = Image.composite(Image.new("RGB", (w, h), (40, 48, 60)), img, fog)
    vignette = Image.new("L", (w, h), 0)
    ImageDraw.Draw(vignette).ellipse((-w * 0.25, -h * 0.35, w * 1.25, h * 1.35), fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(min(w, h) / 5))
    img = Image.composite(img, Image.new("RGB", (w, h), (0, 0, 0)), vignette)
    grain = Image.effect_noise((w, h), 18).convert("RGB")
    return ImageChops.add(img, ImageChops.multiply(grain, Image.new("RGB", (w, h), (16, 16, 16))))


def keyhole_mask(size, cx, cy, scale):
    """A classic keyhole: a circle on top of a narrowing slot."""
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    r = scale
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    top, bottom = cy + r * 0.45, cy + r * 2.5
    d.polygon([(cx - r * 0.42, top), (cx + r * 0.42, top), (cx + r * 0.78, bottom), (cx - r * 0.78, bottom)], fill=255)
    return m


def light(size, cx, cy, scale):
    """Warm light seen through the keyhole: brighter at the centre, with a soft glow spilling out."""
    w, h = size
    mask = keyhole_mask(size, cx, cy, scale)
    inside = Image.new("RGB", size, GOLD)
    core = Image.new("L", size, 0)
    ImageDraw.Draw(core).ellipse((cx - scale * 1.6, cy - scale * 1.2, cx + scale * 1.6, cy + scale * 2.6), fill=255)
    core = core.filter(ImageFilter.GaussianBlur(scale * 0.9))
    inside = Image.composite(Image.new("RGB", size, WARM), inside, core)
    glow = mask.filter(ImageFilter.GaussianBlur(scale * 0.9)).point(lambda v: int(v * 0.75))
    wide = mask.filter(ImageFilter.GaussianBlur(scale * 2.6)).point(lambda v: int(v * 0.45))
    return inside, mask, glow, wide


def draw_keyhole(img, cx, cy, scale):
    inside, mask, glow, wide = light(img.size, cx, cy, scale)
    img = Image.composite(Image.new("RGB", img.size, (120, 72, 24)), img, wide)
    img = Image.composite(Image.new("RGB", img.size, GOLD), img, glow)
    rays = Image.new("L", img.size, 0)  # a faint beam falling below the keyhole, like light under a door
    d = ImageDraw.Draw(rays)
    d.polygon([(cx - scale * 0.7, cy + scale * 2.4), (cx + scale * 0.7, cy + scale * 2.4),
               (cx + scale * 3.2, img.size[1]), (cx - scale * 3.2, img.size[1])], fill=38)
    rays = rays.filter(ImageFilter.GaussianBlur(scale * 0.8))
    img = Image.composite(Image.new("RGB", img.size, GOLD), img, rays)
    return Image.composite(inside, img, mask)


def put(img, text, weight, size, cx, cy, colour, most=None):
    label = T.render(text, weight, size, fill=colour, most=most, shadow=(0, 0, 0, 230), blur=int(size / 6), offset=(0, 4))
    img.paste(label, (int(cx - label.width / 2), int(cy - label.height / 2)), label)
    return label


def profile(name, out, size=1080):
    img = background(size, size, 3)
    img = draw_keyhole(img, size / 2, size * 0.36, size * 0.13)
    put(img, name, "Black", size * 0.105, size / 2, size * 0.79, (245, 236, 220, 255), most=size * 0.74)
    img.save(out)


def cover(name, tagline, out, w, h, title_size, safe_h):
    """The keyhole on the right (Arabic reads from the right), the name and the tagline beside it, all centred."""
    img = background(w, h, 11)
    scale = safe_h * 0.2
    title = T.render(name, "Black", title_size, fill=(245, 236, 220, 255), shadow=(0, 0, 0, 230), blur=int(title_size / 6), offset=(0, 4))
    tag = T.render(tagline, "Medium", title_size * 0.34, fill=(*GOLD, 255), shadow=(0, 0, 0, 230), blur=6, offset=(0, 3))
    text_w, key_w, gap = max(title.width, tag.width), scale * 1.6, scale * 1.1
    left = w / 2 - (text_w + gap + key_w) / 2
    img = draw_keyhole(img, left + text_w + gap + key_w / 2, h / 2 - scale * 0.75, scale)
    block_h = title.height + tag.height * 0.9
    top = h / 2 - block_h / 2
    tx = left + text_w / 2
    img.paste(title, (int(tx - title.width / 2), int(top)), title)
    img.paste(tag, (int(tx - tag.width / 2), int(top + title.height * 0.92)), tag)
    img.save(out)


def main():
    T.check()
    with open(os.path.join(P.ROOT, "channels", "asl", "channel.json"), encoding="utf-8") as f:
        name = json.load(f)["name"]
    tagline = "قصص حقيقية من الظلام • كل يوم 7 مساءً"
    out = os.path.join(P.ROOT, "brand")
    profile(name, os.path.join(out, "profile-picture.png"))
    cover(name, tagline, os.path.join(out, "facebook-cover.png"), 1640, 624, 104, 470)
    # YouTube shows the middle 1546 x 423 on every screen: everything important stays inside it
    cover(name, tagline, os.path.join(out, "youtube-banner.png"), 2560, 1440, 120, 423 * 1.25)
    print("Wrote brand/profile-picture.png, brand/facebook-cover.png, brand/youtube-banner.png for «%s»" % name)


if __name__ == "__main__":
    main()
