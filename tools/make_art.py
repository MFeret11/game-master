"""Draws Game Master's artwork for Batocera's menu and the TV title screen.

Run after changing a title or color:
    uv run --with pillow --with numpy --with fonttools python tools/make_art.py
Writes into batocera/art/ (menu art) and static/title/ (the title screen).

Everything is drawn from code with free fonts (SIL Open Font License), so there
is no outside artwork to license:
  (all three in static/fonts/, the same files the TV screens use)
  Krona One     GAMEMASTER, white to blue with a soft glow
  Archivo Black Peril!: white letters with a deep blue edge, over a board of clue squares
  Alfa Slab One Household Quarrel!: gold slab letters bursting out of an oval, over a survey board
Each game is its own parody look; the shapes and lettering are our own.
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
KRONA = str(FONTS / "KronaOne.ttf")
ARCHIVO = str(FONTS / "ArchivoBlack.ttf")
SLAB = str(FONTS / "AlfaSlabOne.ttf")

OVAL_TALL = 0.42     # Household Quarrel's oval: its height over the width of QUARREL!
WORDS_AT = 0.56      # where the middle of the two words sits, down the oval
BOARD_SOFTEN = 900   # the clue board's blur: its width over this; just enough that it sits behind the logo
PERIL_TAGLINE = "THE FAMOUS QUIZ GAME"
QUARREL_TAGLINE = "THE FAMOUS SURVEY GAME"

NAVY = (6, 10, 60)
GOLD_TEXT = (255, 214, 90)
COOL = (143, 191, 255)   # the blue at the foot of GAMEMASTER, and its glow
# GAMEMASTER, as decided for the party: one word, letters spaced 0.12 of their size,
# white to 35 %, a cool white at 62 %, then blue; a glow 0.16 of the size, a 0.03 drop shadow.
GM_WORD = "GAMEMASTER"
GM_TRACKING, GM_GLOW, GM_DROP = 0.12, 0.16, 0.03
GM_FACE = [(0, (255, 255, 255)), (0.35, (255, 255, 255)), (0.62, (234, 241, 251)), (1, COOL)]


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


def flat_text(text: str, face: str, size: int, rgb, outline=NAVY, outline_px: int = 3) -> Image.Image:
    """Plain lettering with a thin outline, for taglines."""
    m = text_mask(text, face, size, pad=20)
    layer = Image.new("RGBA", m.size, (0, 0, 0, 0))
    layer.paste(outline + (255,), (0, 0), m.filter(ImageFilter.MaxFilter(outline_px * 2 + 1)))
    layer.paste(rgb + (255,), (0, 0), m)
    return layer.crop(layer.getbbox())


# ---------- Game Master: the wordmark ----------

def gamemaster_text(size: int) -> Image.Image:
    """GAMEMASTER in Krona One, as on the TV: widely spaced, white fading to a cool
    blue at the bottom, with a soft blue glow and a small dark shadow under it."""
    f = font(KRONA, size)
    track = GM_TRACKING * size
    widths = [f.getlength(ch) for ch in GM_WORD]
    pad = size
    l, t, r, b = f.getbbox(GM_WORD)
    w = int(sum(widths) + track * (len(GM_WORD) - 1)) + pad * 2
    h = b - t + pad * 2
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    x = pad
    for ch, cw in zip(GM_WORD, widths):
        d.text((x, pad - t), ch, font=f, fill=255)
        x += cw + track
    top, bottom = mask.getbbox()[1], mask.getbbox()[3]

    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    glow = mask.filter(ImageFilter.GaussianBlur(GM_GLOW * size / 2))
    out.paste(COOL + (255,), (0, 0), glow.point(lambda v: int(v * 0.45)))
    drop = int(round(GM_DROP * size))
    out.paste((0, 0, 0, 255), (0, 0), ImageChops.offset(mask, 0, drop).point(lambda v: int(v * 0.6)))
    face = Image.new("RGB", (w, h))
    face.paste(vertical_fill((w, bottom - top), GM_FACE), (0, top))
    out.paste(face, (0, 0), mask)
    return out.crop(out.getbbox())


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


# ---------- Peril!: a quiz-show board ----------

def clue_board(w: int, h: int) -> Image.Image:
    """Six columns of blue clue squares, a little soft, lit in the middle."""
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
    img = img.filter(ImageFilter.GaussianBlur(w / BOARD_SOFTEN))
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

    bw, bh = int(big.width * 0.86), int(big.width * OVAL_TALL)   # the letters run past the oval's sides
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

    # The two words as one block, centred in the oval (its middle a little high, as
    # the eye expects; WORDS_AT allows for the shadow padding under QUARREL!), so there
    # is no more empty oval under the words than over them.
    small = small.resize((int(bw * 0.62), int(small.height * bw * 0.62 / small.width)), Image.LANCZOS)
    big = big.resize((w, int(big.height * w / big.width)), Image.LANCZOS)
    gap = int(bh * 0.02)
    top = int(oy + bh * WORDS_AT - (small.height + gap + big.height) / 2)
    out.alpha_composite(small, ((w - small.width) // 2, top))
    out.alpha_composite(big, ((w - big.width) // 2, top + small.height + gap))
    return out


# ---------- whole cards for the menu ----------

def peril_card(w: int, h: int) -> Image.Image:
    img = clue_board(w, h)
    place(img, gamemaster_text(120), w * 0.42, h * 0.16, w / 2, h * 0.17)
    place(img, peril_logo(), w * 0.82, h * 0.5, w / 2, h * 0.52)
    place(img, flat_text(PERIL_TAGLINE, ARCHIVO, 60, GOLD_TEXT), w * 0.42, h * 0.06, w / 2, h * 0.84)
    return img


def quarrel_card(w: int, h: int) -> Image.Image:
    img = answer_board(w, h)
    place(img, gamemaster_text(120), w * 0.36, h * 0.13, w / 2, h * 0.1)
    place(img, quarrel_logo(), w * 0.86, h * 0.7, w / 2, h * 0.52)
    place(img, flat_text(QUARREL_TAGLINE, ARCHIVO, 60, GOLD_TEXT), w * 0.42, h * 0.055, w / 2, h * 0.92)
    return img


def marquee(logo: Image.Image) -> Image.Image:
    """The game's logo for the menu: GAMEMASTER above the game's own logo, on clear."""
    gm = gamemaster_text(120)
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
    fit(gamemaster_text(220), 989, 360).save(system / "logo.png", optimize=True)
    # The trophy beside it (character.png, hardware.png) is drawn by tools/trophy_art.py.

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

    # The title screens the TV shows before "Grab a controller", in layers that
    # static/title.js animates: each game's backdrop, GAMEMASTER, then the game's logo.
    title = ROOT / "static" / "title"
    title.mkdir(exist_ok=True)
    for old in ("sky.jpg", "survey.png"):
        (title / old).unlink(missing_ok=True)
    gamemaster_text(110).save(title / "game-master.png", optimize=True)
    clue_board(1920, 1080).convert("RGB").save(title / "peril-bg.jpg", quality=88)
    peril_logo().save(title / "peril.png", optimize=True)
    answer_board(1920, 1080).convert("RGB").save(title / "quarrel-bg.jpg", quality=88)
    quarrel_logo().save(title / "quarrel.png", optimize=True)
    print("art written")


if __name__ == "__main__":
    main()
