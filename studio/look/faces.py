"""Cartoon faces for the « Cartoon 3D » style: big eyes, exaggerated expressions, drawn in code (no download).

    python studio/look/faces.py        writes studio/look/faces/<expression>.png (1024x1024, transparent)

Same layout as the engine's face decals (assets/generated/faces): the PNG is alpha-blended on the head's skin.
The look script (cartoon.py) maps every engine face name to one of these expressions (FACE_OF).
"""
import math
import os


HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "faces")
EXPRESSIONS = ("neutre", "choc", "rire", "colere", "peur", "gene")
# engine face names (bake "face") -> our expression; anything else -> neutre
FACE_OF = dict(neutral="neutre", blank="neutre", talk="neutre", sleep="neutre", smug="neutre", sus="neutre",
               happy="rire", joy="rire", grin="rire", love="rire", evil="rire",
               shock="choc", scream="choc", dizzy="choc",
               angry="colere", furious="colere",
               terror="peur", worried="peur", pain="peur", cry="peur", sob="peur", sad="peur", teary="peur",
               blushing="gene")

S = 2                      # drawn at 2x then downsized: smooth edges
INK = (22, 18, 24, 255)
WHITE = (255, 255, 255, 255)
IRIS = (74, 48, 30, 255)
MOUTH = (96, 22, 34, 255)
TONGUE = (232, 98, 110, 255)
BLUSH = (255, 110, 120, 120)
SWEAT = (140, 205, 255, 235)
EYES = ((350, 470), (674, 470))   # eye centres (left, right) in the 1024 layout


def _p(*v):
    return [c * S for c in v]


def eye(d, c, rx=130, ry=150, look=(0, 0), pupil=1.0, lid=0.0, lid_tilt=0.0):
    """White eye with ink ring, iris + pupil, two highlights. lid: 0..1 top lid closing, lid_tilt: angry slant."""
    x, y = c
    d.ellipse(_p(x - rx, y - ry, x + rx, y + ry), fill=WHITE, outline=INK, width=14 * S)
    ir = 78 * pupil
    ix, iy = x + look[0], y + 10 + look[1]
    d.ellipse(_p(ix - ir, iy - ir * 1.12, ix + ir, iy + ir * 1.12), fill=IRIS)
    d.ellipse(_p(ix - ir * 0.6, iy - ir * 0.68, ix + ir * 0.6, iy + ir * 0.68), fill=INK)
    d.ellipse(_p(ix - ir * 0.55, iy - ir * 0.8, ix - ir * 0.05, iy - ir * 0.3), fill=WHITE)
    d.ellipse(_p(ix + ir * 0.25, iy + ir * 0.2, ix + ir * 0.5, iy + ir * 0.45), fill=WHITE)
    if lid > 0:   # skin-coloured lid = transparent cut, drawn as a polygon erased then inked
        top = y - ry - 10
        edge = y - ry + 2 * ry * lid
        a, b = edge - lid_tilt, edge + lid_tilt
        d.polygon(_p(x - rx - 16, top, x + rx + 16, top, x + rx + 16, b, x - rx - 16, a), fill=(0, 0, 0, 0))
        d.line(_p(x - rx + 6, a, x + rx - 6, b), fill=INK, width=16 * S)


def brow(d, c, tilt=0.0, up=0.0, arc=18):
    """tilt > 0: inner end down (angry), < 0: inner end up (worried). Mirrored for the right eye."""
    x, y = c
    side = -1 if x < 512 else 1           # inner end is towards the middle
    y0 = y - 205 - up
    inner, outer = (x - side * 110, y0 + tilt), (x + side * 110, y0 - tilt)
    pts = [inner, ((inner[0] + outer[0]) / 2, (inner[1] + outer[1]) / 2 - arc), outer]
    d.line(_p(*[v for p in pts for v in p]), fill=INK, width=24 * S, joint="curve")


def closed_eye(d, c):
    """Laughing ^ eye."""
    x, y = c
    d.arc(_p(x - 105, y - 60, x + 105, y + 120), 200, 340, fill=INK, width=24 * S)


def blush(d, hatch=False):
    for x, _ in EYES:
        d.ellipse(_p(x - 95, 640, x + 95, 705), fill=BLUSH)
        if hatch:
            for k in (-40, 0, 40):
                d.line(_p(x + k - 12, 690, x + k + 12, 655), fill=(200, 60, 80, 200), width=7 * S)


def sweat(d, x=850, y=300, r=38):
    d.polygon(_p(x, y - 2.2 * r, x - r, y, x + r, y), fill=SWEAT)
    d.ellipse(_p(x - r, y - r, x + r, y + r), fill=SWEAT, outline=(60, 120, 190, 255), width=5 * S)


def mouth_smile(d, w=120, h=60, y=720):
    d.arc(_p(512 - w, y - h, 512 + w, y + h), 20, 160, fill=INK, width=18 * S)


def mouth_open(d, w, h, y=760, teeth=False, tongue=True):
    d.ellipse(_p(512 - w, y - h, 512 + w, y + h), fill=MOUTH, outline=INK, width=16 * S)
    if tongue:
        d.ellipse(_p(512 - w * 0.6, y + h * 0.15, 512 + w * 0.6, y + h * 0.95), fill=TONGUE)
    if teeth:
        d.rectangle(_p(512 - w * 0.75, y - h * 0.86, 512 + w * 0.75, y - h * 0.45), fill=WHITE)


def mouth_laugh(d, y=700):
    """Wide D mouth: flat top, round bottom."""
    w, h = 175, 165
    d.chord(_p(512 - w, y - h, 512 + w, y + h), 0, 180, fill=MOUTH, outline=INK, width=16 * S)
    d.rectangle(_p(512 - w * 0.8, y + 8, 512 + w * 0.8, y + 40), fill=WHITE)
    d.ellipse(_p(512 - 90, y + 80, 512 + 90, y + 160), fill=TONGUE)
    d.line(_p(512 - w, y, 512 + w, y), fill=INK, width=16 * S)


def mouth_wavy(d, y=760, w=110, amp=16):
    pts = [(512 - w + 2 * w * k / 48, y + amp * math.sin(k * math.pi / 8)) for k in range(49)]
    d.line(_p(*[v for p in pts for v in p]), fill=INK, width=16 * S, joint="curve")


def mouth_grit(d, y=760, w=130, h=50):
    d.rounded_rectangle(_p(512 - w, y - h, 512 + w, y + h), 30 * S, fill=WHITE, outline=INK, width=16 * S)
    d.line(_p(512 - w, y, 512 + w, y), fill=INK, width=8 * S)
    for k in (-1, 0, 1):
        d.line(_p(512 + k * w / 2.2, y - h, 512 + k * w / 2.2, y + h), fill=INK, width=7 * S)


def draw(expr):
    from PIL import Image, ImageDraw, ImageFilter   # here: the renderer (Blender's Python, no PIL) imports FACE_OF
    im = Image.new("RGBA", (1024 * S, 1024 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if expr == "neutre":
        for c in EYES:
            eye(d, c)
            brow(d, c)
        mouth_smile(d)
    elif expr == "choc":
        for c in EYES:
            eye(d, c, 150, 170, pupil=0.55)
            brow(d, c, up=40, arc=30)
        mouth_open(d, 75, 95, 790, tongue=False)
    elif expr == "rire":
        for c in EYES:
            closed_eye(d, c)
            brow(d, c, up=25)
        blush(d)
        mouth_laugh(d)
    elif expr == "colere":
        for c in EYES:
            eye(d, c, 125, 120, pupil=0.8, lid=0.32, lid_tilt=(28 if c[0] < 512 else -28))
            brow(d, c, tilt=55, up=-35, arc=0)
        mouth_grit(d)
    elif expr == "peur":
        for c in EYES:
            eye(d, c, 140, 165, pupil=0.45, look=(0, 12))
            brow(d, c, tilt=-40, up=30, arc=6)
        mouth_wavy(d, 790, 120, 18)
        sweat(d, 850, 300)
        sweat(d, 175, 360, 26)
    elif expr == "gene":
        for c in EYES:
            eye(d, c, 125, 140, look=(-42, 20), lid=0.18)
            brow(d, c, tilt=-25, up=10)
        blush(d, hatch=True)
        mouth_wavy(d, 770, 70, 10)
        sweat(d, 860, 310, 34)
    else:
        raise ValueError(expr)
    return im.resize((1024, 1024), Image.LANCZOS).filter(ImageFilter.SMOOTH)


def main():
    os.makedirs(OUT, exist_ok=True)
    for e in EXPRESSIONS:
        draw(e).save(os.path.join(OUT, e + ".png"), optimize=True)
    print("visages ->", OUT)


if __name__ == "__main__":
    main()
