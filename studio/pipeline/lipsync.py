"""Lip sync and per-line expressions for the characters who speak (dialogue scripts).

    python studio/pipeline/lipsync.py <clip folder>      write <clip>/lipsync.json and the faces it uses
    python studio/pipeline/lipsync.py --faces <folder>   only draw the faces (+ catalog.json) there

Mouth: five visemes (X closed, A open, E wide, O round, U pucker = also M/B/P), read from the letters of each word
and spread over its aligned time (timings.json), closed where the voice track (audio/vo.wav) is silent. Rhubarb Lip
Sync is used instead of the letters when it is installed (`rhubarb` on PATH or RHUBARB=<exe>); nothing to install.
Expression: one per line (neutre, choc, rire, colere, peur, gene, triste) from its words and punctuation; with
STUDIO_LIPSYNC_CLAUDE=1 Claude picks them (the rules stay the fallback). Eyes blink at random (seeded per character).
Faces are our own drawings (Roblox classic look, 1024 px transparent decals): one PNG per expression x eyes x viseme.
The engine reads lipsync.json (patch engine/patches/02-lipsync.patch): while a character speaks, its face is ours.
STUDIO_LIPSYNC=0 turns the step off.
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import unicodedata
import wave

import dialogue as D

EXPRS = {"neutre": "Neutre", "choc": "Choc", "rire": "Rire", "colere": "Colère", "peur": "Peur", "gene": "Gêne",
         "triste": "Triste"}
VISEMES = {"X": "bouche fermée", "A": "A / grande ouverte", "E": "E, I / large", "O": "O / ronde",
           "U": "U, M, B, P / lèvres serrées"}
FPS = 24          # the engine's frame rate (plan_story.FPS)
TAIL = 0.35       # the expression stays this long after a line, mouth closed
SILENT = 0.08     # voice level (0-1, from the loudest 5 %) under which the mouth closes

# ------------------------------------------------------------------ text -> visemes
# longest first; "" = a silent letter group
_RULES = [("eaux", "O"), ("eau", "O"), ("ain", "E"), ("ein", "E"), ("oin", "UE"), ("qu", ""), ("gu", ""),
          ("ou", "U"), ("où", "U"), ("oû", "U"), ("oi", "UA"), ("oy", "UA"), ("au", "O"), ("eu", "O"), ("œu", "O"),
          ("an", "A"), ("am", "A"), ("en", "A"), ("em", "A"), ("on", "O"), ("om", "O"), ("in", "E"), ("im", "E"),
          ("ai", "E"), ("ei", "E"), ("œ", "O"),
          ("a", "A"), ("à", "A"), ("â", "A"), ("e", "E"), ("é", "E"), ("è", "E"), ("ê", "E"), ("ë", "E"),
          ("i", "E"), ("î", "E"), ("ï", "E"), ("y", "E"), ("o", "O"), ("ô", "O"), ("u", "U"), ("û", "U"), ("ü", "U"),
          ("m", "U"), ("b", "U"), ("p", "U")]


def visemes(word):
    """Mouth shapes of one French word, in order, repeats merged: "maman" -> U A U A, "bonjour" -> U O U."""
    w = re.sub(r"[^a-zàâäçéèêëîïôöùûüÿœ]", "", word.lower())
    if len(w) > 4 and w.endswith("ent"):
        w = w[:-3]  # verbs in -ent: the ending is silent (shortcut: also cuts "souvent"; fine for a mouth)
    elif re.search(r"[aeiouyàâéèêîôûœ].*(e|es)$", w):
        w = re.sub(r"(e|es)$", "", w)  # final mute e ("je", "le", "des" keep theirs: their only vowel)
    out, i = [], 0
    while i < len(w):
        for pat, v in _RULES:
            if w.startswith(pat, i):
                if pat in ("an", "am", "en", "em", "on", "om", "in", "im") and i + len(pat) < len(w) \
                        and w[i + len(pat)] in "aeiouyéèêh" + pat[-1]:
                    continue  # "ami", "bonne": the vowel is not nasal, the consonant is read on its own
                out += [c for c in v if not out or out[-1] != c]
                i += len(pat)
                break
        else:
            i += 1
    return out or ["X"]


# ------------------------------------------------------------------ text -> expression
_WORDS = {
    "rire": ["haha", "hihi", "hahaha", "mdr", "lol", "trop drôle", "trop marrant", "je rigole", "génial", "trop bien",
             "youpi", "ouais", "super", "j'adore", "trop fort"],
    "colere": ["arrête", "tais-toi", "dégage", "idiot", "imbécile", "nul", "marre", "énerve", "furieux", "grr",
               "ça suffit", "menteur", "menteuse", "va-t'en", "sors", "punition", "puni", "interdit"],
    "peur": ["au secours", "peur", "à l'aide", "fuyez", "cours", "monstre", "fantôme", "aah", "aaah", "terrible",
             "on va mourir", "sauvez", "cachez", "danger"],
    "choc": ["quoi", "hein", "impossible", "c'est pas vrai", "pas possible", "oh non", "waouh", "wow", "incroyable",
             "sérieux", "comment", "mais enfin", "attends", "non mais"],
    "gene": ["euh", "heu", "hum", "désolé", "désolée", "pardon", "oups", "je sais pas", "rien", "bah", "enfin bref",
             "c'est-à-dire", "pas moi", "c'est pas moi", "avouer", "j'avoue"],
    "triste": ["triste", "pleure", "snif", "seul", "seule", "perdu", "dommage", "personne", "jamais", "malade", "adieu",
               "manque", "pardonne"],
}
_ORDER = ["colere", "peur", "choc", "rire", "triste", "gene"]  # ties go to the first


def expression(text):
    """One of EXPRS for a line, from its words and punctuation."""
    t = " " + re.sub(r"\s+", " ", text.lower().replace("’", "'")) + " "
    score = {k: 0.0 for k in _ORDER}
    for k, words in _WORDS.items():
        for w in words:
            if re.search(r"(?<![\w'])" + re.escape(w) + r"(?![\w])", t):
                score[k] += 1
    if re.search(r"\?\s*!|!\s*\?", t):
        score["choc"] += 1.5
    if "!!" in t or re.search(r"\b[A-ZÉÈ]{4,}\b", text):
        score["colere"] += 0.6
    if "…" in t or "..." in t:
        score["gene"] += 0.6
    best = max(_ORDER, key=lambda k: score[k])
    return best if score[best] > 0 else "neutre"


def expressions_by_claude(texts):
    """Optional: Claude picks the expression of each line (STUDIO_LIPSYNC_CLAUDE=1). None when it fails."""
    exe = shutil.which("claude")
    if not exe:
        return None
    prompt = ("Pour chaque réplique ci-dessous, choisis l'expression du visage parmi : %s. Réponds seulement par une "
              "liste JSON de mots, une par réplique, dans l'ordre.\n%s" % (", ".join(EXPRS), json.dumps(texts, ensure_ascii=False)))
    try:
        r = subprocess.run([exe, "-p", prompt], capture_output=True, text=True, encoding="utf-8", timeout=180,
                           stdin=subprocess.DEVNULL)
        out = json.loads(re.search(r"\[.*\]", r.stdout, re.S).group(0))
    except Exception:
        return None
    return [e if e in EXPRS else expression(t) for e, t in zip(out, texts)] if len(out) == len(texts) else None


# ------------------------------------------------------------------ faces (drawn here, nothing copied)
INK, WHITE, MOUTH, TONGUE, BLUSH = (22, 22, 22, 255), (255, 255, 255, 255), (92, 18, 34, 255), (238, 110, 130, 255), \
    (240, 120, 140, 110)
S = 2  # drawn at 2x then reduced: smooth edges


def _eye_layer(cx, cy, rx, ry, px, py, pr, lid, lid_tilt, Image, ImageDraw):
    """One open eye: outlined white, pupil, top cut by a lid line (lid: 0 open .. 1 shut, tilt: inner side lower)."""
    W = 1024 * S
    lay = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    o = 11 * S
    d.ellipse([cx - rx - o, cy - ry - o, cx + rx + o, cy + ry + o], fill=INK)
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=WHITE)
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=INK)
    if lid > 0:
        y = cy - ry + 2 * ry * lid
        y0, y1 = y + lid_tilt * ry, y - lid_tilt * ry      # x left, x right
        mask = Image.new("L", (W, W), 255)
        ImageDraw.Draw(mask).polygon([(cx - rx - 2 * o, -1), (cx + rx + 2 * o, -1), (cx + rx + 2 * o, y1),
                                      (cx - rx - 2 * o, y0)], fill=0)
        a = lay.getchannel("A")
        lay.putalpha(Image.composite(a, Image.new("L", (W, W), 0), mask))
        d = ImageDraw.Draw(lay)
        d.line([(cx - rx - o, y0), (cx + rx + o, y1)], fill=INK, width=14 * S)
    return lay


def _arc(d, box, a0, a1, width):
    d.arc([v * S for v in box], a0, a1, fill=INK, width=width * S)


def draw_face(expr, vis, blink=False):
    """The 1024 px decal of an expression, eyes open or shut, mouth on a viseme."""
    from PIL import Image, ImageDraw
    W = 1024 * S
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    L, R, EY = 346, 678, 482                           # eye centres (decal pixels)
    big = expr in ("choc", "peur")
    rx, ry = (150, 136) if big else (138, 118)
    pr = 26 if big else 40
    look = {"gene": (-48, 10), "triste": (0, 34), "peur": (0, -6)}.get(expr, (0, 0))
    lid = {"colere": 0.22, "triste": 0.26, "gene": 0.2}.get(expr, 0.0)
    tilt = {"colere": 0.28, "triste": -0.25}.get(expr, 0.0)
    if expr == "gene":
        for cx in (L - 20, R + 20):                    # blush
            d.ellipse([(cx - 90) * S, (EY + 150) * S, (cx + 90) * S, (EY + 205) * S], fill=BLUSH)
    for side, cx in ((-1, L), (1, R)):
        if blink or expr == "rire":
            if expr == "rire":                         # happy closed eyes: ^ ^
                _arc(d, [cx - 95, EY - 40, cx + 95, EY + 110], 200, 340, 24)
            else:
                _arc(d, [cx - 120, EY - 70, cx + 120, EY + 40], 20, 160, 22)
        else:
            t = tilt * -side                             # inner side (towards the nose) lower when tilt > 0
            img.alpha_composite(_eye_layer(cx * S, EY * S, rx * S, ry * S, (cx + look[0]) * S, (EY + look[1]) * S,
                                           pr * S, lid, t, Image, ImageDraw))
            d = ImageDraw.Draw(img)
    # brows: (lift above the eye, inner end offset, outer end offset); y grows downwards
    by = EY - ry - 60
    brow = {"choc": (-50, 0, 0), "peur": (-30, -40, 25), "colere": (10, 45, -35), "triste": (-10, -45, 20),
            "gene": (-10, -20, 10), "rire": (-30, 0, 0)}.get(expr)
    if brow:
        lift, inner, outer = brow
        for side, cx in ((-1, L), (1, R)):
            xi, xo = cx - side * 105, cx + side * 105        # inner end (towards the nose), outer end
            yi, yo = by + lift + inner, by + lift + outer
            if expr in ("choc", "rire"):
                _arc(d, [min(xi, xo), yi - 10, max(xi, xo), yi + 70], 200, 340, 20)
            else:
                d.line([(xi * S, yi * S), (xo * S, yo * S)], fill=INK, width=24 * S)
    if expr == "peur":                                   # sweat drop
        d.ellipse([(R + 170) * S, (EY - 60) * S, (R + 215) * S, (EY + 5) * S], fill=(120, 190, 255, 230))
        d.polygon([((R + 192) * S, (EY - 110) * S), ((R + 172) * S, (EY - 45) * S), ((R + 213) * S, (EY - 45) * S)],
                  fill=(120, 190, 255, 230))
    _mouth(d, expr, vis)
    return img.resize((1024, 1024), Image.LANCZOS)


def _mouth(d, expr, vis):
    mx, my = 512, 742
    o = 12

    def hole(box, teeth=False, tongue=False):
        x0, y0, x1, y1 = [c + (v - c) * 1.3 for v, c in zip(box, (mx, my, mx, my))]  # read from a medium shot
        d.ellipse([(x0 - o) * S, (y0 - o) * S, (x1 + o) * S, (y1 + o) * S], fill=INK)
        d.ellipse([x0 * S, y0 * S, x1 * S, y1 * S], fill=MOUTH)
        if tongue:
            d.ellipse([(x0 + (x1 - x0) * .22) * S, (y0 + (y1 - y0) * .55) * S, (x1 - (x1 - x0) * .22) * S, y1 * S],
                      fill=TONGUE)
        if teeth:
            d.chord([x0 * S, y0 * S, x1 * S, (y0 + (y1 - y0) * .7) * S], 200, 340, fill=WHITE)

    smile = expr == "rire"
    if vis == "X":
        if smile:
            _arc(d, [mx - 110, my - 90, mx + 110, my + 40], 20, 160, 20)
        elif expr in ("triste", "colere"):
            _arc(d, [mx - 85, my, mx + 85, my + 110], 205, 335, 20)
        elif expr in ("choc", "peur"):
            hole([mx - 34, my - 30, mx + 34, my + 30])
        elif expr == "gene":                              # wobbly line
            d.line([((mx - 80) * S, (my + 5) * S), ((mx - 30) * S, (my - 8) * S), ((mx + 20) * S, (my + 8) * S),
                    ((mx + 70) * S, (my - 4) * S)], fill=INK, width=18 * S, joint="curve")
        else:
            d.line([((mx - 60) * S, (my + 4) * S), ((mx + 60) * S, (my - 4) * S)], fill=INK, width=20 * S)
    elif vis == "A":
        if smile:                                         # open D-shaped laugh
            d.chord([(mx - 130 - o) * S, (my - 110 - o) * S, (mx + 130 + o) * S, (my + 90 + o) * S], 0, 180, fill=INK)
            d.chord([(mx - 130) * S, (my - 110) * S, (mx + 130) * S, (my + 90) * S], 0, 180, fill=MOUTH)
            d.rectangle([(mx - 110) * S, (my - 10) * S, (mx + 110) * S, (my + 20) * S], fill=WHITE)
        else:
            hole([mx - 75, my - 55, mx + 75, my + 75], teeth=True, tongue=True)
    elif vis == "E":
        hole([mx - 100, my - 30, mx + 100, my + 38] if not smile else [mx - 115, my - 25, mx + 115, my + 45], teeth=True)
    elif vis == "O":
        hole([mx - 48, my - 55, mx + 48, my + 60], tongue=True)
    else:  # U / M B P: lips pressed and pushed forward
        d.ellipse([(mx - 50) * S, (my - 30) * S, (mx + 50) * S, (my + 30) * S], fill=INK)
        d.ellipse([(mx - 28) * S, (my - 11) * S, (mx + 28) * S, (my + 11) * S], fill=MOUTH)


def face_name(expr, blink, vis):
    return "%s_%s_%s" % (expr, "blink" if blink else "open", vis)


def make_faces(folder):
    """Every face as <expr>_<open|blink>_<viseme>.png, plus catalog.json. Already drawn files are kept."""
    os.makedirs(folder, exist_ok=True)
    for e in EXPRS:
        for blink in (False, True):
            for v in VISEMES:
                p = os.path.join(folder, face_name(e, blink, v) + ".png")
                if not os.path.exists(p):
                    draw_face(e, v, blink).save(p)
    json.dump(dict(size=1024, file="{expression}_{open|blink}_{viseme}.png", expressions=EXPRS, visemes=VISEMES),
              open(os.path.join(folder, "catalog.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return folder


# ------------------------------------------------------------------ timing -> faces per frame
def envelope(wav, fps=FPS):
    """Voice level per frame, 0..1 (1 = the loudest 5 %), or None without a readable wav."""
    try:
        import numpy as np
        w = wave.open(wav)
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        x = x.reshape(-1, w.getnchannels()).mean(axis=1)
        hop = w.getframerate() / fps
    except Exception:
        return None
    n = int(len(x) / hop)
    rms = np.array([np.sqrt(np.mean(x[int(i * hop):int((i + 1) * hop)] ** 2) + 1e-12) for i in range(n)])
    return list(np.clip(rms / (np.percentile(rms, 95) + 1e-9), 0, 1))


def rhubarb_cues(wav, text):
    """[(t0, viseme)] from Rhubarb Lip Sync when installed, else None. Its shapes A-H/X map to ours."""
    exe = os.environ.get("RHUBARB") or shutil.which("rhubarb")
    if not exe or not os.path.exists(wav):
        return None
    m = dict(A="U", B="E", C="E", D="A", E="O", F="U", G="E", H="E", X="X")
    tf = wav + ".txt"
    open(tf, "w", encoding="utf-8").write(text)
    try:
        r = subprocess.run([exe, "-f", "json", "-r", "phonetic", "--dialogFile", tf, wav], capture_output=True,
                           text=True, timeout=1800)
        return [(c["start"], m.get(c["value"], "X")) for c in json.loads(r.stdout)["mouthCues"]]
    except Exception:
        return None
    finally:
        os.remove(tf)


def word_lines(lines, n):
    """Index of the line each of the n aligned words belongs to (scaled like dialogue.word_speakers)."""
    out = []
    for k, (_, t) in enumerate(lines):
        out += [k] * len(t.split())
    if len(out) == n or not out:
        return out
    return [out[min(len(out) - 1, int(i * len(out) / max(n, 1)))] for i in range(n)]


def track(words, times, lines, actor_of, exprs, folder, level=None, cues=None, fps=FPS):
    """{actor: [[t0, t1, face path without .png], ...]} covering each spoken line (+TAIL), frame by frame."""
    idx = word_lines(lines, len(words))
    out = {}
    for k, (who, _) in enumerate(lines):
        actor = actor_of(who)
        ws = [i for i, j in enumerate(idx) if j == k]
        if not actor or not ws:
            continue
        rng = random.Random(actor)
        t_a, t_b = times[ws[0]][0], times[ws[-1]][1] + TAIL
        f_a, f_b = int(round(t_a * fps)), int(round(t_b * fps))
        blink_at = f_a + rng.randint(8, 40)
        faces = []
        for f in range(f_a, f_b):
            t = f / fps
            vis = "X"
            for i in ws:
                t0, t1 = times[i]
                if t0 <= t < t1:
                    if cues:
                        vis = next((v for c0, v in reversed(cues) if c0 <= t), "X")
                    else:
                        vs = visemes(words[i])
                        vis = vs[min(len(vs) - 1, int((t - t0) / max(t1 - t0, 1e-3) * len(vs)))]
                    break
            if level is not None and f < len(level) and level[f] < SILENT:
                vis = "X"
            blink = blink_at <= f < blink_at + 3
            if f >= blink_at + 3:
                blink_at = f + rng.randint(55, 110)        # every 2.3 to 4.6 s
            faces.append(os.path.join(folder, face_name(exprs[k], blink, vis)).replace("\\", "/"))
        spans = out.setdefault(actor, [])
        for j, face in enumerate(faces):
            t0, t1 = (f_a + j - .5) / fps, (f_a + j + .5) / fps
            if spans and spans[-1][2] == face and abs(spans[-1][1] - t0) < 1e-6:
                spans[-1][1] = round(t1, 4)
            else:
                spans.append([round(t0, 4), round(t1, 4), face])
    return out


def apply(clip):
    """Pipeline step: <clip>/lipsync.json (and its faces) for a dialogue script. Returns its path or None."""
    lp = os.path.join(clip, "lipsync.json")
    lines = D.load(clip)
    if os.environ.get("STUDIO_LIPSYNC", "1") == "0" or not lines or not os.path.exists(os.path.join(clip, "timings.json")):
        if os.path.exists(lp):
            os.remove(lp)
        return None
    plan = json.load(open(os.path.join(clip, "plan.json"), encoding="utf-8"))
    cast = {D.norm(k): k for k in plan.get("cast", {})}
    actor_of = lambda who: next((cast[k] for k in D.keys_of(who) if k in cast), None) if who != D.NARRATOR else None  # noqa: E731
    tm = json.load(open(os.path.join(clip, "timings.json"), encoding="utf-8"))
    texts = [t for _, t in lines]
    exprs = (os.environ.get("STUDIO_LIPSYNC_CLAUDE") == "1" and expressions_by_claude(texts)) or [expression(t) for t in texts]
    folder = make_faces(os.path.abspath(os.path.join(clip, "lipsync")))  # the engine loads faces by full path
    wav = os.path.join(clip, "audio", "vo.wav")
    cues = rhubarb_cues(wav, " ".join(tm["words"]))
    tr = track(tm["words"], tm["times"], lines, actor_of, exprs, folder, envelope(wav), cues)
    json.dump(dict(fps=FPS, actors=tr, lines=[[w, e] for (w, _), e in zip(lines, exprs)]),
              open(lp, "w", encoding="utf-8"), indent=0, ensure_ascii=False)
    print("lip sync : %s" % ", ".join("%s (%d visages)" % (a, len(s)) for a, s in tr.items()) or "aucun personnage", flush=True)
    return lp


if __name__ == "__main__":
    if sys.argv[1:2] == ["--faces"]:
        print(make_faces(sys.argv[2]))
    else:
        print(apply(sys.argv[1]))
