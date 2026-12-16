"""Viral score /100 of a clip and the auto-correction loop (the grid: docs/score-viralite.md).

    python studio/pipeline/studio.py score <name> [--apercu] [--rendu]

The code measures what it can (shots, voice, captions, safe zones, loudness, frozen picture, similarity with the last
videos); a jury of 4 strict critics (`claude -p`, one call each, they never see how the video was written) judges the
rest with a timestamped proof for each point taken off; the lowest mark wins. A corrector then proposes the smallest
fixes to plan.json and the script, they are applied, and everything is scored again, up to 6 rounds. The best round is
kept. Writes score.json and score_log.md in the clip (and in the project when there is one).
"""
import difflib
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import TS, PROJECTS  # noqa: E402
import style_ref2 as R  # noqa: E402
import boucle  # noqa: E402

# id, block, points, blocking, what it checks, who measures it (code or jury)
CRITERIA = [
    ("premier_mot", "accroche", 5, True, "Premier mot avant 0,3 s", "code"),
    ("premier_changement", "accroche", 4, False, "Premier changement d'image avant 1 s", "code"),
    ("texte_accroche", "accroche", 4, False, "Texte d'accroche à l'écran avant 1 s, 6 mots au plus", "code"),
    ("enjeu", "accroche", 6, False, "Enjeu posé dans la phrase 1", "jury"),
    ("force_accroche", "accroche", 6, False, "Accroche forte : surprise dès 0 s, aucune intro", "jury"),
    ("plans", "rythme", 5, True, "Plan médian de 0,8 à 1,3 s, aucun plan de plus de 2,5 s", "code"),
    ("ruptures", "rythme", 3, False, "Une rupture (coupe, bruitage, interface) au moins toutes les 3 s", "code"),
    ("debit", "rythme", 3, False, "Voix à 3,5 à 4,2 mots par seconde", "code"),
    ("silences", "rythme", 2, False, "Aucun silence de plus de 0,4 s", "code"),
    ("image_figee", "rythme", 2, False, "Aucune image figée plus de 1,5 s", "code"),
    ("premisse", "histoire", 4, False, "Prémisse comprise avant 3 s", "jury"),
    ("escalade", "histoire", 5, False, "Escalade en 3 temps", "jury"),
    ("chute", "histoire", 5, False, "Chute dans les 15 derniers % de la vidéo", "jury"),
    ("emotions", "histoire", 6, False, "Au moins 3 pics d'émotion", "jury"),
    ("boucle", "fin", 2, False, "La fin se raccorde au début (boucle)", "jury"),
    ("raccord", "fin", 2, False, "Dernière image et son de fin raccordés au début (boucle.py)", "code"),
    ("commentaire", "fin", 4, False, "La fin pousse à commenter", "jury"),
    ("cta", "fin", 2, False, "Appel à l'action de 2 s au plus, tout à la fin", "code"),
    ("zones_sures", "image", 6, True, "Zones sûres TikTok, Reels et Shorts respectées", "code"),
    ("sous_titres", "image", 4, False, "Sous-titres de 4 mots au plus", "code"),
    ("visages", "image", 5, False, "Visages lisibles sur un téléphone", "jury"),
    ("loudness", "son", 4, True, "-14 LUFS à ±1, sans saturation (crête ≤ -1 dBTP)", "code"),
    ("musique", "son", 3, False, "Musique au moins 12 dB sous la voix", "code"),
    ("bruitages", "son", 3, False, "Bruitage sur au moins 70 % des coupes, sans répétition", "code"),
    ("originalite", "partage", 5, False, "Moins de 60 % de ressemblance avec les 10 dernières vidéos", "code"),
]
BLOCKS = {"accroche": "Accroche", "rythme": "Rythme", "histoire": "Histoire", "fin": "Fin et revisionnage",
          "image": "Image et lisibilité", "son": "Son", "partage": "Partage et originalité"}
JURY = {  # what a critic checks for each judged criterion
    "enjeu": "la phrase 1 pose un enjeu clair : ce qu'on risque, ce qu'on veut savoir",
    "force_accroche": "dès 0 s une image ou une idée surprenante donne envie de rester ; aucune intro, aucun « salut »",
    "premisse": "la règle du monde est comprise avant 3 s",
    "escalade": "le problème grossit 3 fois, chaque fois pire",
    "chute": "le retournement final arrive dans les 15 derniers % de la durée",
    "emotions": "au moins 3 pics d'émotion (surprise, rire, peur, gêne…) à des moments précis",
    "boucle": "la dernière phrase ou image se raccorde à la première, on peut revoir en boucle sans couture",
    "commentaire": "la fin pousse à commenter : une question, un choix, un débat",
    "visages": "les visages et réactions se lisent sur un téléphone : gros plans et plans moyens, pas que du large",
}
ROLES = {"accroche": "de l'accroche (les 3 premières secondes)", "montage": "du montage et de l'image",
         "histoire": "de l'histoire et des émotions", "son": "du son, du rythme de la voix et de la fin"}
LOOP_SIM, LOOP_DB = 0.92, boucle.LOOP_DB  # last frame like the first (0 to 1), and the sound level jump at the seam, in dB (menteur_tombe: 0.83 and 19 dB before the loop, 0.98 and 6 dB after)
W, H = 1080, 1920
SAFE = (60, 220, W - 120, H - 420)  # union of the TikTok, Reels and Shorts buttons and bars, 1080x1920
GOAL, CAP, MAX_ROUNDS, MIN_GAIN = 90, 79, 6, 2
CTA = re.compile(r"abonne|commente|ecris|dis[- ]moi|like|partage|en commentaire|suis[- ]moi")


def _plain(s):
    return unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode()


def _ts(s):
    return "%d:%04.1f" % (s // 60, s % 60)


def load(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


# ---------------------------------------------------------------- facts: what the code measures
def staged(d, plan, tm):
    """Shot lengths, cut times, sound effects (t, name) and HUD starts, as the engine stages the plan (no render)."""
    sys.path.insert(0, os.path.join(TS, "bounce", "tools"))
    import plan_story
    here = os.getcwd()
    os.chdir(TS)  # the staging code reads assets relative to the engine
    try:
        FPS, SEG, frames_of, build = plan_story.load(d)
        shots, sfx = [], []
        for t0, S in ((s[1], build(i)) for i, s in enumerate(SEG)):
            c = sorted({0.0} | {x[0] for x in S.cuts if x[0] > 0.05})
            shots += [b - a for a, b in zip(c, c[1:] + [S.duration])]
            sfx += [(round(t0 + e["t"], 3), e["name"]) for e in S.effects if e.get("kind") == "sfx"]
        if plan.get("style") == "ref2":  # punch-ins split long shots (style_ref2)
            story = SimpleNamespace(FPS=FPS, SEGMENTS=SEG, frames_of=frames_of, build=build)
            shots = R.visible_shots([n for i in range(len(SEG)) for n in R.shot_frames(story, i)], FPS)
    finally:
        os.chdir(here)
    spans = R.beat_spans(plan, tm["times"], tm["duration"])
    hud = [t0 for b, (t0, _) in zip(plan["beats"], spans) if b.get("hud")]
    return shots, sorted(sfx), hud


def first_action(plan, tm):
    """When the first beat's first action starts (its "at": seconds or "wN", N counted from 0)."""
    out = []
    for x in plan["beats"][0].get("do", []) if plan.get("beats") else []:
        at = x.get("at", 0)
        m = re.match(r"w(\d+)", str(at))
        out.append(tm["times"][min(int(m.group(1)), len(tm["times"]) - 1)][0] if m else float(at or 0))
    return min(out) if out else None


def caption_boxes(vtt):
    """(start, text, words, box x0 y0 x1 y1) of every cue, the box estimated from the font size, line:% and size:%."""
    m = re.search(r"::cue \{[^}]*font-size: (\d+)px", vtt)
    fs, out = int(m.group(1)) if m else 64, []
    for block in vtt.split("\n\n"):
        lines = block.strip().split("\n")
        k = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if k is None:
            continue
        a, rest = lines[k].split("-->")
        h, mi, s = a.strip().split(":")
        t0 = int(h) * 3600 + int(mi) * 60 + float(s)
        pill = any("<c.qui>" in l for l in lines[k + 1:])
        text = " ".join(re.sub(r"<[^>]+>", "", l) for l in lines[k + 1:] if "<c.qui>" not in l).strip()
        line = re.search(r"line:([\d.]+)%", rest)
        size = re.search(r"size:([\d.]+)%", rest)
        cap_w = W * (float(size.group(1)) / 100 if size else 1)
        tw = len(text) * 0.6 * fs  # shortcut: average glyph width of a bold sans font, measure the real text if needed
        w = min(tw, cap_w)
        pos = re.search(r"position:([\d.]+)%", rest)
        cx = W * float(pos.group(1)) / 100 if pos else W / 2
        y0 = H * (float(line.group(1)) / 100 if line else 0.5)
        hh = math.ceil(tw / cap_w) * fs * 1.2 + (fs * 0.7 if pill else 0)
        out.append((t0, text, len(text.split()), (cx - w / 2, y0, cx + w / 2, y0 + hh)))
    return out


def hud_boxes(plan):
    """The HUD's text panels (hud.html draws timers and bars 70 px in from each side, 20 px from the top)."""
    out = []
    for b in plan.get("beats", []):
        items = b.get("hud") or []
        for k, h in enumerate(items if isinstance(items, list) else [items]):
            if h.get("kind") not in R.BOXES or h["kind"] == "card":  # a title card fills the screen, its text centred
                continue
            x, y, w, hh = R.BOXES[h["kind"]]
            y += 320 * k if h["kind"] in ("timer", "bar") else 0
            out.append((h["kind"], (x + 70, y + 20, x + w - 70, y + hh - 20) if h["kind"] in ("timer", "bar")
                        else (x, y, x + w, y + hh)))
    return out


def ffmpeg_log(src, af=None, vf=None):
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", src] + (["-af", af] if af else []) + \
        (["-vf", vf] if vf else []) + ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stderr


def loudness(wav):
    """(integrated LUFS, true peak dBTP) by ffmpeg's ebur128."""
    s = ffmpeg_log(wav, af="ebur128=peak=true").split("Summary:")[-1]
    i, p = re.search(r"I:\s+(-?[\d.]+) LUFS", s), re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", s)
    return float(i.group(1)), float(p.group(1))


def longest(log, key):
    return max([float(x) for x in re.findall(key + r": ([\d.]+)", log)] or [0.0])


def longest_freeze(video):
    """(length, start) in s of the longest frozen picture (over 1.5 s), (0.0, None) if none. ffmpeg reports no length
    for a freeze that runs to the end of the video: it is counted up to there."""
    log = ffmpeg_log(video, vf="scale=270:-2,freezedetect=n=0.003:d=1.5")
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    lengths = [float(x) for x in re.findall(r"freeze_duration: ([\d.]+)", log)]
    if len(starts) > len(lengths):
        h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log).groups()
        lengths.append(int(h) * 3600 + int(m) * 60 + float(s) - starts[-1])
    return max(zip(lengths, starts), default=(0.0, None))


def music_gap(d, tm):
    """Voice level minus music+effects level, in dB, while the voice speaks (mix.wav = 0.8 * (voice + bed))."""
    import numpy as np
    from studio import read_wav
    mix, sr = read_wav(os.path.join(d, "audio", "mix.wav"))
    vo, _ = read_wav(os.path.join(d, "audio", "vo.wav"))
    n = min(len(mix), len(vo))
    a, b = int(tm["times"][0][0] * sr), int(tm["times"][-1][1] * sr)
    vo, bed = vo[:n][a:b], (mix[:n] / 0.8 - vo[:n])[a:b]
    db = lambda x: 20 * np.log10(float(np.sqrt(np.mean(x * x))) + 1e-9)
    return db(vo) - db(bed)


def history(name, n=10):
    """Scripts of the last n other videos (newest first)."""
    found = glob.glob(os.path.join(PROJECTS, "*", "scenes.json")) + glob.glob(os.path.join(PROJECTS, "series", "*", "*", "scenes.json"))
    found = [p for p in found if os.path.basename(os.path.dirname(p)) != name]
    found.sort(key=os.path.getmtime, reverse=True)
    return [load(p, {}).get("script", "") for p in found[:n]]


def similarity(script, others):
    words = lambda t: re.findall(r"[\w'-]+", _plain(t))
    return max([difflib.SequenceMatcher(None, words(script), words(o), autojunk=False).ratio() for o in others if o] or [0.0])


def sentences(words, times):
    """(start, end, text) of every sentence of the voice."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if re.search(r"[.!?…]$", w.strip("»\" ")) or i == len(words) - 1:
            out.append((times[cur[0]][0], times[cur[-1]][1], " ".join(words[j] for j in cur)))
            cur = []
    return out


def facts(d, project=None):
    """Everything the code measures on clip d. Pictures and mixed sound are measured only when the render is newer
    than plan.json (else they are None: « à mesurer après le rendu »)."""
    from studio import captions_vtt
    d = os.path.abspath(d)
    plan, tm = load(os.path.join(d, "plan.json")), load(os.path.join(d, "timings.json"))
    script = open(os.path.join(d, "script.txt"), encoding="utf-8").read()
    shots, sfx, hud = staged(d, plan, tm)
    out_mp4 = os.path.join(d, "out.mp4")
    fresh = os.path.exists(out_mp4) and os.path.getmtime(out_mp4) >= os.path.getmtime(os.path.join(d, "plan.json"))
    f = dict(words=tm["words"], times=tm["times"], duration=tm["duration"], shots=shots, sfx=sfx, hud=hud,
             first_action=first_action(plan, tm), captions=caption_boxes(captions_vtt(d, plan, tm)),
             hud_boxes=hud_boxes(plan), script=script, similarity=similarity(script, history(os.path.basename(d))),
             rendered=fresh, lufs=None, peak=None, mix_silence=None, freeze=None, music_gap=None, loop=None)
    # the last render's sounds (with the foley the engine adds when it renders) count too, even before a new render
    f["sfx"] = sorted(set(sfx) | {(e[0], e[1]) for e in load(os.path.join(d, "sfx.json"), [])})
    if fresh:
        film = os.path.join(project, "film.html") if project else ""
        if os.path.exists(film):  # the library's cut sounds (ref2) are rows of the film, not of sfx.json
            sec = re.search(r'<section id="bruitages">(.*?)</section>', open(film, encoding="utf-8").read(), re.S)
            f["sfx"] = sorted(f["sfx"] + [(float(t), n) for n, t in
                                          re.findall(r'src="[^"]*?([^/"]+?)\.\w+(?:#[^"]*)?"[^>]*at="([\d.]+)"', sec.group(1) if sec else "")])
        final = os.path.join(d, "audio", "final_audio.wav")
        f["lufs"], f["peak"] = loudness(final)
        f["mix_silence"] = longest(ffmpeg_log(final, af="silencedetect=noise=-35dB:d=0.4"), "silence_duration")
        f["freeze"] = longest_freeze(out_mp4)[0]
        f["music_gap"] = float(music_gap(d, tm))
        exp = os.path.join(project, "export.mp4") if project else ""  # the mastered, looped export when it is the newest
        f["loop"] = boucle.measure(exp if os.path.exists(exp) and os.path.getmtime(exp) >= os.path.getmtime(out_mp4) else out_mp4)
    return f


def code_checks(f):
    """{criterion: (ok, what was measured)} for the facts the code has; the rest is left to the jury or the render."""
    c, times, dur = {}, f["times"], f["duration"]
    c["premier_mot"] = (times[0][0] < 0.3, "premier mot à %.2f s" % times[0][0])
    cuts = [sum(f["shots"][:k]) for k in range(1, len(f["shots"]))]
    change = min([x for x in (cuts[0] if cuts else None, f["first_action"]) if x is not None] or [dur])
    c["premier_changement"] = (change < 1.0, "premier changement d'image à %.2f s" % change)
    cap = f["captions"][0] if f["captions"] else None
    c["texte_accroche"] = ((cap[0] < 1.0 and cap[2] <= 6) if cap else False,
                           ("premier texte « %s » à %.2f s, %d mot(s)" % (cap[1], cap[0], cap[2])) if cap else "aucun texte")
    sh = sorted(f["shots"])
    med = sh[len(sh) // 2] if len(sh) % 2 else (sh[len(sh) // 2 - 1] + sh[len(sh) // 2]) / 2
    long_ = [(_ts(sum(f["shots"][:k])), s) for k, s in enumerate(f["shots"]) if s > 2.5]
    c["plans"] = (0.8 <= med <= 1.3 and not long_, "%d plans, médiane %.2f s, plus long %.2f s%s" % (
        len(sh), med, sh[-1], "".join("; %s : %.2f s" % x for x in long_[:3])))
    ev = sorted({0.0, dur} | set(cuts) | {t for t, _ in f["sfx"]} | set(f["hud"]))
    gap, at = max(((b - a), a) for a, b in zip(ev, ev[1:]))
    c["ruptures"] = (gap <= 3.0, "plus long passage sans rupture : %.1f s à %s" % (gap, _ts(at)))
    wps = len(f["words"]) / max(0.1, times[-1][1] - times[0][0])
    c["debit"] = (3.5 <= wps <= 4.2, "%.2f mots par seconde" % wps)
    pause, at = max([(b[0] - a[1], a[1]) for a, b in zip(times, times[1:])] or [(0.0, 0.0)])
    worst = max(pause, f["mix_silence"] or 0.0)
    c["silences"] = (worst <= 0.4 + 1e-6, "plus longue pause de la voix %.2f s à %s%s" % (
        pause, _ts(at), "" if f["mix_silence"] is None else ", plus long silence du mix %.2f s" % f["mix_silence"]))
    if f["freeze"] is not None:
        c["image_figee"] = (f["freeze"] <= 1.5, "plus longue image figée %.1f s" % f["freeze"])
    ctas = [s for s in sentences(f["words"], times) if CTA.search(_plain(s[2]))]
    bad = [s for s in ctas if s[1] - s[0] > 2.0 or s[0] < dur - 3.0]
    c["cta"] = (not bad, "pas d'appel à l'action" if not ctas else "; ".join(
        "%s « %s » %.1f s" % (_ts(s[0]), s[2], s[1] - s[0]) for s in (bad or ctas)[:2]))
    x0, y0, x1, y1 = SAFE
    out = [("sous-titre « %s » à %s" % (t, _ts(t0)), b) for t0, t, _, b in f["captions"]] + \
          [("interface « %s »" % k, b) for k, b in f["hud_boxes"]]
    out = [(what, b) for what, b in out if b[0] < x0 or b[1] < y0 or b[2] > x1 or b[3] > y1]
    c["zones_sures"] = (not out, "tout est dans la zone sûre (%d, %d)-(%d, %d)" % SAFE if not out else "; ".join(
        "%s : %d,%d-%d,%d" % (what, *b) for what, b in out[:3]) + (" (+%d)" % (len(out) - 3) if len(out) > 3 else ""))
    most = max(f["captions"], key=lambda x: x[2]) if f["captions"] else None
    c["sous_titres"] = ((most[2] <= 4) if most else False,
                        "jusqu'à %d mot(s) : « %s » à %s" % (most[2], most[1], _ts(most[0])) if most else "aucun sous-titre")
    if f["lufs"] is not None:
        c["loudness"] = (-15 <= f["lufs"] <= -13 and f["peak"] <= -1.0, "%.1f LUFS, crête %.1f dBTP" % (f["lufs"], f["peak"]))
    if f["music_gap"] is not None:
        c["musique"] = (f["music_gap"] >= 12, "musique et bruitages %.1f dB sous la voix" % f["music_gap"])
    if f["loop"] is not None:
        sim, jump = f["loop"]
        c["raccord"] = (sim >= LOOP_SIM and jump <= LOOP_DB, "dernière image semblable à la première à %d %%, saut de volume %.1f dB" % (
            round(100 * sim), jump))
    hits = []
    for t in cuts:
        near = [n for s, n in f["sfx"] if abs(s - t) <= 0.25]
        hits.append(near[0] if near else None)
    on = [h for h in hits if h]
    rep = sum(1 for a, b in zip(on, on[1:]) if a == b)
    share = len(on) / len(cuts) if cuts else 1.0
    c["bruitages"] = (share >= 0.7 and not rep, "bruitage sur %d %% des coupes, %d répétition(s) de suite" % (
        round(100 * share), rep))
    c["originalite"] = (f["similarity"] < 0.6, "%d %% de ressemblance avec la plus proche des 10 dernières vidéos" % round(
        100 * f["similarity"]))
    return c


# ---------------------------------------------------------------- the total
def weights():
    """Points of each criterion: the grid's, or calibrated ones in <projects>/score_weights.json ({"id": points})."""
    w = {c[0]: c[2] for c in CRITERIA}
    w.update(load(os.path.join(PROJECTS, "score_weights.json"), {}))
    return w


def total(code, jury):
    """Score /100 from the code's checks and the jury's verdicts. Criteria not measured yet are left out (the score is
    over what was measured); one failed blocking criterion caps the score at 79."""
    w, crit = weights(), []
    for cid, bloc, _, blocking, label, how in CRITERIA:
        ok, why = code.get(cid) or jury.get(cid) or (None, "à mesurer après le rendu")
        crit.append(dict(id=cid, bloc=bloc, label=label, max=w[cid], points=w[cid] if ok else 0, ok=ok, mesure=why,
                         bloquant=blocking, source="code" if cid in code else "jury" if cid in jury else None))
    seen = [c for c in crit if c["ok"] is not None]
    mx = sum(c["max"] for c in seen)
    score = round(100 * sum(c["points"] for c in seen) / mx) if mx else 0
    blockers = [c["label"] for c in crit if c["bloquant"] and c["ok"] is False]
    if blockers:
        score = min(score, CAP)
    blocs = [dict(id=b, nom=n, points=sum(c["points"] for c in seen if c["bloc"] == b),
                  max=sum(c["max"] for c in seen if c["bloc"] == b), total=sum(c["max"] for c in crit if c["bloc"] == b))
             for b, n in BLOCKS.items()]
    return dict(score=score, plafonne=bool(blockers), bloquants=blockers, blocs=blocs, criteres=crit,
                a_mesurer=[c["label"] for c in crit if c["ok"] is None])


# ---------------------------------------------------------------- the jury and the corrector (claude -p)
def ask(prompt):
    """One `claude -p` turn, no tools, the prompt on stdin; the first JSON object of the answer."""
    exe = shutil.which("claude") or "claude"
    r = subprocess.run([exe, "-p"], input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=600)
    if r.returncode:
        raise SystemExit("Claude n'est pas connecté (page Connexions)." if "Not logged in" in r.stdout + r.stderr else
                         "Claude a échoué : " + (r.stderr or r.stdout)[-300:])
    m = re.search(r"\{.*\}", r.stdout, re.S)
    if not m:
        raise SystemExit("réponse de Claude sans JSON : " + r.stdout[-300:])
    return json.loads(m.group(0))


def brief(d, f):
    """What the critics see: the timed script, the shots and what the code measured. Never how it was written."""
    plan = load(os.path.join(d, "plan.json"))
    spans = R.beat_spans(plan, f["times"], f["duration"])
    text = "\n".join("[%s-%s] %s" % (_ts(a), _ts(b), s) for a, b, s in sentences(f["words"], f["times"]))
    beats = []
    for i, (b, (t0, _)) in enumerate(zip(plan["beats"], spans)):
        shots = [s.get("size", "?") for s in b.get("shots", [])] or ["auto"]
        acts = ["%s:%s" % (x.get("who"), x.get("do")) for x in b.get("do", [])]
        faces = ["%s:%s" % (x.get("who"), x.get("face")) for x in b.get("do", []) if x.get("face")]
        beats.append("[%s] beat %d, lieu %s, plans %s, actions %s, visages %s%s" % (
            _ts(t0), i, b.get("set"), ",".join(shots), ",".join(acts) or "-", ",".join(faces) or "-",
            ", interface %s" % json.dumps(b["hud"], ensure_ascii=False) if b.get("hud") else ""))
    return "Durée : %.1f s.\n\nVoix, phrase par phrase :\n%s\n\nPlans :\n%s" % (f["duration"], text, "\n".join(beats))


CRITIC = """Tu es un critique {role} très sévère de vidéos courtes verticales (TikTok, Reels, Shorts ; public 10-16 ans).
Tu n'as pas fait cette vidéo. Aucun bénéfice du doute : un critère n'est réussi que si tu peux le prouver dans ce qui
suit. Chaque critère raté a une preuve horodatée (« m:ss.s », le moment exact et ce qui manque).

Critères :
{criteria}

Mesures du code (exactes, ne les discute pas) :
{measures}

{brief}

Réponds seulement en JSON : {{"criteres": {{"<id>": {{"ok": true ou false, "preuve": "m:ss.s ..."}}, ...}}}}"""


def jury(d, f, code):
    """The 4 critics in parallel; a criterion passes only if every critic passes it (the lowest mark)."""
    criteria = "\n".join("- %s : %s" % (k, v) for k, v in JURY.items())
    measures = "\n".join("- %s : %s (%s)" % (cid, why, "ok" if ok else "raté") for cid, (ok, why) in code.items())
    b = brief(d, f)
    prompts = [CRITIC.format(role=r, criteria=criteria, measures=measures, brief=b) for r in ROLES.values()]
    with ThreadPoolExecutor(len(prompts)) as ex:
        answers = list(ex.map(ask, prompts))
    out = {}
    for cid in JURY:
        votes = [(role, (a.get("criteres") or {}).get(cid) or {}) for role, a in zip(ROLES, answers)]
        bad = [(role, v) for role, v in votes if v.get("ok") is not True]
        out[cid] = (not bad, "; ".join("[%s] %s" % (role, v.get("preuve") or "sans preuve") for role, v in bad)
                    or "réussi pour les 4 critiques")
    return out


CORRECTOR = """Tu corriges une vidéo courte verticale pour qu'elle gagne des points, avec les PLUS PETITES corrections
possibles, sans changer le sens de l'histoire ni la voix des personnages.

Critères ratés (avec la mesure ou la preuve) :
{fails}

{brief}

plan.json (beats numérotés à partir de 0 ; "at": "wN" = le N-ième mot du beat, compté à partir de 0) :
{plan}

Corrections possibles :
- {{"beat": i, "set": {{"<champ>": <valeur>}}}} remplace des champs d'un beat (shots, do, sfx, hud, place, set, life…),
  jamais "text" ni "speaker" ;
- {{"remplacer": "<mots exacts du script>", "par": "<nouveaux mots>"}} change quelques mots du script (la voix est
  refaite) ; seulement si aucune correction du plan ne suffit.
Corrige en priorité les critères bloquants. Réponds seulement en JSON :
{{"corrections": [...], "pourquoi": "<une phrase>"}}"""


def corrector(d, f, result):
    fails = "\n".join("- %s%s : %s" % (c["label"], " (BLOQUANT)" if c["bloquant"] else "", c["mesure"])
                      for c in result["criteres"] if c["ok"] is False)
    plan = load(os.path.join(d, "plan.json"))
    beats = [{k: v for k, v in b.items() if not k.startswith("_")} for b in plan["beats"]]
    return ask(CORRECTOR.format(fails=fails, brief=brief(d, f), plan=json.dumps(beats, ensure_ascii=False)))


def apply(d, corrections, script_ok):
    """Apply the corrector's fixes to plan.json, script.txt (and dialogue.json). Returns (done, refused) as text."""
    pj, sp, dj = (os.path.join(d, n) for n in ("plan.json", "script.txt", "dialogue.json"))
    plan, script, dia = load(pj), open(sp, encoding="utf-8").read(), load(dj)
    done, refused = [], []
    for c in corrections if isinstance(corrections, list) else []:
        if "beat" in c and isinstance(c.get("set"), dict):
            i, fields = c["beat"], {k: v for k, v in c["set"].items() if k not in ("text", "speaker")}
            if not isinstance(i, int) or not 0 <= i < len(plan["beats"]) or not fields:
                refused.append("beat %r : %s" % (i, json.dumps(c["set"], ensure_ascii=False)[:120]))
                continue
            plan["beats"][i].update(fields)
            done.append("beat %d : %s" % (i, ", ".join(sorted(fields))))
        elif c.get("remplacer") and isinstance(c.get("par"), str):
            old, new = c["remplacer"], c["par"]
            beats = [b for b in plan["beats"] if old in b["text"]]
            if not script_ok or script.count(old) != 1 or len(beats) != 1:
                refused.append("script « %s » -> « %s »" % (old, new))
                continue
            script = script.replace(old, new)
            beats[0]["text"] = beats[0]["text"].replace(old, new)
            for line in dia or []:
                line[1] = line[1].replace(old, new)
            done.append("script « %s » -> « %s »" % (old, new))
        else:
            refused.append(json.dumps(c, ensure_ascii=False)[:120])
    json.dump(plan, open(pj, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if any(x.startswith("script") for x in done):
        open(sp, "w", encoding="utf-8").write(script)
        if dia is not None:
            json.dump(dia, open(dj, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return done, refused


# ---------------------------------------------------------------- the loop
KEEP = ["plan.json", "script.txt", "timings.json", "captions.json", "dialogue.json", os.path.join("audio", "vo.wav")]


def snapshot(d):
    return {n: open(os.path.join(d, n), "rb").read() for n in KEEP if os.path.exists(os.path.join(d, n))}


def restore(d, snap):
    for n, data in snap.items():
        open(os.path.join(d, n), "wb").write(data)


def report(n, r, extra=""):
    lines = ["## Tour %s : %d/100%s" % (n, r["score"], " (plafonné à %d : %s)" % (CAP, ", ".join(r["bloquants"]))
                                       if r["plafonne"] else ""), "",
             " · ".join("%s %d/%d" % (b["nom"], b["points"], b["max"]) for b in r["blocs"]), ""]
    lines += ["- %s%s : %s" % (c["label"], " **(bloquant)**" if c["bloquant"] else "", c["mesure"])
              for c in r["criteres"] if c["ok"] is False]
    if r["a_mesurer"]:
        lines.append("- À mesurer après le rendu : " + ", ".join(r["a_mesurer"]))
    return "\n".join(lines + ([extra] if extra else []) + [""])


def save(d, project, result, log):
    for folder in [d] + ([project] if project and os.path.isdir(project) else []):
        json.dump(result, open(os.path.join(folder, "score.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        open(os.path.join(folder, "score_log.md"), "w", encoding="utf-8").write(log)


def autocorrect(d, project=None, revoice=None, check=None, preview=None, rounds=MAX_ROUNDS):
    """Score, correct, score again until >= 90, two rounds of < 2 points gained, or `rounds` rounds; the best
    version is put back. revoice(): redo the voice after a script change (None: script changes refused);
    check(): the plan's problems after a fix (a broken fix is undone); preview(): render a low-definition preview
    so pictures and sound are measured again. Returns the best result."""
    d = os.path.abspath(d)
    log = ["# Score de viralité : %s" % os.path.basename(d), ""]
    best, scores, changed = None, [], False
    for n in range(1, rounds + 1):
        f = facts(d, project)
        if preview and changed and not f["rendered"]:
            preview()
            f = facts(d, project)
        code = code_checks(f)
        r = total(code, jury(d, f, code))
        r["tour"] = n
        r["jury"] ={c["id"]: [c["ok"], c["mesure"]] for c in r["criteres"] if c["source"] == "jury"}
        scores.append(r["score"])
        print("score : tour %d, %d/100" % (n, r["score"]), flush=True)
        if best is None or r["score"] > best[0]["score"]:
            best = (r, snapshot(d))
        stop = "objectif atteint (%d ou plus)" % GOAL if r["score"] >= GOAL else \
            "deux tours de suite à moins de %d points de gain" % MIN_GAIN if len(scores) >= 3 and \
            scores[-1] - scores[-2] < MIN_GAIN and scores[-2] - scores[-3] < MIN_GAIN else \
            "%d tours faits" % rounds if n == rounds else None
        if stop:
            log.append(report(n, r, "Arrêt : %s." % stop))
            break
        fix = corrector(d, f, r)
        before, base = snapshot(d), len(check()) if check else 0
        done, refused = apply(d, fix.get("corrections"), revoice is not None)
        problems = check() if check and done else []
        if len(problems) > base:  # the fix broke the plan: undone
            restore(d, before)
            refused += done
            done = []
        if any(x.startswith("script") for x in done):
            revoice()
        changed = changed or bool(done)
        log.append(report(n, r, "\n".join(
            ["Corrections (%s) :" % (fix.get("pourquoi") or "sans raison donnée")] + ["- " + x for x in done or ["aucune"]] +
            (["- refusée : " + x for x in refused] if refused else []) +
            (["- annulées, le plan ne passe plus la vérification : " + "; ".join(problems)]
             if len(problems) > base else []))))
        if not done:
            log.append("Arrêt : aucune correction applicable.\n")
            break
    r, snap = best
    if snap != snapshot(d):
        restore(d, snap)
    log.append("**Meilleure version : tour %d, %d/100.** Scores des tours : %s.\n" % (
        r["tour"], r["score"], ", ".join(map(str, scores))))
    r["tours"] = scores
    r["modifie"] = r["tour"] > 1
    save(d, project, r, "\n".join(log))
    return r


def rescore(d, project=None):
    """After the final render: measure everything again, keep the jury's verdicts of the loop (same script and plan)."""
    d = os.path.abspath(d)
    old = load(os.path.join(d, "score.json"), {})
    jv = {k: tuple(v) for k, v in (old.get("jury") or {}).items()}
    f = facts(d, project)
    code = code_checks(f)
    r = total(code, jv if jv else jury(d, f, code))
    r.update(tour=old.get("tour", 1), tours=old.get("tours", []), modifie=old.get("modifie", False),
             jury={c["id"]: [c["ok"], c["mesure"]] for c in r["criteres"] if c["source"] == "jury"})
    p = os.path.join(d, "score_log.md")
    log = open(p, encoding="utf-8").read() if os.path.exists(p) else "# Score de viralité : %s\n" % os.path.basename(d)
    save(d, project, r, log.rstrip() + "\n\n" + report("final (après le rendu)", r))
    print("score final : %d/100" % r["score"], flush=True)
    return r
