"""Versions of a finished video: another language (same images, new voice) and other formats (16:9, 1:1).

The pure parts live here (prompt, retiming, crop, caption and HUD layout); studio.py `traduire` and `format` run them.
Every version is a file beside export.mp4: export.en.mp4 + captions.en.vtt, export.16x9.mp4 + captions.16x9.vtt.
"""
import json
import math
import os
import re

LANGS = {"en": "anglais", "es": "espagnol"}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
TAG = {"16:9": "16x9", "1:1": "1x1"}
W, H = SIZES["9:16"]  # the vertical master
NARRATOR = "narrateur"

# ---------------------------------------------------------------- translation
FIT = (0.8, 1.25)   # a beat's images are sped up / slowed down within this; past it they are cut or held
REDO = (0.6, 1.6)   # past this the beat looks wrong: listed as a scene to re-render


def translate_prompt(lang, beats, dst):
    """Claude's brief: one translated line per beat, the hook kept strong, the characters' names kept."""
    lines = "\n".join("%d. %s%s" % (i + 1, "" if (b.get("speaker") or NARRATOR) == NARRATOR
                                    else b["speaker"].upper() + " : ", b["text"]) for i, b in enumerate(beats))
    return """Traduis en %s ce script de vidéo TikTok (style « Dans cette ville… »), sans poser de question.
Règles :
- exactement %d lignes, une par ligne numérotée ci-dessous, dans le même ordre (chaque ligne tombe sur la même image) ;
- la ligne 1 est l'accroche : garde-la aussi forte et naturelle dans la langue (pas du mot à mot) ;
- garde les noms des personnages tels quels (Jax reste Jax) ; ne remets pas le nom de qui parle en début de ligne ;
- une longueur proche de l'original (la voix doit tenir dans le même temps), ton oral, phrases courtes.
Écris seulement les lignes traduites, sans numéros, dans le fichier %s (UTF-8). Ne fais rien d'autre.

%s""" % (LANGS[lang], len(beats), dst, lines)


def read_translation(text, n):
    """The translated lines (numbers and a leading « NAME : » dropped); an error when it is not one per beat."""
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\s*\d+\s*[.)-]\s*", "", line).strip()
        line = re.sub(r"^[A-ZÀ-Ý][A-ZÀ-Ý'’\- ]{0,30}\s?:\s", "", line)
        if line:
            out.append(line)
    if len(out) != n:
        raise ValueError("la traduction a %d lignes au lieu de %d (une par réplique)" % (len(out), n))
    return out


def starts(beat_texts, times, duration):
    """(start, end) of every beat in the voice: its first word's time; the first beat starts at 0."""
    s, k = [], 0
    for t in beat_texts:
        s.append(0.0 if not s else times[min(k, len(times) - 1)][0])
        k += len(t.split())
    return list(zip(s, s[1:] + [duration]))


def retime(src, new, fps):
    """Per beat: (source start s, source length s, speed, frames out). The images of each source beat fill the new
    beat: sped up or slowed down within FIT, then cut (new beat shorter) or held on the last image (longer)."""
    out, f0 = [], 0
    for (a, b), (c, d) in zip(src, new):
        f1 = round(d * fps)
        speed = min(FIT[1], max(FIT[0], (d - c) / max(b - a, 1e-6)))
        out.append((a, b - a, speed, f1 - f0))
        f0 = f1
    return out


def misfits(src, new):
    """Beats whose new length is too far from the images' (numbered from 1)."""
    return [i + 1 for i, ((a, b), (c, d)) in enumerate(zip(src, new))
            if not REDO[0] <= (d - c) / max(b - a, 1e-6) <= REDO[1]]


def remap(t, src, new):
    """A time of the source video on the new one (inside its beat, proportionally)."""
    for (a, b), (c, d) in zip(src, new):
        if t < b:
            return c + (max(t, a) - a) * (d - c) / max(b - a, 1e-6)
    return new[-1][1] if new else t


# ---------------------------------------------------------------- formats: crop that follows the characters
WINDOW = {"16:9": (972, 1215), "1:1": (972, 972)}  # the part of the 1080x1920 image kept (then scaled)
FG = {"16:9": (864, 1080), "1:1": (1080, 1080)}     # where it goes in the new frame; the rest is the blurred image


def project(cam, p, w=W, h=H):
    """A world point on the rendered image (pixels), or None behind the camera. cam: the engine's bake "cam"
    (pos, target, roll, fov in degrees over the larger side, sx/sy lens shift as a share of it)."""
    sub = lambda a, b: [a[i] - b[i] for i in range(3)]
    dot = lambda a, b: sum(a[i] * b[i] for i in range(3))
    cross = lambda a, b: [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
    unit = lambda a: [x / (math.sqrt(dot(a, a)) or 1) for x in a]
    f = unit(sub(cam["target"], cam["pos"]))
    r = unit(cross(f, [0, 0, 1]))
    u = cross(r, f)
    v = sub(p, cam["pos"])
    z = dot(v, f)
    if z < 0.1:
        return None
    k = max(w, h) / 2 / math.tan(math.radians(cam["fov"]) / 2)
    x, y = dot(v, r) / z * k, -dot(v, u) / z * k
    c, s = math.cos(cam.get("roll", 0)), math.sin(cam.get("roll", 0))
    x, y = x * c - y * s, x * s + y * c
    big = max(w, h)
    return w / 2 + x - cam.get("sx", 0) * big, h / 2 + y + cam.get("sy", 0) * big


CHEST = 2.5  # studs above the feet: the middle of a Roblox character


def shots(bake, cast=None):
    """[(first frame, frames, (x, y) or None)] per shot of one rendered segment: the median of where its characters
    are on screen (cast: their names; else everyone but the extras x0, x1…)."""
    out, cur = [], None
    for n, fr in enumerate(bake["frames"]):
        if cur is None or fr.get("cut") != cur[0]:
            cur = [fr.get("cut"), n, []]
            out.append(cur)
        pts = []
        for name, a in fr["actors"].items():
            if not a.get("vis", True) or (cast and name not in cast) or (not cast and re.match(r"x\d+$", name)):
                continue
            q = project(fr["cam"], [a["loc"][0], a["loc"][1], a["loc"][2] + CHEST])
            if q and 0 <= q[0] <= W and 0 <= q[1] <= H:
                pts.append(q)
        if pts:
            cur[2].append((sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)))
    n = len(bake["frames"])
    res = []
    for i, (_, f0, pts) in enumerate(out):
        f1 = out[i + 1][1] if i + 1 < len(out) else n
        med = lambda xs: sorted(xs)[len(xs) // 2]
        res.append((f0, f1 - f0, (med([p[0] for p in pts]), med([p[1] for p in pts])) if pts else None))
    return res


def crop_at(fmt, center):
    """Top-left of the kept window, centred on the characters (the middle of the image when there are none)."""
    cw, ch = WINDOW[fmt]
    cx, cy = center or (W / 2, H / 2)
    return round(min(max(cx - cw / 2, 0), W - cw)), round(min(max(cy - ch / 2, 0), H - ch))


def crop_filter(fmt, windows):
    """ffmpeg filter: windows = [(first frame, (x, y))] in one clip; the blurred image behind where it does not fill."""
    def expr(k):
        e = str(windows[-1][1][k])
        for i in range(len(windows) - 2, -1, -1):  # piecewise constant: one window per shot, changed on the cut
            e = "if(lt(n\\,%d)\\,%d\\,%s)" % (windows[i + 1][0], windows[i][1][k], e)
        return e
    (cw, ch), (fw, fh), (ow, oh) = WINDOW[fmt], FG[fmt], SIZES[fmt]
    crop = "crop=%d:%d:%s:%s,scale=%d:%d,setsar=1" % (cw, ch, expr(0), expr(1), fw, fh)
    if (fw, fh) == (ow, oh):
        return crop
    return ("split[a][b];[a]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,boxblur=30:3,eq=brightness=-0.12"
            "[bg];[b]%s[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1" % (ow, oh, ow, oh, crop))


# ---------------------------------------------------------------- captions and HUD in each format's safe zone
SAFE = {"9:16": (0.10, 0.22, 0.05), "16:9": (0.06, 0.08, 0.06), "1:1": (0.08, 0.12, 0.06)}  # top, bottom, sides
CAPTION = {"9:16": (0.58, 1.0), "16:9": (0.80, 1.0), "1:1": (0.74, 1.0)}  # centre height, font size vs the master


def caption_box(fmt, font, lines=1):
    """(x0, y0, x1, y1) of a caption block of `lines` lines in `font` px (master size), in the format's pixels."""
    w, h = SIZES[fmt]
    y, k = CAPTION[fmt]
    tall = lines * font * k * 1.2
    side = SAFE[fmt][2] * w
    return side, h * y - tall / 2, w - side, h * y + tall / 2


def hud_box(fmt, box):
    """A HUD widget's (x, y, w, h) from the master moved into the format: scaled with the image, kept in the safe zone."""
    ow, oh = SIZES[fmt]
    x, y, w, h = box
    top, bottom, side = SAFE[fmt]
    s = oh / H
    s *= min(1, (ow * (1 - 2 * side)) / (w * s), (oh * (1 - top - bottom)) / (h * s))
    w2, h2 = w * s, h * s
    x2, y2 = ow / 2 + (x + w / 2 - W / 2) * s - w2 / 2, y * s
    x2 = min(max(x2, ow * side), ow * (1 - side) - w2)
    y2 = min(max(y2, oh * top), oh * (1 - bottom) - h2)
    return round(x2), round(y2), round(w2), round(h2)


def hud_rows(rows, fmt):
    """film.html HUD rows with their box moved into the format."""
    def move(m):
        x, y, w, h = hud_box(fmt, tuple(int(v) for v in m.groups()))
        return 'style="left: %dpx; top: %dpx; width: %dpx; height: %dpx"' % (x, y, w, h)
    return [re.sub(r'style="left: (\d+)px; top: (\d+)px; width: (\d+)px; height: (\d+)px"', move, r) for r in rows]


def cues(vtt):
    """[(t0, t1, speaker or None, text)] of a captions.vtt written by studio.vtt or style_ref2.vtt_phrases."""
    sec = lambda s: sum(float(p) * 60 ** i for i, p in enumerate(reversed(s.split(":"))))
    out = []
    for block in vtt.replace("\r", "").split("\n\n"):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            if "-->" in line:
                a, b = line.split("-->")
                body = lines[i + 1:]
                who = None
                if body and body[0].startswith("<c.qui>"):
                    who = re.sub(r"</?c[^>]*>", "", body.pop(0))
                out.append((sec(a.strip()), sec(b.split()[0]), who, " ".join(body)))
                break
    return out


def font_of(vtt):
    m = re.search(r"::cue \{[^}]*font-size: (\d+)px", vtt)
    return int(m.group(1)) if m else 92


def vtt_for(vtt, fmt, shift=None):
    """The captions file for a format: placed at its caption height, sizes scaled. shift: a time map (new video)."""
    y, k = CAPTION[fmt]
    out = re.sub(r"line:\d+%", "line:%d%%" % round(y * 100), vtt)
    if fmt != "9:16":  # the master's box is left of centre for the vertical apps' buttons only
        out = out.replace("position:47%", "position:50%")
    out = re.sub(r"font-size: (\d+)px", lambda m: "font-size: %dpx" % round(int(m.group(1)) * k), out)
    if shift:
        ts = lambda s: "%02d:%02d:%06.3f" % (s // 3600, s % 3600 // 60, s % 60)
        sec = lambda s: sum(float(p) * 60 ** i for i, p in enumerate(reversed(s.split(":"))))
        out = re.sub(r"(\d+:\d+:[\d.]+) --> (\d+:\d+:[\d.]+)",
                     lambda m: "%s --> %s" % (ts(shift(sec(m.group(1)))), ts(shift(sec(m.group(2))))), out)
    return out


def ass(vtt, fmt):
    """The captions as an ASS file for ffmpeg to burn in, in the house look (white, black outline, who speaks in yellow)."""
    w, h = SIZES[fmt]
    y, k = CAPTION[fmt]
    font = round(font_of(vtt) * k)
    t = lambda s: "%d:%02d:%05.2f" % (s // 3600, s % 3600 // 60, s % 60)
    side = SAFE[fmt][2] * w
    # 9:16: the apps' buttons take more on the right (score.SAFE: x 60-960)
    left, right = (60, 120) if fmt == "9:16" else (side, side)
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Arial Black,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,%d,2,5,%d,%d,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (w, h, font, max(3, font // 14), left, right)
    rows = []
    for a, b, who, text in cues(vtt):
        pill = "{\\fs%d\\c&H001AE1FF&}%s\\N{\\r}" % (round(font * 0.56), who.upper()) if who else ""
        # libass never breaks a word: shrink the cue whose longest word is wider than the box (0.8 em a capital)
        longest = max((len(x) for x in text.split()), default=1)
        fit = int((w - left - right) / (0.8 * longest))
        if fit < font:
            pill += "{\\fs%d}" % fit
        rows.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,{\\pos(%d,%d)}%s%s" % (t(a), t(b), round((left + w - right) / 2), round(h * y), pill,
                                                                       text.replace("\n", "\\N")))
    return head + "\n".join(rows) + "\n"
