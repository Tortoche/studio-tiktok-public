"""Copier un style: 1 to 5 videos of ONE creator (links or dropped files) -> a named style the studio can reuse.

    python studio/pipeline/copier_style.py <nom> <lien ou fichier>...

Analysis only: numbers are read from the videos, then the downloaded or dropped files are deleted. No audio, frame,
face or text of a source ever goes into our videos (the hook keeps only its pattern, never its words).
Writes STUDIO_PROJECTS/styles/<id>/style.json (the same knobs as styles/ref2.json, used by style_ref2 for
`studio.py make --style perso:<id>`) and fiche.md (what was measured, in French).
"""
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audio as A  # noqa: E402
import inspiration as INS  # noqa: E402
from paths import PROJECTS  # noqa: E402

STYLES = os.path.join(PROJECTS, "styles")
REF2 = json.load(open(os.path.join(HERE, "styles", "ref2.json"), encoding="utf-8"))
FPS = 25  # frames are read at this rate: a cut is placed within 0.04 s
W, H = 108, 192  # picture size for cuts and zooms


def slug(s):
    """The same as the server's slug (server.mjs): the style's folder."""
    s = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFD", s)).lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


# ---------------------------------------------------------------- sources
def fetch(src, folder, k):
    """A local file as is, or a link downloaded with yt-dlp into folder (deleted after the analysis)."""
    if os.path.isfile(src):
        return src
    if not re.match(r"https?://", src):
        raise ValueError("ni fichier ni lien : %s" % src)
    exe = INS.ytdlp()
    if not exe:
        raise ValueError("yt-dlp n'est pas installé : dépose le fichier à la place")
    r = subprocess.run([exe, "--no-playlist", "-f", "b[ext=mp4]/bv*+ba/b", "--merge-output-format", "mp4", "-o", os.path.join(folder, "v%d.%%(ext)s" % k), src],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    got = [os.path.join(folder, f) for f in os.listdir(folder) if f.startswith("v%d." % k) and not f.endswith(".part")]
    if r.returncode or not got:
        why = "le site demande une connexion" if re.search(r"log ?in|sign in|cookies", r.stderr, re.I) else \
            r.stderr.strip().splitlines()[-1][:200] if r.stderr.strip() else "échec"
        raise ValueError("lien non téléchargé (%s) : dépose le fichier à la place" % why)
    return got[0]


def frames(path, w, h, fps, gray):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf", "fps=%s,scale=%d:%d" % (fps, w, h),
                          "-f", "rawvideo", "-pix_fmt", "gray" if gray else "rgb24", "-"], capture_output=True,
                         check=True).stdout
    a = np.frombuffer(raw, np.uint8)
    return a.reshape(-1, h, w) if gray else a.reshape(-1, h, w, 3)


# ---------------------------------------------------------------- picture: cuts, punch-ins, grade
def boundaries(g):
    """Frame numbers where a new shot starts: the picture jumps, much more than around it."""
    d = np.abs(np.diff(g.astype(np.int16), axis=0)).mean(axis=(1, 2))
    out = []
    for k in range(len(d)):
        local = float(np.median(d[max(0, k - 6):k + 7]))
        if d[k] > 10 and d[k] > 2.5 * max(local, 1.0) and (not out or k + 1 - out[-1] >= 0.2 * FPS):
            out.append(k + 1)
    return out


def zoom_of(a, b):
    """z when b is a's middle scaled up z times (a punch-in), 1/z for the way back; None for a real cut."""
    import cv2
    base = float(np.abs(a.astype(float) - b).mean())
    best = (base, None)
    for src, dst, inv in ((a, b, False), (b, a, True)):
        for z in np.arange(1.08, 1.62, 0.02):
            cw, ch = round(W / z), round(H / z)
            for cy in (0.42, 0.5):
                y0, x0 = min(H - ch, max(0, round(H * cy - ch / 2))), (W - cw) // 2
                up = cv2.resize(src[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)
                e = float(np.abs(up.astype(float) - dst).mean())
                if e < best[0]:
                    best = (e, round(1 / z if inv else z, 2))
    return best[1] if best[1] and best[0] < 0.35 * base and best[0] < 12 else None


def grade(path):
    """Mean saturation, brightness, contrast (YHIGH-YLOW) and warmth (V-U) of 2 frames a second (ffmpeg)."""
    log = INS.ffmpeg("-i", path, "-an", "-vf", "fps=2,scale=320:-2,signalstats,metadata=print", "-f", "null", "-")
    m = lambda k: statistics.mean(map(float, re.findall(r"lavfi\.signalstats\.%s=([\d.]+)" % k, log)) or [0])
    return dict(saturation=round(m("SATAVG"), 1), luminosite=round(m("YAVG"), 1),
                contraste=round((m("YHIGH") - m("YLOW")) / 255, 3), chaleur=round(m("VAVG") - m("UAVG"), 1))


# ---------------------------------------------------------------- captions
def captions_guess(imgs):
    """Outlined captions found by colour: light or yellow pixels next to black ones, the band where most of them are.
    shortcut: only outlined text is seen (text on a box is not); Claude's look (captions_claude) does better."""
    import cv2
    h, w = imgs[0].shape[:2]
    prof, px = np.zeros(h), []
    for im in imgs:
        r, g, b = (im[..., i].astype(int) for i in range(3))
        txt = (im.min(-1) > 200) | ((r > 200) & (g > 170) & (b < 110))
        near = cv2.dilate((im.max(-1) < 60).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        e = txt & near
        prof += e.sum(1)
        px.append(im[e])
    if prof.max() < 0.02 * w * len(imgs):
        return None
    top = bot = int(prof.argmax())
    while top > 0 and prof[top - 1] > 0.25 * prof.max():
        top -= 1
    while bot + 1 < h and prof[bot + 1] > 0.25 * prof.max():
        bot += 1
    col = np.median(np.concatenate(px), axis=0).astype(int)
    return dict(position=round((top + bot) / 2 / h, 2), taille=round((bot - top + 1) / h, 3), mots=None,
                majuscules=None, couleur="#%02x%02x%02x" % tuple(col), contour="#000000",
                description="trouvés par la couleur (texte clair bordé de noir)", source="couleurs")


def captions_claude(imgs, tmp):
    """Claude looks at the frames (claude -p, Read): the captions' style, never their words. None if it cannot."""
    import cv2
    exe = shutil.which("claude")
    if not exe:
        return None
    names = []
    for k, im in enumerate(imgs, 1):
        names.append("image_%d.png" % k)
        cv2.imwrite(os.path.join(tmp, names[-1]), im[..., ::-1])
    prompt = ("Lis les images %s de ce dossier : ce sont des images d'une vidéo verticale. Décris seulement le style "
              "des sous-titres incrustés, jamais leur texte. Réponds par un seul objet JSON avec les clés position "
              "(hauteur du centre du texte, de 0 en haut à 1 en bas), taille (hauteur d'une ligne en fraction de la "
              "hauteur de l'image), mots (nombre de mots par sous-titre), majuscules (true ou false), couleur "
              "(#rrggbb), contour (#rrggbb ou null) et description (une phrase). Sans sous-titres : {}.") % ", ".join(names)
    try:
        r = subprocess.run([exe, "-p", prompt, "--allowedTools", "Read"], cwd=tmp, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=300)
        j = json.loads(re.search(r"\{.*\}", r.stdout, re.S).group(0)) if r.returncode == 0 else None
    except (subprocess.TimeoutExpired, AttributeError, ValueError):
        return None
    if not isinstance(j, dict) or not j:
        return None if j is None else dict(aucun=True, source="claude")
    num = lambda k, lo, hi: clamp(float(j[k]), lo, hi) if isinstance(j.get(k), (int, float)) else None
    hexa = lambda k: j[k] if isinstance(j.get(k), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", j[k]) else None
    return dict(position=num("position", 0, 1), taille=num("taille", 0.01, 0.3),
                mots=int(num("mots", 1, 12)) if num("mots", 1, 12) else None,
                majuscules=j["majuscules"] if isinstance(j.get("majuscules"), bool) else None,
                couleur=hexa("couleur"), contour=hexa("contour"), description=str(j.get("description", ""))[:200],
                source="claude")


# ---------------------------------------------------------------- sound and voice
def sound(path, cuts, zooms, duration):
    """Loudness, a music bed or not, salient sounds per minute and their types at cuts and at punch-ins."""
    x = A.read(path, 16000) if "audio" in INS.probe(path)[1] else []
    if len(x) < 16000:
        return dict(lufs=None, musique=False, sous_voix_db=None, par_minute=0, coupe={}, zoom={})
    e = A.frames_db(x, 8000)  # 0.5 s windows
    p10, p90 = (float(v) for v in np.percentile(e, [10, 90]))
    salient = A.analyse(path)
    at = lambda times: [s["type"] for t in times for s in salient if abs(s["t"] - t) <= 0.2]
    share = lambda times: {k: round(v / len(times), 2) for k, v in
                           sorted(_count(at(times)).items(), key=lambda kv: -kv[1])} if times else {}
    try:
        lufs = round(A.loudness(path), 1)
    except IndexError:
        lufs = None
    return dict(lufs=lufs, musique=p10 > -50 and p90 - p10 < 25, sous_voix_db=round(p90 - p10, 1),
                par_minute=round(len(salient) / duration * 60, 1), coupe=share(cuts), zoom=share(zooms))


def _count(xs):
    out = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def transcribe(path):
    """[(start, word)] with the engine's faster-whisper if it and its model are already on this PC, else None."""
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("STUDIO_WHISPER", "small"), device="cpu", compute_type="int8",
                             local_files_only=True)  # never a download
        segs, _ = model.transcribe(path, word_timestamps=True)
        return [(w.start, w.word.strip()) for s in segs for w in (s.words or [])]
    except Exception:
        return None


def hook_pattern(words):
    """The first 2 s as a pattern (kind, word count): the words themselves are not kept."""
    t = " ".join(words).lower()
    kind = ("question" if "?" in t else "chiffre" if re.search(r"\d", t) else
            "interpellation" if re.match(r"\s*(tu|vous|toi|imagine|pov|you)\b", t) else
            "exclamation" if "!" in t else "affirmation")
    return dict(modele=kind, mots=len(words))


def speech_rate(path):
    """Words a second, estimated without Whisper: syllable peaks of the voice band / 1.6 syllables a word.
    shortcut: music or effects add peaks, so it reads high on busy videos; Whisper gives the real count."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-af",
                          "highpass=f=300,lowpass=f=3000", "-f", "f32le", "-"], capture_output=True).stdout
    v = np.frombuffer(raw, np.float32)
    e = np.convolve(A.frames_db(v, 160), np.ones(5) / 5, "same")  # 10 ms frames, smoothed
    if len(e) < 100:
        return None
    floor, voiced, peaks, last = np.percentile(e, 20), 0, 0, -99
    for k in range(1, len(e) - 1):
        on = e[k] > floor + 12
        voiced += on
        if on and e[k] >= e[k - 1] and e[k] > e[k + 1] and k - last >= 12 and e[k] - e[max(0, k - 8)] > 3:
            peaks, last = peaks + 1, k
    return round(peaks / 1.6 / (voiced / 100), 2) if voiced > 100 else None


# ---------------------------------------------------------------- one video, then the style
def measure(path, tmp):
    """Every number of one video (and a few frames for the captions, kept in memory only)."""
    duration, kinds = INS.probe(path)
    if "video" not in kinds or duration <= 0:
        raise ValueError("ce n'est pas une vidéo : %s" % os.path.basename(path))
    g = frames(path, W, H, FPS, True)
    b = boundaries(g)
    zooms = {k: zoom_of(g[k - 1], g[k]) for k in b}
    t = [k / FPS for k in b]
    shots = [round(y - x, 2) for x, y in zip([0.0] + t, t + [duration]) if y > x]
    cuts_only = [k / FPS for k in b if not zooms[k]]
    real = [round(y - x, 2) for x, y in zip([0.0] + cuts_only, cuts_only + [duration]) if y > x]
    col = frames(path, 360, 640, 1, False)
    pick = col[np.linspace(min(1, len(col) - 1), len(col) - 1, min(len(col), 6)).astype(int)] if len(col) else col
    words = transcribe(path)
    words = words if "audio" in kinds else None
    m = dict(duree=round(duration, 2), plans=shots, plans_coupes=real, premiere_coupe=t[0] if t else None,
             zooms=[zooms[k] for k in b if zooms[k]], coupes=len(cuts_only), **grade(path),
             son=sound(path, cuts_only, [k / FPS for k in b if zooms[k]], duration))
    if words is not None:
        speech = [s for s, _ in words]
        m["accroche"] = hook_pattern([w for s, w in words if s < 2.0])
        m["mots_par_s"] = round(len(words) / max(0.5, speech[-1] - speech[0]), 2) if len(speech) > 1 else None
        m["voix_mesure"] = "whisper"
    else:
        m["accroche"], m["voix_mesure"] = None, "estimation"
        m["mots_par_s"] = speech_rate(path) if "audio" in kinds else None
    return m, list(pick)


def style_of(ms, cap, name):
    """The knobs (same as styles/ref2.json) from the measures of every video."""
    med = lambda xs, d=None: round(statistics.median(xs), 2) if xs else d
    pct = lambda xs, q: float(np.percentile(xs, q)) if xs else None
    shots = [s for m in ms for s in m["plans"]]
    real = [s for m in ms for s in m["plans_coupes"]]
    zooms = [z for m in ms for z in m["zooms"] if z > 1]
    n_bound = sum(len(m["plans"]) - 1 for m in ms)
    rate = len([z for m in ms for z in m["zooms"]]) / n_bound if n_bound else 0
    plan_max = round(clamp(pct(real, 90) or REF2["rythme"]["plan_max"], 1.5, 4.0), 1)
    firsts = [m["premiere_coupe"] for m in ms if m["premiere_coupe"] is not None]
    st = json.loads(json.dumps(REF2))
    st.update(nom=name, cree=time.strftime("%Y-%m-%d"), sources=len(ms))
    st["rythme"] = dict(plan_min=round(clamp(pct(real, 25) or 1.3, 0.6, plan_max - 0.3), 1), plan_max=plan_max,
                        premiere_coupe=round(clamp((med(firsts) or 2.0) + 0.3, 0.8, 3.0), 1))
    part = clamp(med(shots, 1.05), 0.6, 2.0)
    st["punch"] = dict(long=round(part * 1.4, 2), part=part,
                       zoom=round(clamp(med(zooms, 1.22), 1.08, 1.5), 2) if rate >= 0.1 else 1.0)
    # shortcut: linear maps calibrated on ref2 only (SATAVG 23 <-> sat 0.55, house 38 <-> 1.05); refine with more styles
    sat, con, warm = (statistics.mean(m[k] for m in ms) for k in ("saturation", "contraste", "chaleur"))
    st["look"] = dict(sat=round(clamp(0.55 + (sat - 23) / 30, 0.3, 1.4), 2),
                      contrast=round(clamp(0.22 * con / 0.62, 0.05, 0.45), 2), warm=round(clamp(warm / 200, -0.1, 0.15), 3))
    son = [m["son"] for m in ms]
    at_cut = {}
    for s in son:
        for k, v in s["coupe"].items():
            at_cut[k] = at_cut.get(k, 0) + v / len(son)
    top = max(at_cut, key=at_cut.get) if at_cut else None
    # shortcut: 20 salient sounds a minute ~ ref2's density; refine when a real ref2 export is measured
    st["sons"] = dict(coupe=top if top and at_cut[top] >= 0.25 else None,
                      densite=round(clamp(statistics.mean(s["par_minute"] for s in son) / 20, 0.2, 1.5), 2))
    music = sum(s["musique"] for s in son) * 2 >= len(son)
    st["musique"] = dict(presente=music, sous_voix_db=round(clamp(statistics.median(
        s["sous_voix_db"] for s in son if s["sous_voix_db"] is not None) if music else 15, 8, 24)))
    sub = dict(st["sous_titres"])
    if cap and not cap.get("aucun"):
        if cap.get("position") is not None:
            sub["ligne"] = round(cap["position"] * 100)
        if cap.get("taille"):
            sub["taille"] = round(clamp(cap["taille"] * 1920 * 0.8, 40, 120))
        sub.update({k: cap[k] for k in ("mots", "majuscules", "couleur", "contour") if cap.get(k) is not None})
        sub["contour"] = cap.get("contour")
    st["sous_titres"] = sub
    hooks = [m["accroche"] for m in ms if m["accroche"]]
    kinds = [h["modele"] for h in hooks]
    st["accroche"] = dict(modele=max(set(kinds), key=kinds.count),
                          mots=round(statistics.median(h["mots"] for h in hooks))) if hooks else None
    rates = [m["mots_par_s"] for m in ms if m["mots_par_s"]]
    st["mesures"] = dict(
        plan_median=med(shots), plan_p90=round(pct(shots, 90), 2) if shots else None, premiere_coupe=med(firsts),
        zooms_par_coupe=round(rate, 2), saturation=round(sat, 1), contraste=round(con, 3), chaleur=round(warm, 1),
        lufs=med([s["lufs"] for s in son if s["lufs"] is not None]), sons_par_minute=med([s["par_minute"] for s in son]),
        sons_aux_coupes={k: round(v, 2) for k, v in sorted(at_cut.items(), key=lambda kv: -kv[1])},
        mots_par_s=med(rates), voix=ms[0]["voix_mesure"], sous_titres=cap, duree_totale=round(sum(m["duree"] for m in ms), 1))
    return st


HOOKS = {"question": "une question", "chiffre": "un chiffre", "interpellation": "une adresse directe (« tu… »)",
         "exclamation": "une exclamation", "affirmation": "une affirmation choc"}


def fiche(st):
    """fiche.md: the style in a few readable lines."""
    m, r, p, s, mu, c = st["mesures"], st["rythme"], st["punch"], st["sons"], st["musique"], st["sous_titres"]
    n = lambda x: "?" if x is None else ("%g" % x).replace(".", ",")
    cap = m.get("sous_titres") or {}
    lines = ["# Style « %s »" % st["nom"], "",
             "Mesuré sur %d vidéo%s (%s s en tout), le %s. Rien de ces vidéos n'est gardé ni réutilisé." % (
                 st["sources"], "s" if st["sources"] > 1 else "", n(m["duree_totale"]), st["cree"]), "",
             "- **Rythme** : un plan toutes les %s s (médiane), première coupe à %s s. Dans nos vidéos : plans de %s à %s s,"
             " première coupe avant %s s." % (n(m["plan_median"]), n(m["premiere_coupe"]), n(r["plan_min"]),
                                               n(r["plan_max"]), n(r["premiere_coupe"])),
             "- **Zooms** : %s par coupe → %s." % (n(m["zooms_par_coupe"]), "zoom ×%s sur les plans de plus de %s s" % (
                 n(p["zoom"]), n(p["long"])) if p["zoom"] > 1 else "pas de zoom"),
             "- **Sous-titres** : %s ; %s mots à la fois, taille %s px, à %s %% de la hauteur, %s, couleur %s%s." % (
                 cap.get("description") or ("non trouvés, ceux de la référence 2 sont gardés" if not cap else "mesurés"),
                 c["mots"], c["taille"], c["ligne"], "en MAJUSCULES" if c["majuscules"] else "en minuscules",
                 c["couleur"], ", contour %s" % c["contour"] if c.get("contour") else ""),
             "- **Image** : saturation %s, contraste %s, chaleur %s → étalonnage sat %s, contraste %s, chaud %s." % (
                 n(m["saturation"]), n(m["contraste"]), n(m["chaleur"]), n(st["look"]["sat"]),
                 n(st["look"]["contrast"]), n(st["look"]["warm"])),
             "- **Son** : %s LUFS, %s sons marquants par minute%s ; %s." % (
                 n(m["lufs"]), n(m["sons_par_minute"]),
                 ", aux coupes : " + ", ".join("%s %d %%" % (k, v * 100) for k, v in m["sons_aux_coupes"].items())
                 if m["sons_aux_coupes"] else "", "musique de fond %s dB sous la voix" % mu["sous_voix_db"]
                 if mu["presente"] else "pas de musique de fond"),
             "- **Voix** : %s mots par seconde (%s)." % (n(m["mots_par_s"]), "Whisper" if m["voix"] == "whisper" else
                                                           "estimé sans Whisper"),
             "- **Accroche** : %s." % ("%s, %d mots environ" % (HOOKS[st["accroche"]["modele"]], st["accroche"]["mots"])
                                       if st["accroche"] else "non mesurée (Whisper n'est pas installé)"), "",
             "Utilisation : Nouvelle vidéo → Style → « %s », ou `studio.py make <nom> --story ... --style perso:%s`." % (
                 st["nom"], st["id"])]
    return "\n".join(lines) + "\n"


def make(name, sources, root=None):
    """styles/<id>/style.json + fiche.md from 1 to 5 sources; the downloaded and dropped files are deleted after."""
    if not 1 <= len(sources) <= 5:
        raise ValueError("donne de 1 à 5 vidéos du même créateur")
    ident = slug(name)
    if not ident:
        raise ValueError("donne un nom au style")
    out = os.path.join(root or STYLES, ident)
    got = os.path.join(out, "_sources")
    os.makedirs(got, exist_ok=True)
    try:
        print("1/3 récupération des vidéos", flush=True)
        paths = [fetch(s, got, k) for k, s in enumerate(sources)]
        print("2/3 analyse", flush=True)
        ms, imgs = [], []
        with tempfile.TemporaryDirectory() as tmp:
            for k, p in enumerate(paths, 1):
                print("  vidéo %d/%d" % (k, len(paths)), flush=True)
                m, pick = measure(p, tmp)
                ms.append(m)
                imgs += pick[:max(2, 8 // len(paths))]
            cap = (captions_claude(imgs, tmp) or captions_guess(imgs)) if imgs else None
        print("3/3 fiche", flush=True)
        st = style_of(ms, cap, name.strip())
        st["id"] = ident
    finally:
        shutil.rmtree(got, ignore_errors=True)  # nothing of the sources is kept
    json.dump(st, open(os.path.join(out, "style.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(os.path.join(out, "fiche.md"), "w", encoding="utf-8").write(fiche(st))
    print("style ->", out, flush=True)
    return st


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        make(sys.argv[1], sys.argv[2:])
    except (ValueError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
