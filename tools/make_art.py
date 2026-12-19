"""Draws Game Master's artwork for Batocera's menu and the TV title screen.

Run after changing a title or color:
    uv run --with pillow --with numpy python tools/make_art.py
Writes into batocera/art/ (menu art) and static/title/ (the title screen).

Everything is drawn from code with free fonts (SIL Open Font License), so there
is no outside artwork to license. The look is the TV screens' own (static/styles.css):
a boardwalk at the shore on a December night, with a string of warm bulbs, and
painted signs in cream and red. The fonts are the same files the TV uses:
  Shrikhand      the GAMEMASTER name, on a red sign ringed in bulbs
  Alfa Slab One  the games' names: gold letters with a deep red edge. Each keeps a
                 nod to the show it parodies: PERIL! leans forward over a blue clue
                 board, and HOUSEHOLD QUARREL! arches out of an oval sign.
  League Gothic  the taglines, in tall narrow capitals
Challenge Casino's art is drawn by tools/casino_art.py, from the casino's own page,
and the trophy by tools/trophy_art.py, from the cabinet's drawing of it.
"""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "batocera" / "art"
FONTS = ROOT / "static" / "fonts"   # the app ships these for the TV, so one copy serves both
MARK = str(FONTS / "Shrikhand.ttf")
SLAB = str(FONTS / "AlfaSlabOne.ttf")
GOTHIC = str(FONTS / "LeagueGothic.ttf")

# The palette, as in static/styles.css (:root).
NIGHT_TOP = (27, 42, 68)
NIGHT = (14, 23, 38)
NIGHT_LOW = (10, 17, 29)
DEEP = (23, 35, 56)       # unplayed squares
LINE = (42, 58, 85)
CREAM = (244, 234, 213)
GOLD = (255, 196, 92)
BULB = (255, 227, 163)
RED = (200, 54, 61)
RED_EDGE = (229, 132, 127)
INK = (14, 23, 38)

QUIZ_BLUE = (22, 38, 150)        # the famous quiz show's board, a nod in Peril's art
QUIZ_BLUE_DARK = (14, 26, 110)

GM_WORD = "GAMEMASTER"   # one word, as decided for the party
PERIL_TAGLINE = "THE FAMOUS QUIZ GAME"
QUARREL_TAGLINE = "THE FAMOUS SURVEY GAME"
PERIL_LEAN = -0.16       # PERIL! leans forward this much (its slant over its height; 9° as on the TV, styles.css)
OVAL_TALL = 0.42         # Household Quarrel's oval: its height over the width of QUARREL!
OVAL_BULBS = 34          # bulbs around the oval's rim
WORDS_AT = 0.56          # where the middle of the two words sits, down the oval
BULB_EVERY = 0.034       # bulbs on a string: their spacing over the picture's width
BOARD_SOFTEN = 260       # a title backdrop's blur: its width over this, so it sits behind the logo


# ---------- shared helpers ----------

def font(name: str, size: int) -> ImageFont.FreeTypeFont:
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


def flat_text(text: str, face: str, size: int, rgb, outline=None, outline_px: int = 3) -> Image.Image:
    """Plain lettering with a thin outline, for taglines."""
    m = text_mask(text, face, size, pad=20)
    layer = Image.new("RGBA", m.size, (0, 0, 0, 0))
    layer.paste((outline or INK) + (255,), (0, 0), m.filter(ImageFilter.MaxFilter(outline_px * 2 + 1)))
    layer.paste(rgb + (255,), (0, 0), m)
    return layer.crop(layer.getbbox())


# ---------- the night and its lights ----------

def night(w: int, h: int, lights: bool = True, shore: bool = True) -> Image.Image:
    """The sky: deep blue, lighter at the top; the sea under a far-off row of
    boardwalk lights at the bottom; and a string of bulbs sagging across the top."""
    img = vertical_fill((w, h), [(0, NIGHT_TOP), (0.55, NIGHT), (1, NIGHT_LOW)]).convert("RGBA")
    if shore:
        sea(img, h * 0.74)
    img = vignette(img, 1.1, 0.45, cy=0.4)
    if lights:
        string_of_lights(img, h * 0.035, h * 0.05)
    return img


def sea(img: Image.Image, horizon: float) -> None:
    """Dark water below the horizon, a faint glow along it, and the far shore's lights,
    in uneven clusters, each with a broken, shimmering reflection on the water."""
    w, h = img.size
    water = vertical_fill((w, int(h - horizon)), [(0, (18, 28, 46)), (1, (6, 10, 18))]).convert("RGBA")
    img.alpha_composite(water, (0, int(horizon)))
    haze = Image.new("L", (w, h), 0)
    ImageDraw.Draw(haze).rectangle([0, horizon - h * 0.02, w, horizon + h * 0.004], fill=255)
    img.paste(GOLD + (255,), (0, 0), haze.filter(ImageFilter.GaussianBlur(h * 0.02)).point(lambda v: int(v * 0.12)))
    rnd = random.Random(12)
    glow, shimmer = Image.new("L", (w, h), 0), Image.new("L", (w, h), 0)
    g, sh = ImageDraw.Draw(glow), ImageDraw.Draw(shimmer)
    dots = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(dots)
    r = max(1.0, w / 1300)
    x = w * rnd.uniform(0.02, 0.08)
    while x < w * 0.97:
        for _ in range(rnd.randint(3, 9)):     # one cluster: a pier, a row of shops
            y = horizon - r * rnd.uniform(1, 3.5)
            g.ellipse([x - r * 5, y - r * 5, x + r * 5, y + r * 5], fill=210)
            yy = horizon + r * 3
            while yy < horizon + h * 0.1:      # its reflection: short dashes, sparser further down
                sh.line([(x + rnd.uniform(-r, r), yy), (x + rnd.uniform(-r, r), yy + r * 2)], fill=rnd.randint(60, 140),
                        width=max(1, int(r * 1.4)))
                yy += r * rnd.uniform(3, 6) * (1 + (yy - horizon) / (h * 0.05))
            d.ellipse([x - r, y - r, x + r, y + r], fill=(BULB if rnd.random() < 0.75 else CREAM) + (255,))
            x += w * rnd.uniform(0.006, 0.011)
        x += w * rnd.uniform(0.04, 0.12)        # dark stretch of shore
    img.paste(GOLD + (255,), (0, 0), glow.filter(ImageFilter.GaussianBlur(r * 3)).point(lambda v: int(v * 0.55)))
    img.paste(GOLD + (255,), (0, 0), shimmer.filter(ImageFilter.GaussianBlur(r * 0.8)).point(lambda v: int(v * 0.5)))
    img.alpha_composite(dots)


def string_of_lights(img: Image.Image, top: float, sag: float) -> None:
    """A wire across the whole width, sagging in the middle, with glowing bulbs along it."""
    w, h = img.size
    y_at = lambda x: top + sag * (1 - (2 * x / w - 1) ** 2)
    d = ImageDraw.Draw(img)
    d.line([(x, y_at(x)) for x in range(0, w + 1, max(1, w // 200))], fill=LINE + (255,), width=max(1, w // 900))
    step = w * BULB_EVERY
    r = max(2.0, w / 380)
    glow = Image.new("L", (w, h), 0)
    g = ImageDraw.Draw(glow)
    spots = [(step / 2 + i * step, y_at(step / 2 + i * step) + r * 1.4) for i in range(int(w / step) + 1)]
    for x, y in spots:
        g.ellipse([x - r * 3.4, y - r * 3.4, x + r * 3.4, y + r * 3.4], fill=255)
    img.paste(GOLD + (255,), (0, 0), glow.filter(ImageFilter.GaussianBlur(r * 2.4)).point(lambda v: int(v * 0.5)))
    for i, (x, y) in enumerate(spots):
        d.ellipse([x - r, y - r * 1.25, x + r, y + r * 1.25], fill=(CREAM if i % 3 == 1 else BULB) + (255,))


def bulb_row(d: ImageDraw.ImageDraw, x0: float, x1: float, y: float, r: float, glow: ImageDraw.ImageDraw) -> None:
    """Evenly spaced bulbs from x0 to x1 (for a sign's edge), with their glow drawn on glow."""
    n = max(2, int((x1 - x0) / (r * 5.2)))
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / n
        glow.ellipse([x - r * 2.6, y - r * 2.6, x + r * 2.6, y + r * 2.6], fill=255)
        d.ellipse([x - r, y - r, x + r, y + r], fill=BULB + (255,))


# ---------- GAMEMASTER: a red sign ringed in bulbs ----------

def gm_sign(size: int, bulbs: bool = True) -> Image.Image:
    """GAMEMASTER in Shrikhand, cream with a hard dark shadow, on a red sign with a
    cream rim, a dark gap, a gold outer rim, and a row of bulbs above and below."""
    m = text_mask(GM_WORD, MARK, size, pad=0)
    m = m.crop(m.getbbox())
    px, py = int(size * 0.55), int(size * (0.62 if bulbs else 0.34))
    rim = max(3, size // 14)
    sw, sh = m.width + px * 2, m.height + py * 2
    pad = rim * 4 + size // 3
    w, h = sw + pad * 2, sh + pad * 2
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    x0, y0, x1, y1 = pad, pad, pad + sw, pad + sh
    radius = size * 0.32
    halo = Image.new("L", (w, h), 0)
    ImageDraw.Draw(halo).rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=255)
    out.paste(GOLD + (255,), (0, 0), halo.filter(ImageFilter.GaussianBlur(size * 0.3)).point(lambda v: int(v * 0.35)))
    d.rounded_rectangle([x0 - rim * 3, y0 - rim * 3, x1 + rim * 3, y1 + rim * 3], radius=radius + rim * 3, fill=GOLD + (255,))
    d.rounded_rectangle([x0 - rim * 2, y0 - rim * 2, x1 + rim * 2, y1 + rim * 2], radius=radius + rim * 2, fill=INK + (255,))
    d.rounded_rectangle([x0 - rim, y0 - rim, x1 + rim, y1 + rim], radius=radius + rim, fill=CREAM + (255,))
    d.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=RED + (255,))
    if bulbs:
        glow = Image.new("L", (w, h), 0)
        g = ImageDraw.Draw(glow)
        r = size * 0.075
        bulb_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        b = ImageDraw.Draw(bulb_layer)
        for y in (y0 + py * 0.42, y1 - py * 0.42):
            bulb_row(b, x0 + px * 0.6, x1 - px * 0.6, y, r, g)
        out.paste(GOLD + (255,), (0, 0), glow.filter(ImageFilter.GaussianBlur(r * 1.6)).point(lambda v: int(v * 0.7)))
        out.alpha_composite(bulb_layer)
    tx, ty = x0 + px, y0 + py
    drop = max(2, int(size * 0.06))
    out.paste(INK + (255,), (tx + drop, ty + drop), m)
    out.paste(CREAM + (255,), (tx, ty), m)
    return out.crop(out.getbbox())


# ---------- the games' names: gold slab letters with a deep red edge ----------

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


def shear(img: Image.Image, amount: float) -> Image.Image:
    """Lean the letters forward."""
    w, h = img.size
    extra = int(abs(amount) * h)
    return img.transform((w + extra, h), Image.AFFINE, (1, amount, -extra if amount > 0 else 0, 0, 1, 0),
                         resample=Image.BICUBIC)


def arch(mask: Image.Image, bend: int) -> Image.Image:
    """Bend lettering into an arch: the middle rises, the ends stay put."""
    a = np.asarray(mask)
    h, w = a.shape
    out = np.zeros((h + bend, w), a.dtype)
    for x in range(w):
        dy = int(bend * (1 - (2 * x / w - 1) ** 2))
        out[bend - dy:bend - dy + h, x] = a[:, x]
    return Image.fromarray(out, "L")


def slab(text: str, size: int, lean: float = 0, bend: int = 0) -> Image.Image:
    """One line in gold Alfa Slab One with a dark outline and a deep red side, leaning
    forward by lean and arched by bend (pixels): the score bar's logo letters on the TV."""
    gold = [(0, (255, 236, 170)), (0.45, GOLD), (1, (240, 150, 40))]
    m = text_mask(text, SLAB, size)
    if bend:
        m = arch(m, bend)
    if lean:
        m = shear(m, lean)
    return extruded(m, gold, INK, max(4, size // 32), RED, (90, 14, 20), max(6, size // 14), 1, 1)


def game_logo(*lines: tuple[str, int]) -> Image.Image:
    """Lines (text, size) of slab letters, stacked and centered."""
    parts = [slab(text, size) for text, size in lines]
    gap = -int(lines[-1][1] * 0.08)
    w = max(p.width for p in parts)
    out = Image.new("RGBA", (w, sum(p.height for p in parts) + gap * (len(parts) - 1)), (0, 0, 0, 0))
    y = 0
    for p in parts:
        out.alpha_composite(p, ((w - p.width) // 2, y))
        y += p.height + gap
    return out


def peril_logo() -> Image.Image:
    """PERIL!, leaning forward like the famous quiz show's name."""
    return slab("PERIL!", 260, lean=PERIL_LEAN)


def quarrel_logo() -> Image.Image:
    """HOUSEHOLD over a big arched QUARREL!, spilling out of an oval, like the famous
    survey show's name; here the oval is a boardwalk sign: red, with a cream rim, a gold
    outer rim and a ring of bulbs."""
    big = slab("QUARREL!", 230, bend=26)
    small = slab("HOUSEHOLD", 120, bend=14)
    bw, bh = int(big.width * 0.86), int(big.width * OVAL_TALL)   # the letters run past the oval's sides
    w, h = big.width + 40, bh + 60
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ox, oy = (w - bw) // 2, 30
    def oval(inset: float, rgb) -> Image.Image:
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).ellipse([ox + inset, oy + inset, ox + bw - inset, oy + bh - inset], fill=255)
        out.paste(rgb + (255,), (0, 0), m)
        return m
    shadow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shadow).ellipse([ox, oy + 16, ox + bw, oy + bh + 16], fill=255)
    out.paste(INK + (255,), (0, 0), shadow.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.7)))
    oval(0, GOLD)
    oval(12, INK)
    oval(20, CREAM)
    inner = oval(32, RED)
    # bulbs around the inside of the rim
    glow = Image.new("L", (w, h), 0)
    g = ImageDraw.Draw(glow)
    bulbs = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    b = ImageDraw.Draw(bulbs)
    cx, cy, rx, ry, r = ox + bw / 2, oy + bh / 2, bw / 2 - 58, bh / 2 - 58, 10
    for i in range(OVAL_BULBS):
        t = 2 * np.pi * i / OVAL_BULBS
        x, y = cx + rx * np.cos(t), cy + ry * np.sin(t)
        g.ellipse([x - r * 2.6, y - r * 2.6, x + r * 2.6, y + r * 2.6], fill=255)
        b.ellipse([x - r, y - r, x + r, y + r], fill=BULB + (255,))
    out.paste(GOLD + (255,), (0, 0), ImageChops.multiply(glow.filter(ImageFilter.GaussianBlur(r * 1.6)), inner)
              .point(lambda v: int(v * 0.7)))
    out.alpha_composite(bulbs)
    # The two words as one block, centred in the oval (its middle a little high, as the eye expects).
    small = small.resize((int(bw * 0.62), int(small.height * bw * 0.62 / small.width)), Image.LANCZOS)
    big = big.resize((w, int(big.height * w / big.width)), Image.LANCZOS)
    gap = int(bh * 0.02)
    top = int(oy + bh * WORDS_AT - (small.height + gap + big.height) / 2)
    out.alpha_composite(small, ((w - small.width) // 2, top))
    out.alpha_composite(big, ((w - big.width) // 2, top + small.height + gap))
    return out


def tagline(text: str) -> Image.Image:
    return flat_text(text, GOTHIC, 90, CREAM, outline=INK, outline_px=4)


# ---------- the boards, soft, behind the logos ----------

def clue_board(w: int, h: int, lights: bool = True) -> Image.Image:
    """Peril's board, the famous quiz show's blue: a row of category squares over five
    rows of blue squares with gold amounts, under the string of lights."""
    img = night(w, h, lights=False, shore=False)
    d = ImageDraw.Draw(img)
    cols, rows = 6, 6
    mx, top, gap = w * 0.03, h * 0.1, w * 0.008
    cw, ch = (w - 2 * mx - gap * (cols - 1)) / cols, (h * 0.86 - top - gap * (rows - 1)) / rows
    money = font(SLAB, int(ch * 0.42))
    for c in range(cols):
        for r in range(rows):
            x0, y0 = mx + c * (cw + gap), top + r * (ch + gap)
            box = [x0, y0, x0 + cw, y0 + ch]
            if r == 0:
                d.rounded_rectangle(box, radius=ch * 0.1, fill=QUIZ_BLUE_DARK + (255,))
            else:
                d.rounded_rectangle(box, radius=ch * 0.1, fill=QUIZ_BLUE + (255,))
                d.text((x0 + cw / 2, y0 + ch / 2), f"${r * 200:,}", font=money, fill=GOLD + (255,), anchor="mm")
    img = vignette(img.filter(ImageFilter.GaussianBlur(w / BOARD_SOFTEN)), 1.3, 0.35)
    if lights:
        string_of_lights(img, h * 0.012, h * 0.03)
    return img


def answer_board(w: int, h: int, lights: bool = True) -> Image.Image:
    """Household Quarrel's board: two columns of answer signs, some turned up in cream,
    the rest deep blue with their number on a lit bulb."""
    img = night(w, h, lights=False, shore=False)
    d = ImageDraw.Draw(img)
    rows = 4
    mx, my, gx, gy = w * 0.06, h * 0.12, w * 0.025, h * 0.035
    bw, bh = (w - 2 * mx - gx) / 2, (h - 2 * my - gy * (rows - 1)) / rows
    up = {0, 2, 5}
    digits = font(SLAB, int(bh * 0.34))
    for col in range(2):
        for row in range(rows):
            n = col * rows + row
            x0, y0 = mx + col * (bw + gx), my + row * (bh + gy)
            box = [x0, y0, x0 + bw, y0 + bh]
            if n in up:
                d.rounded_rectangle(box, radius=bh * 0.12, fill=CREAM + (255,))
                d.rounded_rectangle([x0 + bw * 0.06, y0 + bh * 0.38, x0 + bw * 0.55, y0 + bh * 0.62], radius=bh * 0.08,
                                    fill=(190, 180, 160, 255))
                d.rounded_rectangle([x0 + bw * 0.8, y0 + bh * 0.25, x0 + bw * 0.94, y0 + bh * 0.75], radius=bh * 0.08,
                                    fill=RED + (255,))
            else:
                d.rounded_rectangle(box, radius=bh * 0.12, fill=DEEP + (255,), outline=(120, 96, 60, 255), width=max(2, w // 900))
                cx, cy, r = x0 + bw / 2, y0 + bh / 2, bh * 0.28
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BULB + (255,))
                d.text((cx, cy), str(n + 1), font=digits, fill=INK + (255,), anchor="mm")
    img = vignette(img.filter(ImageFilter.GaussianBlur(w / BOARD_SOFTEN)), 1.3, 0.35)
    if lights:
        string_of_lights(img, h * 0.012, h * 0.03)
    return img


# ---------- whole cards for the menu ----------

def darken(img: Image.Image, amount: float) -> Image.Image:
    shade = Image.new("RGBA", img.size, INK + (int(255 * amount),))
    return Image.alpha_composite(img.convert("RGBA"), shade)


def card(board: Image.Image, logo: Image.Image, line: str, logo_box: float, logo_at: float,
         shade: float = 0.45) -> Image.Image:
    w, h = board.size
    img = darken(board, shade)
    string_of_lights(img, h * 0.012, h * 0.03)   # after darkening, so the bulbs stay bright
    place(img, gm_sign(120), w * 0.42, h * 0.19, w / 2, h * 0.15)
    place(img, logo, w * 0.8, h * logo_box, w / 2, h * logo_at)
    place(img, tagline(line), w * 0.5, h * 0.07, w / 2, h * 0.88)
    return img


def peril_card(w: int, h: int) -> Image.Image:
    return card(clue_board(w, h, lights=False), peril_logo(), PERIL_TAGLINE, 0.42, 0.56, shade=0.2)   # lighter: the blue board is the nod


def quarrel_card(w: int, h: int) -> Image.Image:
    return card(answer_board(w, h, lights=False), quarrel_logo(), QUARREL_TAGLINE, 0.6, 0.56)


def marquee(logo: Image.Image) -> Image.Image:
    """The game's logo for the menu: the GAMEMASTER sign above the game's own logo, on clear."""
    gm = gm_sign(120)
    gm = gm.resize((int(logo.width * 0.5), int(gm.height * logo.width * 0.5 / gm.width)), Image.LANCZOS)
    gap = logo.height // 14
    out = Image.new("RGBA", (logo.width, gm.height + gap + logo.height), (0, 0, 0, 0))
    out.alpha_composite(gm, ((out.width - gm.width) // 2, 0))
    out.alpha_composite(logo, (0, gm.height + gap))
    return fit(out, 800, 300)


def main() -> None:
    # The system in Batocera's menu ("Game Master"), sized like the theme's Ports art.
    system = ART / "system"
    system.mkdir(parents=True, exist_ok=True)
    night(1280, 720).convert("RGB").save(system / "fanart.jpg", quality=90)
    fit(gm_sign(220), 989, 360).save(system / "logo.png", optimize=True)
    # The trophy beside it (character.png, hardware.png) is drawn by tools/trophy_art.py.

    # Each game: its picture, logo (marquee) and thumbnail in the menu's list.
    games = ART / "games"
    games.mkdir(parents=True, exist_ok=True)
    peril_card(1920, 1080).convert("RGB").save(games / "peril-image.png", optimize=True)
    peril_card(640, 360).convert("RGB").save(games / "peril-thumb.png", optimize=True)
    marquee(peril_logo()).save(games / "peril-marquee.png", optimize=True)
    quarrel_card(1920, 1080).convert("RGB").save(games / "quarrel-image.png", optimize=True)
    quarrel_card(640, 360).convert("RGB").save(games / "quarrel-thumb.png", optimize=True)
    marquee(quarrel_logo()).save(games / "quarrel-marquee.png", optimize=True)

    # The title screens the TV shows before "Grab a controller", in layers that
    # static/title.js animates: each game's backdrop, the GAMEMASTER sign, then the game's logo.
    title = ROOT / "static" / "title"
    title.mkdir(exist_ok=True)
    gm_sign(110).save(title / "game-master.png", optimize=True)
    clue_board(1920, 1080).convert("RGB").save(title / "peril-bg.jpg", quality=88)
    peril_logo().save(title / "peril.png", optimize=True)
    answer_board(1920, 1080).convert("RGB").save(title / "quarrel-bg.jpg", quality=88)
    quarrel_logo().save(title / "quarrel.png", optimize=True)
    print("art written")


if __name__ == "__main__":
    main()
