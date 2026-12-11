"""Draws Game Master's artwork for Batocera's menu and the TV title screen.

Run after changing a title or color:  uv run --with pillow --with numpy python tools/make_art.py
Writes into batocera/art/ (menu art) and static/ (the title screen).
Everything is drawn from code and the Bungee font (batocera/art/, SIL Open Font License),
so there is no outside artwork to license.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "batocera" / "art"
FONT = str(ART / "Bungee-Regular.ttf")

# The look: deep purple night, gold metal letters, orange glow (same as the boot splash).
GOLD_STOPS = [(0.00, (255, 250, 210)), (0.30, (255, 214, 90)), (0.50, (196, 120, 20)),
              (0.53, (120, 60, 10)), (0.70, (240, 170, 40)), (1.00, (255, 236, 150))]
OUTLINE = (40, 14, 0, 255)
GLOW = (255, 120, 20, 255)
SKY_INNER, SKY_OUTER = (70, 20, 60), (6, 3, 12)


def gradient(height: int, top: int, bottom: int, stops) -> np.ndarray:
    """A vertical color ramp, one row per pixel, following the color stops."""
    rows = np.zeros((height, 3), dtype=np.float32)
    for y in range(height):
        p = min(max((y - top) / max(bottom - top, 1), 0), 1)
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= p <= p1:
                k = (p - p0) / (p1 - p0)
                rows[y] = [c0[i] + (c1[i] - c0[i]) * k for i in range(3)]
                break
    return rows


def metal(mask: Image.Image, top: int, bottom: int, outline_px: int, glow_px: int) -> Image.Image:
    """Gold metal fill, dark outline, top-edge shine and glow for any white-on-black mask."""
    w, h = mask.size
    fill = Image.fromarray(np.repeat(gradient(h, top, bottom, GOLD_STOPS)[:, None, :], w, axis=1).astype(np.uint8))
    outline = mask.filter(ImageFilter.MaxFilter(outline_px * 2 + 1)) if outline_px else mask
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if glow_px:
        layer.paste(GLOW, (0, 0), outline.filter(ImageFilter.GaussianBlur(glow_px)).point(lambda v: int(v * 0.85)))
    layer.paste(OUTLINE, (0, 0), outline)
    layer.paste(fill, (0, 0), mask)
    edge = ImageChops.subtract(mask, ImageChops.offset(mask, 0, max(2, outline_px // 2)))
    layer.paste((255, 255, 235, 255), (0, 0), edge.point(lambda v: int(v * 0.8)))
    return layer


def gold_text(text: str, size: int, glow: int = 24) -> Image.Image:
    font = ImageFont.truetype(FONT, size)
    l, t, r, b = font.getbbox(text)
    pad = glow * 2 + size // 10
    mask = Image.new("L", (r - l + pad * 2, b - t + pad * 2), 0)
    ImageDraw.Draw(mask).text((pad - l, pad - t), text, font=font, fill=255)
    return metal(mask, pad, pad + b - t, max(4, size // 18), glow)


def white_text(text: str, size: int) -> Image.Image:
    font = ImageFont.truetype(FONT, size)
    stroke = max(3, size // 15)
    l, t, r, b = font.getbbox(text, stroke_width=stroke)
    pad = size // 3
    layer = Image.new("RGBA", (r - l + pad * 2, b - t + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((pad - l, pad - t), text, font=font, fill=(240, 240, 255, 255),
                               stroke_width=stroke, stroke_fill=(20, 10, 40, 255))
    out = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    out.paste((120, 160, 255, 255), (0, 0), layer.split()[3].filter(ImageFilter.GaussianBlur(size // 6)).point(lambda v: int(v * 0.7)))
    out.alpha_composite(layer)
    return out


def sky(w: int, h: int, rays: bool = True, embers: int = 60) -> Image.Image:
    """Purple night with a sunburst and a few rising embers."""
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.sqrt(((xx - w / 2) / w) ** 2 + ((yy - h * 0.55) / h) ** 2)
    k = np.clip(1 - r * 1.6, 0, 1)[..., None]
    inner, outer = np.array(SKY_INNER, np.float32), np.array(SKY_OUTER, np.float32)
    img = Image.fromarray((outer + (inner - outer) * k).astype(np.uint8)).convert("RGBA")
    if rays:
        size = int(max(w, h) * 1.3)
        ray = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(ray)
        c = size / 2
        for i in range(18):
            a0 = i / 18 * 2 * math.pi
            a1 = a0 + math.pi / 18 * 0.8
            d.polygon([(c, c), (c + c * 1.5 * math.cos(a0), c + c * 1.5 * math.sin(a0)),
                       (c + c * 1.5 * math.cos(a1), c + c * 1.5 * math.sin(a1))], fill=(255, 150, 40, 46))
        ry, rx = np.mgrid[0:size, 0:size]
        fall = np.clip(1.15 - np.sqrt((rx - c) ** 2 + (ry - c) ** 2) / c, 0, 1) ** 1.4
        ray.putalpha(Image.fromarray((np.array(ray.split()[3], np.float32) * fall).astype(np.uint8)))
        img.alpha_composite(ray.filter(ImageFilter.GaussianBlur(3)), ((w - size) // 2, int(h * 0.55) - size // 2))
    rnd = random.Random(7)
    d = ImageDraw.Draw(img)
    for _ in range(embers):
        x, y, rr = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(1.2, 3.5) * w / 1920
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, rnd.randint(150, 220), 40, rnd.randint(120, 220)))
    return img


def trophy(w: int, h: int) -> Image.Image:
    """A gold trophy cup with "GM" on it: the Game Master's prize."""
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    cx = w / 2
    cup_top, cup_w = h * 0.08, w * 0.56
    cup_bottom = h * 0.52
    # cup: a bowl tapering to the stem
    d.polygon([(cx - cup_w / 2, cup_top), (cx + cup_w / 2, cup_top),
               (cx + cup_w * 0.34, cup_bottom), (cx - cup_w * 0.34, cup_bottom)], fill=255)
    d.ellipse([cx - cup_w * 0.34, cup_bottom - h * 0.08, cx + cup_w * 0.34, cup_bottom + h * 0.06], fill=255)
    # handles
    hw = max(6, int(w * 0.045))
    for side in (-1, 1):
        # A half ring centered just inside the cup's rim, so both ends join the cup.
        x0 = cx + side * (cup_w / 2 - w * 0.04)
        box = [x0 - w * 0.15, cup_top + h * 0.03, x0 + w * 0.15, cup_top + h * 0.29]
        d.arc(box, start=270 if side > 0 else 90, end=90 if side > 0 else 270, fill=255, width=hw)
    # stem, knot and two-step base
    d.rectangle([cx - w * 0.05, cup_bottom, cx + w * 0.05, h * 0.74], fill=255)
    d.ellipse([cx - w * 0.1, h * 0.62, cx + w * 0.1, h * 0.69], fill=255)
    d.rectangle([cx - w * 0.22, h * 0.74, cx + w * 0.22, h * 0.83], fill=255)
    d.rectangle([cx - w * 0.3, h * 0.83, cx + w * 0.3, h * 0.94], fill=255)
    pad = int(w * 0.06)
    big = Image.new("L", (w + pad * 2, h + pad * 2), 0)
    big.paste(mask, (pad, pad))
    cup = metal(big, pad + int(cup_top), pad + int(h * 0.94), max(4, w // 70), max(8, w // 30))
    # "GM" engraved on the cup
    font = ImageFont.truetype(FONT, int(cup_w * 0.32))
    text = Image.new("RGBA", cup.size, (0, 0, 0, 0))
    ImageDraw.Draw(text).text((pad + cx, pad + (cup_top + cup_bottom) / 2 - h * 0.02), "GM", font=font,
                              fill=(120, 60, 10, 230), anchor="mm")
    cup.alpha_composite(text)
    return cup


def fit(img: Image.Image, w: int, h: int) -> Image.Image:
    """Scale to fit inside w x h, centered on a transparent canvas."""
    k = min(w / img.width, h / img.height)
    small = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(small, ((w - small.width) // 2, (h - small.height) // 2))
    return out


def stacked(top: Image.Image, bottom: Image.Image, gap: int = 0) -> Image.Image:
    w = max(top.width, bottom.width)
    out = Image.new("RGBA", (w, top.height + bottom.height + gap), (0, 0, 0, 0))
    out.alpha_composite(top, ((w - top.width) // 2, 0))
    out.alpha_composite(bottom, ((w - bottom.width) // 2, top.height + gap))
    return out


def title_card(w: int, h: int, small: str, big: str) -> Image.Image:
    img = sky(w, h)
    words = stacked(white_text(small, 110), gold_text(big, 260, glow=30), gap=-40)
    img.alpha_composite(fit(words, int(w * 0.86), int(h * 0.7)), (int(w * 0.07), int(h * 0.15)))
    return img


def main() -> None:
    # The system in Batocera's menu ("Game Master"), sized like the theme's Ports art.
    system = ART / "system"
    system.mkdir(parents=True, exist_ok=True)
    sky(1280, 720).convert("RGB").save(system / "fanart.jpg", quality=90)
    fit(gold_text("GAME MASTER", 220, glow=20), 989, 360).save(system / "logo.png", optimize=True)
    fit(trophy(600, 600), 617, 278).save(system / "hardware.png", optimize=True)
    fit(trophy(420, 760), 431, 800).save(system / "character.png", optimize=True)

    # Game Master Jeopardy: the game's picture, logo (marquee) and thumbnail in the list.
    games = ART / "games"
    games.mkdir(parents=True, exist_ok=True)
    title_card(1280, 720, "GAME MASTER", "JEOPARDY!").convert("RGB").save(games / "jeopardy-image.png", optimize=True)
    fit(stacked(white_text("GAME MASTER", 90), gold_text("JEOPARDY!", 200, glow=16), gap=-30), 800, 300) \
        .save(games / "jeopardy-marquee.png", optimize=True)
    title_card(640, 360, "GAME MASTER", "JEOPARDY!").convert("RGB").save(games / "jeopardy-thumb.png", optimize=True)

    # Game Master Survey Showdown: the same three, with the name on two lines.
    survey_words = stacked(gold_text("SURVEY", 230, glow=24), gold_text("SHOWDOWN", 230, glow=24), gap=-50)
    for name, (w, h) in (("survey-image", (1280, 720)), ("survey-thumb", (640, 360))):
        card = sky(w, h)
        words = stacked(white_text("GAME MASTER", 110), survey_words, gap=-20)
        card.alpha_composite(fit(words, int(w * 0.86), int(h * 0.78)), (int(w * 0.07), int(h * 0.11)))
        card.convert("RGB").save(games / f"{name}.png", optimize=True)
    fit(stacked(white_text("GAME MASTER", 90), survey_words, gap=-20), 800, 300) \
        .save(games / "survey-marquee.png", optimize=True)

    # The title screen the TV shows before "Grab a controller", in layers that
    # static/title.js animates: the night sky, then each line of the title.
    # (The spinning sunburst and the embers are drawn by the page itself.)
    title = ROOT / "static" / "title"
    title.mkdir(exist_ok=True)
    sky(1920, 1080, rays=False, embers=0).convert("RGB").save(title / "sky.jpg", quality=88)
    white_text("GAME MASTER", 110).save(title / "game-master.png", optimize=True)
    gold_text("JEOPARDY!", 260, glow=30).save(title / "jeopardy.png", optimize=True)
    stacked(gold_text("SURVEY", 230, glow=30), gold_text("SHOWDOWN", 230, glow=30), gap=-50) \
        .save(title / "survey.png", optimize=True)
    print("art written")


if __name__ == "__main__":
    main()
