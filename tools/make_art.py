"""Draws Game Master's artwork for Batocera's menu and the TV title screen.

Run after changing a title or color:
    uv run --with pillow --with numpy --with fonttools python tools/make_art.py
Writes into batocera/art/ (menu art) and static/title/ (the title screen).

Everything is drawn from code with three free fonts in batocera/art/fonts/
(SIL Open Font License), so there is no outside artwork to license:
  Orbitron      GAME MASTER, pressed silver on black (matches the boot splash)
  Archivo Black Peril!: white letters with a deep blue edge, over a board of clue squares
  Alfa Slab One Household Quarrel!: gold slab letters bursting out of an oval, over a survey board
  Archivo Black Challenge Roulette: gold letters beside a game-show prize wheel
Each game is its own parody look; the shapes and lettering are our own.
"""

from __future__ import annotations

import io
import random
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "batocera" / "art"
FONTS = ART / "fonts"
ORBITRON = FONTS / "Orbitron[wght].ttf"   # variable font; drawn at its heaviest weight
ARCHIVO = str(FONTS / "ArchivoBlack-Regular.ttf")
SLAB = str(FONTS / "AlfaSlabOne-Regular.ttf")

PERIL_TAGLINE = "THE FAMOUS QUIZ GAME"
ROULETTE_TAGLINE = "CHALLENGE YOUR FOES"
WHEEL_COLORS = [(163, 18, 42), (23, 18, 28)]   # blood red and black, like the wheel on the TV (static/roulette.js)
WHEEL_GOLD = (184, 144, 31)
BULB_LIT, BULB_OFF = (255, 243, 196), (90, 68, 16)
QUARREL_TAGLINE = "THE FAMOUS SURVEY GAME"

NAVY = (6, 10, 60)
GOLD_TEXT = (255, 214, 90)
COOL = (150, 190, 255)   # the blue-white glow around the silver


# ---------- shared helpers ----------

@lru_cache(maxsize=None)
def orbitron_black() -> bytes:
    """Orbitron at weight 900. Pillow ignores a variable font's weight, so make a fixed one in memory."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    font = instantiateVariableFont(TTFont(ORBITRON), {"wght": 900})
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    if name == "orbitron":
        return ImageFont.truetype(io.BytesIO(orbitron_black()), size)
    return ImageFont.truetype(name, size)


def text_mask(text: str, face: str, size: int, pad: int = 60) -> Image.Image:
    f = font(face, size)
    l, t, r, b = f.getbbox(text)
    m = Image.new("L", (r - l + pad * 2, b - t + pad * 2), 0)
    ImageDraw.Draw(m).text((pad - l, pad - t), text, font=f, fill=255)
    return m


def blur(a: np.ndarray, radius: float) -> np.ndarray:
    img = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    return np.asarray(img.filter(ImageFilter.GaussianBlur(radius)), np.float32) / 255


def vertical_fill(size: tuple[int, int], stops) -> Image.Image:
    """A top-to-bottom color ramp following (position, rgb) stops."""
    w, h = size
    rows = np.zeros((h, 3), np.float32)
    for y in range(h):
        p = y / max(h - 1, 1)
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= p <= p1:
                k = (p - p0) / max(p1 - p0, 1e-6)
                rows[y] = [c0[i] + (c1[i] - c0[i]) * k for i in range(3)]
                break
    return Image.fromarray(np.repeat(rows[:, None], w, 1).astype(np.uint8), "RGB")


def vignette(img: Image.Image, strength: float, floor: float, cy: float = 0.5) -> Image.Image:
    """Darken toward the edges."""
    w, h = img.size
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.sqrt(((xx - w / 2) / w) ** 2 + ((yy - h * cy) / h) ** 2)
    k = np.clip(1.05 - r * strength, floor, 1)
    a = np.asarray(img.convert("RGBA"), np.float32)
    a[..., :3] *= k[..., None]
    return Image.fromarray(a.astype(np.uint8), "RGBA")


def fit(img: Image.Image, w: int, h: int) -> Image.Image:
    """Scale to fit inside w x h, centered on a transparent canvas."""
    k = min(w / img.width, h / img.height)
    small = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(small, ((w - small.width) // 2, (h - small.height) // 2))
    return out


def place(img: Image.Image, layer: Image.Image, box_w: float, box_h: float, cx: float, cy: float) -> None:
    """Scale layer to fit a box and center it on (cx, cy)."""
    k = min(box_w / layer.width, box_h / layer.height)
    layer = layer.resize((max(1, int(layer.width * k)), max(1, int(layer.height * k))), Image.LANCZOS)
    img.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def flat_text(text: str, face: str, size: int, rgb, outline=NAVY, outline_px: int = 3) -> Image.Image:
    """Plain lettering with a thin outline, for taglines."""
    m = text_mask(text, face, size, pad=20)
    layer = Image.new("RGBA", m.size, (0, 0, 0, 0))
    layer.paste(outline + (255,), (0, 0), m.filter(ImageFilter.MaxFilter(outline_px * 2 + 1)))
    layer.paste(rgb + (255,), (0, 0), m)
    return layer.crop(layer.getbbox())


# ---------- Game Master: pressed silver on black ----------

def pressed_silver(mask: Image.Image, glow: bool = True) -> Image.Image:
    """Metal that looks pressed out from behind: a rounded bulge, lit from the top left."""
    m = np.asarray(mask, np.float32) / 255
    w, h = mask.size
    k = max(h / 400, 0.4)   # bulge scales with the shape
    height = blur(m, 3 * k) * 0.5 + blur(m, 8 * k) * 0.8 + blur(m, 18 * k)
    gy, gx = np.gradient(height)
    nx, ny, nz = -gx * 14 / k, -gy * 14 / k, np.ones_like(height)
    n = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
    nx, ny, nz = nx / n, ny / n, nz / n
    light = np.array([-0.5, -0.7, 0.6])
    light /= np.linalg.norm(light)
    diffuse = np.clip(nx * light[0] + ny * light[1] + nz * light[2], 0, 1)
    half = light + np.array([0, 0, 1.0])
    half /= np.linalg.norm(half)
    spec = np.clip(nx * half[0] + ny * half[1] + nz * half[2], 0, 1) ** 60
    falloff = 1.12 - 0.3 * np.linspace(0, 1, h)[:, None]
    tone = 0.78 * (0.30 + 0.95 * diffuse) * falloff
    rgb = np.stack([tone * 0.95, tone * 0.98, tone * 1.05], -1) + spec[..., None]

    inside = np.asarray(mask.filter(ImageFilter.MaxFilter(5)), np.float32) / 255
    alpha = inside
    color = rgb * inside[..., None]
    if glow:
        g = blur(m, 30 * min(k, 1.0)) * 0.9   # a fixed-size glow, so big shapes don't glow past their edges
        alpha = np.maximum(inside, g * 0.85)
        color = color + (np.array(COOL, np.float32) / 255 * 0.55) * (1 - inside[..., None])
    rgba = np.dstack([np.clip(color, 0, 1) * 255, alpha * 255]).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def silver_text(text: str, size: int, glow: bool = True) -> Image.Image:
    return pressed_silver(text_mask(text, "orbitron", size, pad=size // 2), glow)


def night(w: int, h: int) -> Image.Image:
    """Black with a cool haze and a faint light streak, like the boot splash."""
    img = vignette(Image.new("RGB", (w, h), (26, 30, 42)), 1.5, 0.02)
    streak = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(streak)
    d.ellipse([w * 0.02, h / 2 - h * 0.012, w * 0.98, h / 2 + h * 0.012], fill=255)
    streak = streak.filter(ImageFilter.GaussianBlur(h * 0.02)).point(lambda v: int(v * 0.6))
    img.paste(COOL + (255,), (0, 0), streak)
    rnd = random.Random(7)
    d = ImageDraw.Draw(img)
    for _ in range(int(w * h / 30000)):
        x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(0.8, 2.2) * w / 1920
        d.ellipse([x - r, y - r, x + r, y + r], fill=(200, 215, 255, rnd.randint(60, 170)))
    return img


def trophy_mask(w: int, h: int) -> Image.Image:
    """The Game Master's prize: a cup on a stem and a two-step base, with "GM" cut into it."""
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    cx = w / 2
    cup_top, cup_w, cup_bottom = h * 0.08, w * 0.56, h * 0.52
    d.polygon([(cx - cup_w / 2, cup_top), (cx + cup_w / 2, cup_top),
               (cx + cup_w * 0.34, cup_bottom), (cx - cup_w * 0.34, cup_bottom)], fill=255)
    d.ellipse([cx - cup_w * 0.34, cup_bottom - h * 0.08, cx + cup_w * 0.34, cup_bottom + h * 0.06], fill=255)
    hw = max(6, int(w * 0.05))
    for side in (-1, 1):
        # a half ring centered just inside the rim, so both ends join the cup
        x0 = cx + side * (cup_w / 2 - w * 0.04)
        box = [x0 - w * 0.15, cup_top + h * 0.03, x0 + w * 0.15, cup_top + h * 0.29]
        d.arc(box, start=270 if side > 0 else 90, end=90 if side > 0 else 270, fill=255, width=hw)
    d.rectangle([cx - w * 0.05, cup_bottom, cx + w * 0.05, h * 0.74], fill=255)
    d.ellipse([cx - w * 0.1, h * 0.62, cx + w * 0.1, h * 0.69], fill=255)
    d.rectangle([cx - w * 0.22, h * 0.74, cx + w * 0.22, h * 0.83], fill=255)
    d.rectangle([cx - w * 0.3, h * 0.83, cx + w * 0.3, h * 0.94], fill=255)
    d.text((cx, (cup_top + cup_bottom) / 2 - h * 0.02), "GM", font=font("orbitron", int(cup_w * 0.3)),
           fill=60, anchor="mm")   # a shallow dip: the bulge drops there, so it reads as engraved
    pad = int(w * 0.18)   # room for the glow
    out = Image.new("L", (w + pad * 2, h + pad * 2), 0)
    out.paste(mask, (pad, pad))
    return out


# ---------- Peril!: a quiz-show board ----------

def clue_board(w: int, h: int) -> Image.Image:
    """Six columns of blue clue squares, softly out of focus, lit in the middle."""
    img = Image.new("RGBA", (w, h), (2, 4, 30, 255))
    d = ImageDraw.Draw(img)
    cols, rows = 6, 5
    gap = max(4, w // 128)
    cw, ch = (w - gap * (cols + 1)) / cols, (h - gap * (rows + 1)) / rows
    for c in range(cols):
        for r in range(rows):
            x0, y0 = gap + c * (cw + gap), gap + r * (ch + gap)
            d.rectangle([x0, y0, x0 + cw, y0 + ch], fill=(16, 30, 150, 255))
            d.rectangle([x0 + gap * 0.4, y0 + gap * 0.4, x0 + cw - gap * 0.4, y0 + ch * 0.45], fill=(30, 50, 180, 255))
    img = img.filter(ImageFilter.GaussianBlur(w / 256))
    return vignette(img, 1.5, 0.25)


def shear(img: Image.Image, amount: float) -> Image.Image:
    """Lean the letters forward."""
    w, h = img.size
    extra = int(abs(amount) * h)
    return img.transform((w + extra, h), Image.AFFINE, (1, amount, -extra if amount > 0 else 0, 0, 1, 0),
                         resample=Image.BICUBIC)


def extruded(mask: Image.Image, face_stops, outline_rgb, outline_px: int, side_front, side_back,
             depth: int, dx: int, dy: int) -> Image.Image:
    """Letters with a solid 3D side going down (and right), an outline, and a gradient face."""
    pad = depth + outline_px + 40
    w, h = mask.size[0] + pad * 2, mask.size[1] + pad * 2
    m = Image.new("L", (w, h), 0)
    m.paste(mask, (pad, pad))
    ol = m.filter(ImageFilter.MaxFilter(outline_px * 2 + 1))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = ImageChops.offset(ol, dx * depth + 10, dy * depth + 14).filter(ImageFilter.GaussianBlur(14))
    layer.paste((0, 0, 0, 255), (0, 0), shadow.point(lambda v: int(v * 0.6)))
    for i in range(depth, 0, -1):   # back to front, darker at the back
        k = i / depth
        col = tuple(int(side_front[j] * (1 - k) + side_back[j] * k) for j in range(3))
        layer.paste(col + (255,), (0, 0), ImageChops.offset(ol, dx * i, dy * i))
    layer.paste(outline_rgb + (255,), (0, 0), ol)
    layer.paste(vertical_fill((w, h), face_stops), (0, 0), m)
    edge = ImageChops.subtract(m, ImageChops.offset(m, 0, max(2, outline_px // 2)))
    layer.paste((255, 255, 255, 255), (0, 0), edge.point(lambda v: int(v * 0.7)))
    return layer.crop(layer.getbbox())


def peril_logo() -> Image.Image:
    face = [(0, (255, 255, 255)), (0.55, (225, 235, 255)), (1, (160, 185, 245))]
    return extruded(shear(text_mask("PERIL!", ARCHIVO, 260), -0.12), face, NAVY, 6,
                    (40, 70, 200), (6, 12, 70), 18, 1, 1)


# ---------- Household Quarrel!: a survey-show board ----------

def answer_board(w: int, h: int) -> Image.Image:
    """Two columns of numbered answer bars in gold frames, softly out of focus."""
    img = Image.new("RGBA", (w, h), (4, 12, 50, 255))
    d = ImageDraw.Draw(img)
    rows = 4
    mx, my, gx, gy = w * 0.06, h * 0.08, w * 0.03, h * 0.035
    bw, bh = (w - 2 * mx - gx) / 2, (h - 2 * my - gy * (rows - 1)) / rows
    frame = max(3, w // 320)
    for col in range(2):
        for row in range(rows):
            x0, y0 = mx + col * (bw + gx), my + row * (bh + gy)
            d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=bh * 0.12, fill=(230, 170, 40, 255))
            d.rounded_rectangle([x0 + frame, y0 + frame, x0 + bw - frame, y0 + bh - frame], radius=bh * 0.1,
                                fill=(20, 60, 170, 255))
            cx, cy, r = x0 + bw / 2, y0 + bh / 2, bh * 0.32
            d.ellipse([cx - r * 1.5, cy - r, cx + r * 1.5, cy + r], fill=(10, 30, 110, 255),
                      outline=(255, 255, 255, 255), width=max(2, frame - 1))
            d.text((cx, cy), str(col * rows + row + 1), font=font(ARCHIVO, int(bh * 0.45)),
                   fill=(255, 255, 255, 255), anchor="mm")
    img = img.filter(ImageFilter.GaussianBlur(w / 210))
    return vignette(img, 1.4, 0.3)


def arch(mask: Image.Image, bend: int) -> Image.Image:
    """Bend lettering into an arch: the middle rises, the ends stay put."""
    a = np.asarray(mask)
    h, w = a.shape
    out = np.zeros((h + bend, w), a.dtype)
    for x in range(w):
        dy = int(bend * (1 - (2 * x / w - 1) ** 2))
        out[bend - dy:bend - dy + h, x] = a[:, x]
    return Image.fromarray(out, "L")


def quarrel_logo() -> Image.Image:
    """HOUSEHOLD over a big arched QUARREL! in gold slab letters, spilling out of a gold-rimmed oval."""
    gold = [(0, (255, 248, 200)), (0.4, (255, 210, 50)), (1, (235, 125, 10))]
    red_edge = dict(outline_rgb=(150, 10, 10), side_front=(200, 30, 20), side_back=(90, 0, 0))
    big = extruded(arch(text_mask("QUARREL!", SLAB, 230), 26), gold, outline_px=8, depth=14, dx=0, dy=1, **red_edge)
    small = extruded(arch(text_mask("HOUSEHOLD", SLAB, 120), 14), gold, outline_px=5, depth=8, dx=0, dy=1, **red_edge)

    bw, bh = int(big.width * 0.86), int(big.width * 0.5)   # the letters run past the oval's sides
    w, h = big.width + 40, bh + 60
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ox, oy = (w - bw) // 2, 30
    rim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(rim).ellipse([ox, oy, ox + bw, oy + bh], fill=255)
    out.paste((0, 0, 20, 255), (0, 0), ImageChops.offset(rim, 0, 16).filter(ImageFilter.GaussianBlur(18))
              .point(lambda v: int(v * 0.6)))
    out.paste(vertical_fill((w, h), [(0, (255, 236, 150)), (0.5, (220, 140, 20)), (1, (255, 220, 110))]),
              (0, 0), rim)
    inner = Image.new("L", (w, h), 0)
    ImageDraw.Draw(inner).ellipse([ox + 22, oy + 22, ox + bw - 22, oy + bh - 22], fill=255)
    out.paste(vertical_fill((w, h), [(0, (14, 30, 90)), (1, (3, 8, 34))]), (0, 0), inner)
    # a warm glow behind the words
    glow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glow).ellipse([w * 0.25, h * 0.3, w * 0.75, h * 0.75], fill=255)
    glow = ImageChops.multiply(glow.filter(ImageFilter.GaussianBlur(h * 0.12)), inner)
    out.paste((255, 200, 110, 255), (0, 0), glow.point(lambda v: int(v * 0.45)))

    place(out, small, bw * 0.62, bh * 0.24, w / 2, oy + bh * 0.3)
    place(out, big, w, bh * 0.48, w / 2, oy + bh * 0.6)
    return out


# ---------- Challenge Roulette: a game-show wheel ----------

def wheel(size: int, slices: int = 24) -> Image.Image:
    """The roulette wheel: red and black slices with gold seams, a gold rim of
    bulbs (every other one lit) and a black hub, lit from the top left."""
    k = 4   # draw big, then shrink, for smooth edges
    s = size * k
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rim = s * 0.035
    box = [rim, rim, s - rim, s - rim]
    for i in range(slices):
        a0 = -90 + i * 360 / slices
        d.pieslice(box, a0, a0 + 360 / slices, fill=WHEEL_COLORS[i % len(WHEEL_COLORS)] + (255,),
                   outline=(255, 210, 63, 150), width=int(s * 0.003))
    d.ellipse([rim / 2, rim / 2, s - rim / 2, s - rim / 2], outline=WHEEL_GOLD + (255,), width=int(rim))
    # Bulbs on the rim, the lit ones with a soft glow.
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    bulbs, ring, br = 32, s / 2 - rim / 2, rim * 0.42
    for i in range(bulbs):
        a = np.radians(i * 360 / bulbs)
        x, y = s / 2 + np.cos(a) * ring, s / 2 + np.sin(a) * ring
        lit = i % 2 == 0
        d.ellipse([x - br, y - br, x + br, y + br], fill=(BULB_LIT if lit else BULB_OFF) + (255,))
        if lit:
            gd.ellipse([x - br * 2.4, y - br * 2.4, x + br * 2.4, y + br * 2.4], fill=(255, 210, 63, 150))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(br * 1.2)))
    hub = s * 0.09
    d = ImageDraw.Draw(img)
    d.ellipse([s / 2 - hub, s / 2 - hub, s / 2 + hub, s / 2 + hub], fill=(23, 18, 28, 255),
              outline=(255, 210, 63, 255), width=int(s * 0.012))
    shade = Image.new("L", (s, s), 0)
    ImageDraw.Draw(shade).ellipse([s * 0.05, s * 0.05, s * 0.7, s * 0.7], fill=60)
    shade = shade.filter(ImageFilter.GaussianBlur(s * 0.08))
    light = Image.new("RGBA", (s, s), (255, 255, 255, 0))
    light.putalpha(ImageChops.multiply(shade, img.getchannel("A")))
    img.alpha_composite(light)
    return img.resize((size, size), Image.LANCZOS)


def roulette_logo() -> Image.Image:
    """CHALLENGE over ROULETTE: chunky gold letters with a deep navy edge."""
    lines = [flat_text(word, ARCHIVO, 220, GOLD_TEXT, outline=NAVY, outline_px=12) for word in ("CHALLENGE", "ROULETTE")]
    w = max(l.width for l in lines)
    gap = 20
    out = Image.new("RGBA", (w, sum(l.height for l in lines) + gap), (0, 0, 0, 0))
    y = 0
    for l in lines:
        out.alpha_composite(l, ((w - l.width) // 2, y))
        y += l.height + gap
    return out


def roulette_card(w: int, h: int) -> Image.Image:
    img = vignette(night(w, h), 1.2, 0.3)
    big = wheel(int(h * 1.15))
    # A red glow behind the wheel, like its heartbeat on the TV.
    red = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx, cy, rr = w * 0.62 + big.width / 2, h * 0.5, big.width * 0.62
    ImageDraw.Draw(red).ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(220, 20, 50, 140))
    img.alpha_composite(red.filter(ImageFilter.GaussianBlur(h * 0.08)))
    img.alpha_composite(big, (int(w * 0.62), int(h * 0.5 - big.height / 2)))
    place(img, silver_text("GAME MASTER", 120), w * 0.36, h * 0.12, w * 0.33, h * 0.17)
    place(img, roulette_logo(), w * 0.58, h * 0.5, w * 0.33, h * 0.5)
    place(img, flat_text(ROULETTE_TAGLINE, ARCHIVO, 60, GOLD_TEXT), w * 0.4, h * 0.06, w * 0.33, h * 0.84)
    return img


def roulette_art(games: Path) -> None:
    roulette_card(1280, 720).convert("RGB").save(games / "roulette-image.png", optimize=True)
    roulette_card(640, 360).convert("RGB").save(games / "roulette-thumb.png", optimize=True)
    marquee(roulette_logo()).save(games / "roulette-marquee.png", optimize=True)


# ---------- whole cards for the menu ----------

def peril_card(w: int, h: int) -> Image.Image:
    img = clue_board(w, h)
    place(img, silver_text("GAME MASTER", 120), w * 0.42, h * 0.16, w / 2, h * 0.17)
    place(img, peril_logo(), w * 0.82, h * 0.5, w / 2, h * 0.52)
    place(img, flat_text(PERIL_TAGLINE, ARCHIVO, 60, GOLD_TEXT), w * 0.42, h * 0.06, w / 2, h * 0.84)
    return img


def quarrel_card(w: int, h: int) -> Image.Image:
    img = answer_board(w, h)
    place(img, silver_text("GAME MASTER", 120), w * 0.36, h * 0.13, w / 2, h * 0.1)
    place(img, quarrel_logo(), w * 0.86, h * 0.7, w / 2, h * 0.52)
    place(img, flat_text(QUARREL_TAGLINE, ARCHIVO, 60, GOLD_TEXT), w * 0.42, h * 0.055, w / 2, h * 0.92)
    return img


def marquee(logo: Image.Image) -> Image.Image:
    """The game's logo for the menu: GAME MASTER above the game's own logo, on clear."""
    gm = silver_text("GAME MASTER", 120)
    gm = gm.resize((int(logo.width * 0.5), int(gm.height * logo.width * 0.5 / gm.width)), Image.LANCZOS)
    gm = gm.crop(gm.getbbox())
    gap = logo.height // 12
    out = Image.new("RGBA", (logo.width, gm.height + gap + logo.height), (0, 0, 0, 0))
    out.alpha_composite(gm, ((out.width - gm.width) // 2, 0))
    out.alpha_composite(logo, (0, gm.height + gap))
    return fit(out, 800, 300)


def main() -> None:
    # The system in Batocera's menu ("Game Master"), sized like the theme's Ports art.
    system = ART / "system"
    system.mkdir(parents=True, exist_ok=True)
    night(1280, 720).convert("RGB").save(system / "fanart.jpg", quality=90)
    fit(silver_text("GAME MASTER", 220), 989, 360).save(system / "logo.png", optimize=True)
    cup = pressed_silver(trophy_mask(600, 600))
    fit(cup, 617, 278).save(system / "hardware.png", optimize=True)
    fit(pressed_silver(trophy_mask(420, 760)), 431, 800).save(system / "character.png", optimize=True)

    # Each game: its picture, logo (marquee) and thumbnail in the menu's list.
    games = ART / "games"
    games.mkdir(parents=True, exist_ok=True)
    for old in games.glob("survey-*.png"):
        old.unlink()
    peril_card(1280, 720).convert("RGB").save(games / "peril-image.png", optimize=True)
    peril_card(640, 360).convert("RGB").save(games / "peril-thumb.png", optimize=True)
    marquee(peril_logo()).save(games / "peril-marquee.png", optimize=True)
    quarrel_card(1280, 720).convert("RGB").save(games / "quarrel-image.png", optimize=True)
    quarrel_card(640, 360).convert("RGB").save(games / "quarrel-thumb.png", optimize=True)
    marquee(quarrel_logo()).save(games / "quarrel-marquee.png", optimize=True)
    roulette_art(games)

    # The title screens the TV shows before "Grab a controller", in layers that
    # static/title.js animates: each game's backdrop, GAME MASTER, then the game's logo.
    title = ROOT / "static" / "title"
    title.mkdir(exist_ok=True)
    for old in ("sky.jpg", "survey.png"):
        (title / old).unlink(missing_ok=True)
    silver_text("GAME MASTER", 110).save(title / "game-master.png", optimize=True)
    clue_board(1920, 1080).convert("RGB").save(title / "peril-bg.jpg", quality=88)
    peril_logo().save(title / "peril.png", optimize=True)
    answer_board(1920, 1080).convert("RGB").save(title / "quarrel-bg.jpg", quality=88)
    quarrel_logo().save(title / "quarrel.png", optimize=True)
    print("art written")


if __name__ == "__main__":
    main()
