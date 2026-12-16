"""Style « référence 2 » (docs/analyse-reference-2.md), for a clip whose plan.json says "style": "ref2".

- rhythm: a staged shot longer than 1.5 s is cut in parts of ~1 s, every other one punched in (no re-render);
- a game HUD on its own track: countdown, XP/percentage bar with its "+N %", incoming call, sunburst title card;
- captions a phrase at a time, with who speaks above it (NARRATEUR, or the beat's "speaker");
- a warm window-sun look (render) and a softer, warmer grade (post);
- sound effects and a continuous music bed from OpenFilm's free library (CC0), credited in CREDITS.md;
- named animation presets (a beat's "presets") expanded into the engine's own verbs.

plan.json, beyond the engine's fields (all optional):
  "style": "ref2"
  beat "speaker": "jax"                                   who says this beat's text (else the narrator)
  beat "hud": {"kind": "timer", "label": "TEMPS RESTANT", "value": "6 H"}      or "from": 598 (seconds, counts down)
              {"kind": "bar", "label": "GLOW-UP", "from": 56, "to": 81}       fills, with "+25 %" popping
              {"kind": "phone", "name": "Léa"}                                incoming call
              {"kind": "card", "text": "PLUS QUE 6 H"}                        full-screen sunburst title
              (a list for several; "for": seconds on screen, else the beat's length)
  beat "presets": [{"who": "jax", "preset": "panique", "at": "w3"}]   moved into "do" before the render (the engine's
              own check does not know them)
"""
import glob
import json
import math
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
from paths import TS, PROJECTS, ASSETS as ASSETS_LIBRES  # noqa: E402
REPO = os.path.dirname(os.path.dirname(HERE))
OPENFILM = os.environ.get("OPENFILM_BIN") or os.path.join(
    REPO, "openfilm", "packages", "openfilm", ".dev", "bin", "openfilm.cmd" if os.name == "nt" else "openfilm")

# ---------------------------------------------------------------- the style's knobs
# ref2 is one style among others: styles/ref2.json; a copied style (copier_style.py) has the same knobs
REF2 = json.load(open(os.path.join(HERE, "styles", "ref2.json"), encoding="utf-8"))


def load(name):
    """Knobs of a plan's "style": "ref2", or "perso:<id>" (STUDIO_PROJECTS/styles/<id>/style.json, over ref2's
    knobs); None for a style without them (roblox, cartoon)."""
    name = str(name or "")
    if name == "ref2":
        return REF2
    if not name.startswith("perso:"):
        return None
    p = os.path.join(PROJECTS, "styles", name[6:], "style.json")
    if not re.fullmatch(r"[a-z0-9_]+", name[6:]) or not os.path.exists(p):
        raise ValueError("style inconnu : %s (Styles, « Copier un style… »)" % name)
    st = json.load(open(p, encoding="utf-8"))
    return {k: dict(REF2[k], **st[k]) if isinstance(REF2.get(k), dict) and isinstance(st.get(k), dict)
            else st.get(k, REF2.get(k)) for k in set(REF2) | set(st)}


# ---------------------------------------------------------------- rhythm: punch-ins
# measured on the reference: median shot 0.8-1.2 s
LONG, PART, ZOOM = REF2["punch"]["long"], REF2["punch"]["part"], REF2["punch"]["zoom"]


def punch_zooms(shots, fps, st=REF2):
    """shots: frame counts of consecutive staged shots -> zoom of every frame (1.0, or the style's zoom on every
    other part of a shot longer than its "long")."""
    p, out = st["punch"], []
    for n in shots:
        parts = 1 if n <= p["long"] * fps else max(2, round(n / (p["part"] * fps)))
        out += [p["zoom"] if (k * parts // n) % 2 else 1.0 for k in range(n)]
    return out


def visible_shots(shots, fps, st=REF2):
    """Shot lengths in seconds as seen once punched in."""
    z, out, run = punch_zooms(shots, fps, st), [], 0
    bounds = set()
    acc = 0
    for n in shots:
        acc += n
        bounds.add(acc)
    for k in range(len(z)):
        run += 1
        if k + 1 == len(z) or (k + 1) in bounds or z[k + 1] != z[k]:
            out.append(run / fps)
            run = 0
    return out


def shot_frames(story, i):
    """Frame counts of segment i's staged shots (its camera cuts split it)."""
    f0, f1 = story.frames_of(*story.SEGMENTS[i][1:3])
    n = f1 - f0
    cuts = sorted({0} | {round(c[0] * story.FPS) for c in story.build(i).cuts if c[0] > 0.05})
    cuts = [c for c in cuts if c < n] + [n]
    return [b - a for a, b in zip(cuts, cuts[1:])]


def punch_in(files, zooms):
    """Zoom frames in place about the upper middle, where faces are."""
    import cv2

    def one(job):
        p, z = job
        if z == 1.0:
            return
        im = cv2.imread(p)
        h, w = im.shape[:2]
        cw, ch = round(w / z), round(h / z)
        x0, y0 = (w - cw) // 2, min(h - ch, max(0, round(h * 0.42 - ch / 2)))
        cv2.imwrite(p, cv2.resize(im[y0:y0 + ch, x0:x0 + cw], (w, h), interpolation=cv2.INTER_CUBIC))
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as ex:
        list(ex.map(one, zip(files, zooms)))


# ---------------------------------------------------------------- look and grade
LOOK = dict(  # warm late sun through the windows; softer colour than the house look
    exposure=0.15, sat=0.95, contrast=0.06, lift=(0.02, 0.008, 0.0), bloom=0.55, bloom_threshold=0.8, bloom_size=0.6,
    sun=dict(energy=3.2, elev=24.0, az=-55.0, color="#ffc27a", angle=3.0, shadow=True),
    ambient=dict(color="#e9d3c2", strength=0.5),
    window_sun=True)  # indoor sets open their windows and the sun comes in (engine sets_school)
GRADE = dict(  # measured SATAVG ~23 on rendered frames (reference ~22, house look 38); sat, contrast, warm: ref2.json
    clarity=0.3, clarity_sigma=0.022, black=0.01, gamma=0.95, vibrance=0.15,
    shadow_cool=0.0, green_damp=0.3, green_warm=0.10, **REF2["look"])


def grade_of(st):
    """The engine's grade preset of a style: ref2's, with the style's saturation, contrast and warmth."""
    return dict(GRADE, **st["look"])

PRESETS = {  # name -> engine verbs, "at" in seconds after the preset's own "at"
    "panique": [{"do": "shock"}, {"do": "pose", "pose": "hands_on_head", "face": "terror", "at": 0.4}],
    "fou_rire": [{"do": "pose", "pose": "hips", "face": "joy"}, {"do": "nod", "at": 0.3}],
    "honte": [{"do": "pose", "pose": "facepalm", "face": "blushing"}],
    "triomphe": [{"do": "hop"}, {"do": "pose", "pose": "both_arms_up", "face": "grin", "at": 0.3}],
    "reflexion": [{"do": "pose", "pose": "think", "face": "sus"}],
    "colere": [{"do": "point", "face": "furious"}],
    "chute": [{"do": "fall"}, {"do": "face", "face": "dizzy", "at": 0.5}],
    "salut": [{"do": "wave", "face": "happy"}],
    "frime": [{"do": "pose", "pose": "flex_r", "face": "smug"}],
    "bof": [{"do": "pose", "pose": "shrug", "face": "neutral"}],
    "pleure": [{"do": "pose", "pose": "hands_on_face", "face": "sob"}],
    "gene": [{"do": "pose", "pose": "headscrub", "face": "worried"}],
}


def shift(at, dt):
    """An engine "at" ("w3", "w3+0.2", or seconds) moved by dt seconds."""
    if not dt:
        return at
    if isinstance(at, (int, float)):
        return round(at + dt, 3)
    m = re.fullmatch(r"w(\d+)([+-][\d.]+)?", str(at))
    if not m:
        raise ValueError("at inconnu : %r" % at)
    return "w%s%+.2f" % (m.group(1), float(m.group(2) or 0) + dt)


def prepare(plan):
    """plan.json as the engine reads it: presets expanded; a ref2 or cartoon plan's beats get the warm look (unless set)."""
    for b in plan["beats"]:
        for d in b.pop("presets", []):
            if d["preset"] not in PRESETS:
                raise ValueError("preset inconnu : %s (connus : %s)" % (d["preset"], ", ".join(PRESETS)))
            at = d.get("at", 0)
            b.setdefault("do", []).extend(dict(s, who=d["who"], at=shift(at, s.get("at", 0)))
                                          for s in PRESETS[d["preset"]])
        if (plan.get("style") in ("ref2", "cartoon") or str(plan.get("style", "")).startswith("perso:")) \
                and "look" not in b:   # cartoon: the same warm window sun
            b["look"] = json.loads(json.dumps(LOOK))
    return plan


# ---------------------------------------------------------------- beat timing
def beat_spans(plan, times, duration):
    """(start, end) in seconds of every beat: its first word's time (beats hold the script's words in order)."""
    starts, k = [], 0
    for b in plan["beats"]:
        starts.append(times[min(k, len(times) - 1)][0])
        k += len(b["text"].split())
    if k != len(times):
        raise ValueError("les beats ont %d mots, la voix %d" % (k, len(times)))
    return list(zip(starts, starts[1:] + [duration]))


# ---------------------------------------------------------------- captions
# cue box inside score.SAFE (x 60-960, centre 510, not the frame's 540); a word wider than the box breaks
CUE_BOX, CUE_WRAP = "position:47% size:82% align:center", "overflow-wrap: anywhere; "
def vtt_phrases(words, times, duration, speakers, st=REF2):
    """A phrase at a time (<= the style's words, cut at punctuation or a new speaker), who speaks in a pill above it."""
    c = st["sous_titres"]
    o = c.get("contour")
    head = ["WEBVTT", "", "STYLE",
            "::cue { font-family: 'Arial Black', Arial, sans-serif; font-weight: 900; font-size: %dpx; color: %s; "
            "background: transparent; line-height: 1.15; %stext-shadow: %s; }" % (
                c["taille"], c["couleur"], CUE_WRAP, "4px 4px 0 {0}, -4px -4px 0 {0}, 4px -4px 0 {0}, -4px 4px 0 {0}, 0 0 10px {0}"
                .format(o) if o else "0 2px 6px rgba(0,0,0,.6)"),
            "::cue(.qui) { font-size: 36px; color: #111; background: #ffe11a; border-radius: 14px; padding: 2px 16px; "
            "text-shadow: none; }", ""]
    ts = lambda s: "%02d:%02d:%06.3f" % (s // 3600, s % 3600 // 60, s % 60)
    cues, cur = [], []
    for i, w in enumerate(words):
        if cur and (speakers[i] != speakers[cur[0]] or len(cur) >= c["mots"]
                    or len(" ".join(words[j] for j in cur + [i])) > 40):  # long words: 3 lines at most, above y 1500
            cues.append(cur)
            cur = []
        cur.append(i)
        if re.search(r"[.!?,;:…]$", w.strip("»\"")):
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    out = head
    for n, cue in enumerate(cues, 1):
        text = " ".join(words[i] for i in cue).strip(" «»\"")
        text = text.upper() if c["majuscules"] else text
        t0, t1 = times[cue[0]][0], (times[cue[-1] + 1][0] if cue[-1] + 1 < len(words) else duration)
        if text and t1 > t0:
            out += ["p%d" % n, "%s --> %s line:%d%% %s" % (ts(t0), ts(t1), c["ligne"], CUE_BOX),
                    "<c.qui>%s</c>" % speakers[cue[0]].upper(), text, ""]
    return "\n".join(out)


def speakers_of(plan):
    """Who says every word: the beat's "speaker", else the narrator."""
    out = []
    for b in plan["beats"]:
        out += [b.get("speaker") or "narrateur"] * len(b["text"].split())
    return out


# ---------------------------------------------------------------- HUD
# inside the TikTok/Reels/Shorts safe zone (score.SAFE: x 60-960, y 220-1500); hud.html insets panels 70/20 px
BOXES = {"timer": (0, 210, 1030, 300), "bar": (0, 210, 1030, 300), "phone": (190, 250, 700, 1230),
         "card": (0, 0, 1080, 1920)}


def hud_clips(plan, spans, out, grid=()):
    """Write hud/hud_NN.html (pages from hud.html) and return their film.html rows.
    grid: the music's beats, a widget pops on the nearest one within audio.TOL."""
    import audio
    page = open(os.path.join(HERE, "hud.html"), encoding="utf-8").read()
    os.makedirs(os.path.join(out, "hud"), exist_ok=True)
    rows, n = [], 0
    for b, (t0, t1) in zip(plan["beats"], spans):
        items = b.get("hud") or []
        for k, h in enumerate(items if isinstance(items, list) else [items]):
            if h.get("kind") not in BOXES:
                raise ValueError("hud inconnu : %r" % h)
            n += 1
            x, y, w, hh = BOXES[h["kind"]]
            y += 320 * k if h["kind"] in ("timer", "bar") else 0
            ln = float(h.get("for", t1 - t0))
            at = audio.snap([t0 + POP], grid)[0] - POP
            open(os.path.join(out, "hud", "hud_%02d.html" % n), "w", encoding="utf-8").write(
                page.replace("/*P*/{}", json.dumps(dict(h, w=w, h=hh), ensure_ascii=False)))
            rows.append('  <iframe id="hud_%02d" title="%s" src="hud/hud_%02d.html#t=0,%.3f" at="%.3f" '
                        'style="left: %dpx; top: %dpx; width: %dpx; height: %dpx"></iframe>'
                        % (n, h["kind"], n, ln, at, x, y, w, hh))
    return rows


# ---------------------------------------------------------------- sound from OpenFilm's library
# what the engine's foley does not play already (it has falls, jumps, steps, and a whoosh when the place changes):
# plan event -> sound type (sons_types.json), and its volume
TYPE_OF = {"cut": ("whoosh", 0.35), "shock": ("hit", 0.6), "point": ("pop", 0.6), "timer": ("tic", 0.6),
           "bar": ("ding", 0.6), "phone": ("sonnerie", 0.6), "card": ("boom", 0.6)}
MUSIC = "playful cartoon comedy background loop"
POP = 0.15  # a HUD widget pops this long after it appears, after the cut's whoosh


def library(prompt, kind, project, cache, pick=0):
    """pick-th match (0 = best) in OpenFilm's free library, copied into project/assets: (file, name, id)."""
    if (prompt, pick) in cache:
        return cache[(prompt, pick)]
    env = dict(os.environ, OPENFILM_NO_BROWSER="1")
    run = lambda *a: subprocess.run([OPENFILM, "media", "get", kind + "-search", *a], cwd=project, env=env,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    shell=os.name == "nt").stdout
    found = re.search(r"^\s*%d\. (.+?)\s{2,}.*\n\s*(\S+/\S+)" % (pick + 1),
                      run("--prompt", prompt) if kind == "sfx" else run("--prompt", prompt, "--sec", "60"), re.M)
    if not found:
        cache[(prompt, pick)] = None
        return None
    got = re.search(r"(assets/\S+)", run("--take", found.group(2)))
    cache[(prompt, pick)] = (got.group(1), found.group(1), found.group(2)) if got else None
    return cache[(prompt, pick)]


def at_seconds(at, b0, times, start):
    """An engine "at" inside a beat -> film seconds. b0: the beat's first word."""
    if isinstance(at, (int, float)):
        return start + at
    m = re.fullmatch(r"w(\d+)([+-][\d.]+)?", str(at))
    return times[min(b0 + int(m.group(1)), len(times) - 1)][0] + float(m.group(2) or 0)


def sound_events(plan, spans, times, duration, project, st=REF2):
    """Sounds for cuts, actions and HUD: [(type, seconds, volume)] (audio.soundtrack turns them into sounds).
    The style's "sons": the cut's sound type (none: no cut sound) and its density (0.5: every other sound)."""
    global LAST_ASSETS
    LAST_ASSETS = assets_used(os.path.join(TS, "bounce", "clips", os.path.basename(os.path.normpath(project))))
    sfx, b0, place = [], 0, None
    for b, (t0, t1) in zip(plan["beats"], spans):
        if b.get("set") == place:
            sfx.append(("cut", max(0.0, t0 - 0.15)))
        place = b.get("set")
        own = {s[1] for s in b.get("sfx", [])}  # the engine already plays these
        for d in b.get("do", []):
            if d.get("do") in TYPE_OF and d.get("at") not in own:
                sfx.append((d["do"], at_seconds(d.get("at", 0), b0, times, t0)))
        items = b.get("hud") or []
        sfx += [(h["kind"], t0 + POP) for h in (items if isinstance(items, list) else [items])]
        b0 += len(b["text"].split())
    cut, d = st["sons"].get("coupe"), min(1.0, st["sons"].get("densite", 1.0))
    ev = [(cut if k == "cut" else TYPE_OF[k][0], t, TYPE_OF[k][1]) for k, t in sorted(sfx, key=lambda s: s[1])
          if t < duration and (k != "cut" or cut)]
    return [e for i, e in enumerate(ev) if int((i + 1) * d) > int(i * d)]


LAST_ASSETS = []  # shortcut: set by sound_events for credits(); pass assets explicitly if credits is called alone


def assets_used(clip):
    """Catalogue keys of the free assets the render placed (the engine writes assets_used.json per segment)."""
    return sorted({k for p in glob.glob(os.path.join(clip, "segs", "*", "frames", "assets_used.json"))
                   for k in json.load(open(p, encoding="utf-8"))})


def credits(used, assets=None, catalogue=None):
    """CREDITS.md: the sounds (used: id -> name, or (name, licence); else CC0, OpenFilm's library), then each free
    asset with its source, author and licence (catalogue.json)."""
    lines = ["# Crédits sons", "", "Sons libres : banque du moteur (Kenney, BigSoundBank) et bibliothèque d'OpenFilm.", ""]
    lines += ["- %s (`%s`) : %s" % ((v, sid, "CC0") if isinstance(v, str) else (v[0], sid, v[1]))
              for sid, v in sorted(used.items())]
    assets = LAST_ASSETS if assets is None else assets
    if assets:
        if catalogue is None:
            cp = os.path.join(ASSETS_LIBRES, "catalogue.json")
            catalogue = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
        lines += ["", "# Crédits images et modèles 3D", ""]
        for k in assets:
            c = catalogue.get(k, {})
            lines.append("- `%s` : %s, %s, licence %s (%s)" % (k, c.get("source", "?"), c.get("author", "?"),
                                                              c.get("licence", "inconnue"), c.get("url", "")))
    return "\n".join(lines) + "\n"


def render_export(project, fps):
    """export.mp4 drawn by OpenFilm from film.html, so it has the HUD, the captions and the library's sounds."""
    subprocess.run([OPENFILM, "film", "render", "--fps", str(fps), "--loudness", "-14", "--out",
                    os.path.join(project, "export.mp4")], cwd=project, env=dict(os.environ, OPENFILM_NO_BROWSER="1"),
                   check=True, shell=os.name == "nt")
