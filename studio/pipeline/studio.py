"""Studio TikTok: story -> finished OpenFilm project, with no stop for validation.

    python studio/pipeline/studio.py make  <name> --story "idea or full script" [--mode court|moyen|long] [--cast "..."]
    python studio/pipeline/studio.py scene <name> <k>     re-render scene k only (after editing its beats in plan.json)
    python studio/pipeline/studio.py assemble <name>      rebuild the project folder from what is rendered
    python studio/pipeline/studio.py refs <name>          references: search what is missing, rebuild (no re-render)
    python studio/pipeline/studio.py qc <name>            pre-export checklist on export.mp4 (assemble runs it too): qc.json
    python studio/pipeline/studio.py score <name> [--rendu] [--apercu]   viral score + auto-correction (score.py)
    python studio/pipeline/studio.py traduire <name> --langue en|es   same images, translated voice: export.<lang>.mp4
    python studio/pipeline/studio.py format <name> --format 16:9|1:1  from the vertical master: export.16x9.mp4, export.1x1.mp4

Drives Town Story Engine (TOWN_STORY_DIR, see paths.py) and Claude Code (`claude -p`, the
person's own plan) for writing and staging. Writes STUDIO_PROJECTS/<name>/ (default <repo>/projets): film.html with
one video clip per scene (a place) end to end, voice and music+effects as two continuous tracks, word-by-word
captions (captions.vtt), export.mp4 (captions burned in, mastered sound) and scenes.json.
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave

import audio as A
import boucle
import dialogue as D
import lipsync
import inspiration as INS
import qc as QC
import refs as RF
import score as SC
import style_ref2 as R
import versions as V

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
from paths import TS, PROJECTS  # noqa: E402  (the same folders on every computer)
CLIPS = os.path.join(TS, "bounce", "clips")
VENV = os.path.join(TS, ".venv", "Scripts" if os.name == "nt" else "bin")
PY = os.path.join(VENV, "python.exe" if os.name == "nt" else "python")

# mode -> (min s, max s, target s): the voice is fitted to the target
MODES = {"court": (61, 90, 61), "moyen": (91, 180, 120), "long": (181, 480, 300)}
WORDS_PER_S = 3.65  # measured: 223 words of French with the free voice = 61.0 s (fewer words never reach the target)
# render profiles (--qualite): samples and EEVEE preset; the rest (textures, rim light, raytracing, light probes) is
# rendu_blender.py, run by the engine's renderer (STUDIO_QUALITY_SCRIPT, engine patch 04)
PROFILS = {"brouillon": ("8", "preview"), "normal": ("24", "final"), "haute": ("64", "final")}
RENDU = os.path.join(HERE, "rendu_blender.py")
CARTOON = os.path.join(REPO, "studio", "look", "cartoon.py")  # the « Cartoon 3D » look, run by the engine's renderer
# free French voice until an ElevenLabs key is set (Connexions page); then ElevenLabs (multilingual model)
EDGE_VOICE = os.environ.get("STUDIO_EDGE_VOICE", "fr-FR-RemyMultilingualNeural")
ELEVEN_VOICE = os.environ.get("STUDIO_ELEVEN_VOICE", "")


def env():
    e = dict(os.environ)
    e["PATH"] = VENV + os.pathsep + e["PATH"]  # `python` = Town Story's venv, for us and for Claude
    e["PYTHONIOENCODING"] = "utf-8"
    return e


def run(cmd):
    print("  >", " ".join(os.path.basename(c) for c in cmd[:3]), "...", flush=True)
    subprocess.run(cmd, cwd=TS, env=env(), check=True)


def vram_gb():
    """Dedicated memory of the biggest graphics card, GB (Windows registry); 0 when unknown."""
    try:
        import winreg
        best = 0
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                        best = max(best, winreg.QueryValueEx(sub, "HardwareInformation.qwMemorySize")[0])
                except OSError:
                    pass
        return best / 2 ** 30
    except Exception:
        return 0.0


def jobs_for(vram, qualite):
    """Segments rendered at once: measured at 1080x1920 (RX 7800 XT 16 GB): ~3.5 GB for the desktop and Blender's
    first copy, ~2 GB per extra one (3 GB in haute); 4 at once was 10 % faster than 3, more no longer helps."""
    if not vram:
        return 3
    return max(1, min(4, 1 + int((vram - 3.5) // (3.0 if qualite == "haute" else 2.0))))


def final(a):
    """story_render.py arguments of the chosen profile (--qualite), its renderer script, and --jobs (auto: by VRAM)."""
    os.environ.update(STUDIO_QUALITY_SCRIPT=RENDU, STUDIO_QUALITE=a.qualite)
    samples, quality = PROFILS[a.qualite]
    jobs = str(jobs_for(vram_gb(), a.qualite)) if a.jobs == "auto" else a.jobs
    return ["--res", "1080x1920", "--samples", samples, "--quality", quality, "--jobs", jobs]


def claude(prompt):
    """One headless Claude Code turn inside Town Story Engine (its CLAUDE.md and skills apply)."""
    tools = ["Read", "Write", "Edit", "Glob", "Grep", "Bash(python make_video.py:*)"]
    exe = shutil.which("claude") or "claude"
    r = subprocess.run([exe, "-p", prompt, "--permission-mode", "acceptEdits", "--allowedTools", *tools],
                       cwd=TS, env=env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
    if r.returncode and "Not logged in" in r.stdout + r.stderr:  # before printing Claude's own English line
        sys.exit("Claude n'est pas connecté sur ce PC : lance « claude » une fois dans un terminal pour te connecter.")
    print(r.stdout[-1500:], flush=True)
    if r.returncode:
        sys.exit("claude a échoué : " + r.stderr[-800:])


def skill(name):
    """A skill's body (front matter dropped)."""
    text = open(os.path.join(REPO, "skills", name, "SKILL.md"), encoding="utf-8").read()
    return text.split("---", 2)[2].strip() if text.startswith("---") else text


VOICES = os.path.join(PROJECTS, "voix.json")  # {avatar or "narrateur": {provider, voice, label}}, from the Personnages page


def voice(name, target):
    d = os.path.join(CLIPS, name)
    for f in glob.glob(os.path.join(d, "audio", "vo_raw.*")):
        os.remove(f)
    sys.path.insert(0, TS)
    import settings
    lines = D.load(d)
    if lines:  # a dialogue: each line with its speaker's voice
        chosen = json.load(open(VOICES, encoding="utf-8")) if os.path.exists(VOICES) else {}
        cast = json.load(open(os.path.join(d, "plan.json"), encoding="utf-8")).get("cast", {})
        eleven = bool(settings.key("ELEVENLABS_API_KEY"))
        narrator = dict(provider="elevenlabs", voice=ELEVEN_VOICE) if eleven and ELEVEN_VOICE else None
        voices = D.plan_voices(lines, cast, dict({D.NARRATOR: narrator} if narrator else {}, **chosen), eleven, EDGE_VOICE)
        for who, v in voices.items():
            print("  voix de %s : %s (%s)" % (who, v["voice"], v["provider"]), flush=True)
        D.make_voice(d, lines, voices, PY, TS)
    elif settings.key("ELEVENLABS_API_KEY"):
        prov = ["--provider", "elevenlabs"] + (["--voice", ELEVEN_VOICE] if ELEVEN_VOICE else [])
    else:
        prov = ["--provider", "edge", "--voice", EDGE_VOICE]
    if not lines:
        run([PY, os.path.join("audio_tools", "make_voice.py"), d] + prov)
    # vo_prep only speeds up: pauses kept up to 0.4 s so a French script of ~3.65 words/s still reaches the target
    run([PY, os.path.join("bounce", "tools", "vo_prep.py"), d, os.path.join(d, "script.txt"), str(target), "0.4"])


def load_story(d):
    spec = importlib.util.spec_from_file_location("story_" + os.path.basename(d), os.path.join(d, "story.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MAX_SHOT, FIRST_CUT = 2.5, 2.0  # retention: shots of 1.3-2.4 s, first cut before 2 s


def shot_lengths(d):
    """Every shot's length in seconds, all beats in order (a beat starts a shot; its camera cuts split it)."""
    os.chdir(TS)  # the staging code reads assets relative to the engine
    story = load_story(d)
    out = []
    for i in range(len(story.SEGMENTS)):
        S = story.build(i)
        cuts = sorted({0.0} | {c[0] for c in S.cuts if c[0] > 0.05}) + [S.duration]
        out += [b - a for a, b in zip(cuts, cuts[1:])]
    return out


def rhythm_problems(lengths, mx=MAX_SHOT, first=FIRST_CUT):
    """What breaks the rhythm: shots longer than mx, a first cut at first s or later (a style's "rythme")."""
    p = ["plan %d : %.2f s (max %.1f s)" % (k + 1, s, mx) for k, s in enumerate(lengths) if s > mx]
    if lengths and lengths[0] >= first:
        p.append("première coupe à %.2f s (doit être avant %.1f s)" % (lengths[0], first))
    return p


def style_notes(st):
    """(shortest shot, longest shot, first cut, hook line for the script prompt) of a style, else the house rhythm."""
    if not st:
        return 1.3, MAX_SHOT, FIRST_CUT, ""
    r, h = st["rythme"], st.get("accroche")
    hook = ("Accroche sur le modèle du style choisi (invente tes propres mots) : %s, %d mots environ.\n" % (
        {"question": "une question", "chiffre": "un chiffre fort", "interpellation": "une adresse directe au spectateur",
         "exclamation": "une exclamation", "affirmation": "une affirmation choc"}.get(h["modele"], h["modele"]), h["mots"])
        if h else "")
    return r["plan_min"], r["plan_max"], r["premiere_coupe"], hook


def scenes_of(segments):
    """Consecutive segments in the same set = one scene. segments: (name, t0, t1, set, fn) -> [(set, [indexes])]"""
    out = []
    for i, s in enumerate(segments):
        if out and out[-1][0] == s[3]:
            out[-1][1].append(i)
        else:
            out.append((s[3], [i]))
    return out


def vtt(words, times, duration):
    """One cue per word, lowercase, big and centred just below the middle (the house caption style)."""
    lines = ["WEBVTT", "", "STYLE", "::cue { font-family: 'Arial Black', Arial, sans-serif; font-weight: 900; "
             "font-size: 92px; color: #fff; background: transparent; " + R.CUE_WRAP +
             "text-shadow: 4px 4px 0 #000, -4px -4px 0 #000, 4px -4px 0 #000, -4px 4px 0 #000, 0 0 10px #000; }", ""]
    ts = lambda s: "%02d:%02d:%06.3f" % (s // 3600, s % 3600 // 60, s % 60)
    k = 0
    for i, w in enumerate(words):
        text = w.strip('".,!?;:«»¿¡…').lower()
        t0 = times[i][0]
        t1 = times[i + 1][0] if i + 1 < len(words) else duration
        if text and t1 > t0:
            k += 1
            lines += ["w%d" % k, "%s --> %s line:58%% %s" % (ts(t0), ts(t1), R.CUE_BOX), text, ""]
    return "\n".join(lines)


def read_wav(p):
    import numpy as np
    w = wave.open(p)
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    return x.reshape(-1, w.getnchannels()).mean(axis=1), w.getframerate()


def write_wav(p, x, sr):
    import numpy as np
    w = wave.open(p, "w")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    w.close()


def stems(d, out):
    """Voice and music+effects as two tracks, from mix.py's unmastered mix (= 0.8 * (voice + bed)), both scaled by
    the same gain as the mastered mix so together they are as loud.
    shortcut: no compressor on the stems (OpenFilm mixes them linearly); export.mp4 keeps the mastered sound."""
    import numpy as np
    mix, sr = read_wav(os.path.join(d, "audio", "mix.wav"))
    vo, sr2 = read_wav(os.path.join(d, "audio", "vo.wav"))
    assert sr == sr2, (sr, sr2)
    vo = np.pad(vo, (0, max(0, len(mix) - len(vo))))[:len(mix)] * 0.8
    master, _ = read_wav(os.path.join(d, "audio", "final_audio.wav"))
    rms = lambda x: float(np.sqrt(np.mean(x * x))) + 1e-9
    g = rms(master) / rms(mix)
    write_wav(os.path.join(out, "audio", "voix.wav"), vo * g, sr)
    write_wav(os.path.join(out, "audio", "fond.wav"), (mix - vo) * g, sr)


def scene_clip(d, story, idx, dst, st=None, soft=False):
    """Graded frames of segments idx -> one silent mp4 (captions are a track, not burned in).
    st: a style's knobs (ref2 or a copied style): its grade, and long shots punched in (style_ref2).
    soft: the reference-2 grade only (cartoon)."""
    sys.path.insert(0, os.path.join(TS, "bounce", "tools"))
    import grade
    import post
    tmp = dst + ".frames"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    pairs = []
    for i in idx:
        f0, f1 = story.frames_of(story.SEGMENTS[i][1], story.SEGMENTS[i][2])
        src = sorted(glob.glob(os.path.join(d, "segs", str(i), "frames", "*.png")))[: f1 - f0]
        if len(src) != f1 - f0:
            sys.exit("plan %d : %d images au lieu de %d, relance le rendu" % (i, len(src), f1 - f0))
        pairs += [(s, os.path.join(tmp, "%04d.png" % (len(pairs) + k + 1))) for k, s in enumerate(src)]
    grade.PRESETS["chaud"] = R.grade_of(st or R.REF2)
    grade.grade_files(pairs, "chaud" if st or soft else "vivid")
    if st:
        os.chdir(TS)  # the staging code reads assets relative to the engine
        R.punch_in([q for _, q in pairs], R.punch_zooms([n for i in idx for n in R.shot_frames(story, i)], story.FPS, st))
    post.encode(tmp, dst[:-4] + ".part.mp4", story.FPS)
    os.replace(dst[:-4] + ".part.mp4", dst)  # interrupted: the previous clip stays whole
    shutil.rmtree(tmp)


FILM = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=1080, height=1920">
<title>%(name)s</title>
</head>
<body>
<section id="sous-titres">
  <track kind="captions" src="captions.vtt" srclang="fr" label="Mot à mot">
</section>
<section id="scenes">
%(clips)s
</section>
%(extra)s<section id="voix">
  <audio id="voix" src="audio/voix.wav#t=0,%(dur).3f"></audio>
</section>
<section id="fond">
  <audio id="fond" src="audio/fond.wav#t=0,%(dur).3f"></audio>
</section>
</body>
</html>
"""


def film_html(name, clips, dur, hud=(), sfx=(), music=(), refs=()):
    """hud: page rows on a track under the captions; sfx, music: sound rows on tracks of their own."""
    rows = "\n".join('  <video id="scene_%02d" title="%s" src="clips/scene_%02d.mp4#t=0,%.3f" at="%.3f"></video>'
                     % (k, place, k, ln, at) for k, place, at, ln in clips)
    extra = "".join('<section id="%s">\n%s\n</section>\n' % (k, "\n".join(v))
                    for k, v in (("bruitages", sfx), ("musique", music), ("references", refs)) if v)
    html = FILM % dict(name=name, clips=rows, dur=dur, extra=extra)
    if hud:
        html = html.replace('<section id="scenes">', '<section id="interface">\n%s\n</section>\n<section id="scenes">'
                            % "\n".join(hud), 1)
    return html


def series_dir(slug):
    return os.path.join(PROJECTS, "series", slug)


def root_of(name):
    """The folder holding project <name>: a series' folder if it is an episode, else None (STUDIO_PROJECTS)."""
    for d in glob.glob(os.path.join(PROJECTS, "series", "*", name)):
        return os.path.dirname(d)
    return None


def add_episode(slug, name):
    """Append the new episode to the series' contexte.md (its first two sentences as the summary)."""
    import re
    script = open(os.path.join(CLIPS, name, "script.txt"), encoding="utf-8").read()
    summary = " ".join(s.strip() for s in re.findall(r"[^.!?]+[.!?]+", script)[:2])
    p = os.path.join(series_dir(slug), "contexte.md")
    text = open(p, encoding="utf-8").read()
    n = len(re.findall(r"^\d+\. ", text, re.M)) + 1
    line = "%d. %s : %s\n" % (n, name, summary)
    if "## Épisodes\n" not in text:
        text = text.rstrip() + "\n\n## Épisodes\n"
    head, tail = text.split("## Épisodes\n", 1)
    nxt = tail.find("\n## ")  # end of the episodes section: the new line goes last in it
    body, rest = (tail, "") if nxt < 0 else (tail[:nxt + 1], tail[nxt + 1:])
    open(p, "w", encoding="utf-8").write(head + "## Épisodes\n" + body.rstrip("\n") + ("\n" if body.strip() else "")
                                         + line + ("\n" + rest if rest else ""))


def captions_vtt(d, plan, tm):
    """captions.vtt of clip d: a phrase at a time with who speaks (ref2 or a dialogue), else a word at a time."""
    cp = os.path.join(d, "captions.json")
    cap = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else tm
    lines = D.load(d)
    who = D.word_speakers(lines, len(cap["words"])) if lines else R.speakers_of(plan)
    st = R.load(plan.get("style"))  # ref2 or a copied style: phrases in the style's caption preset
    if (st is not None or lines) and len(who) == len(cap["words"]):
        return R.vtt_phrases(cap["words"], cap["times"], tm["duration"], who, st or R.REF2)
    return vtt(cap["words"], cap["times"], tm["duration"])


def assemble(name, only=None, root=None, sons_ref=None, musique=None, loop=None):
    """Project folder from the rendered clip. only: scene numbers to re-encode (others kept if already there).
    root: where the project goes (a series' folder), else STUDIO_PROJECTS. sons_ref: a local video whose salient
    sounds become free sounds of the same type; musique: a free music file (ducked, sounds on its beats).
    The voice goes through the voice chain, the export is mastered (-14 LUFS, -1 dBTP) and checked (qc.py); loop: the
    end flows into the start, picture and sound (boucle.py); None: what this project was last assembled with, else
    yes."""
    d = os.path.join(CLIPS, name)
    out = os.path.join(root or PROJECTS, name)
    os.makedirs(os.path.join(out, "clips"), exist_ok=True)
    os.makedirs(os.path.join(out, "audio"), exist_ok=True)
    if loop is None:
        loop = SC.load(os.path.join(out, "scenes.json"), {}).get("boucle", True)
    story = load_story(d)
    plan = json.load(open(os.path.join(d, "plan.json"), encoding="utf-8"))
    st = R.load(plan.get("style"))  # ref2 or a copied style: the same code with the style's numbers
    ref2 = st is not None
    tm = json.load(open(os.path.join(d, "timings.json"), encoding="utf-8"))
    clips = []
    for k, (place, idx) in enumerate(scenes_of(story.SEGMENTS), 1):
        f0 = story.frames_of(*story.SEGMENTS[idx[0]][1:3])[0]
        f1 = story.frames_of(*story.SEGMENTS[idx[-1]][1:3])[1]
        mp4 = os.path.join(out, "clips", "scene_%02d.mp4" % k)
        if only is None or k in only or not os.path.exists(mp4):
            print("scène %d (%s) : %d plans" % (k, place, len(idx)), flush=True)
            scene_clip(d, story, idx, mp4, st, plan.get("style") == "cartoon")
        clips.append((k, place, f0 / story.FPS, (f1 - f0) / story.FPS))
    stems(d, out)
    A.voice_chain(os.path.join(out, "audio", "voix.wav"))
    if loop:  # the background's last sample meets its first
        fond = os.path.join(out, "audio", "fond.wav")
        x, sr = read_wav(fond)
        write_wav(fond, boucle.seam(x, sr), sr)
    open(os.path.join(out, "captions.vtt"), "w", encoding="utf-8").write(captions_vtt(d, plan, tm))
    shutil.copyfile(os.path.join(d, "out.mp4"), os.path.join(out, "export.mp4"))
    fp = os.path.join(out, "film.html")
    open(fp, "w", encoding="utf-8").write(film_html(name, clips, tm["duration"]))
    marks = RF.refresh(d)  # matched again: a file may have been added to the library since the script
    cp = os.path.join(d, "captions.json")
    cap = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else tm
    rsounds, rpics = RF.tracks(d, out, cap["times"], tm["duration"])  # the person's references: extracts, pictures
    spans = R.beat_spans(plan, tm["times"], tm["duration"]) if ref2 else None
    audio = ref2 or sons_ref or musique or os.path.exists(os.path.join(out, "sons.json"))
    sfx, mus, hud = (), (), []
    if audio:
        # sons.json: typed free sounds on the music's beats, the music ducked under the voice (audio.py)
        events = R.sound_events(plan, spans, tm["times"], tm["duration"], out, st) if ref2 else []
        mu = (st or R.REF2)["musique"]
        placed, music, used, grid = A.soundtrack(out, events, tm["duration"], sons_ref, musique,
                                                 R.MUSIC if ref2 and mu["presente"] else None, mu["sous_voix_db"], loop=loop)
        sfx, mus = A.film_rows(placed, music, tm["duration"])
        hud = list(R.hud_clips(plan, spans, out, grid)) if ref2 else []
        open(os.path.join(out, "CREDITS.md"), "w", encoding="utf-8").write(R.credits(used, None if ref2 else []))
        print("%d sons (sons.json), %s" % (len(placed), "musique : %d temps" % len(grid) if music else "sans musique"),
              flush=True)
    if audio or rsounds or rpics:
        open(fp, "w", encoding="utf-8").write(film_html(name, clips, tm["duration"], hud + list(rpics), sfx, mus, rsounds))
        if ref2 or rsounds or rpics:
            print("export.mp4 par OpenFilm (interface, sous-titres, sons, références)", flush=True)
            R.render_export(out, story.FPS)
            before, after = A.master(os.path.join(out, "export.mp4"))
        else:
            before, after = A.export(out, os.path.join(d, "out.mp4"), tm["duration"], placed, music)
        print("export.mp4, mixage pro : %.1f LUFS (crête %.1f dBTP) avant, %.1f LUFS (crête %.1f dBTP) après" % (
            *before, *after), flush=True)
    else:  # the engine's own sound, mastered too
        A.master(os.path.join(out, "export.mp4"))
    if loop:
        boucle.video(os.path.join(out, "export.mp4"))
        boucle.sound(os.path.join(out, "export.mp4"))
        sim, jump = boucle.measure(os.path.join(out, "export.mp4"))
        print("boucle : dernière image semblable à la première à %d %%, saut de volume %.1f dB" % (round(100 * sim), jump),
              flush=True)
    json.dump(dict(name=name, boucle=loop, duration=round(tm["duration"], 3), refs=marks, notes=RF.publish_notes(marks), script=open(os.path.join(d, "script.txt"),
                   encoding="utf-8").read(), scenes=[dict(n=k, place=p, at=round(a, 3), length=round(l, 3))
                                                    for k, p, a, l in clips]),
              open(os.path.join(out, "scenes.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    try:
        QC.run(out, d)
    except Exception as e:  # a failed check never loses the project
        print("contrôle qualité impossible : %s" % e, flush=True)
    print("projet ->", out)
    return out


# the perfect loop asked of the writing and the staging (boucle.py then dissolves the end into the start)
LOOP_SCRIPT = ("La dernière phrase ramène à l'accroche : dite juste avant la toute première phrase, elle doit s'enchaîner "
               "avec elle, pour qu'on revoie la vidéo sans sentir la coupure.\n")
LOOP_STAGING = ("\nDernier plan : même lieu, même cadrage et mêmes personnages, aux mêmes places, que le tout premier plan "
                "(la fin se fond dans le début).")


def cmd_make(a):
    t = time.time()
    st = R.load(a.style)  # ref2 or a copied style (perso:<id>): its rhythm, hook pattern, then its look and sound
    mn, mx, first, hook = style_notes(st)
    lo, hi, target = MODES[a.mode]
    cast = ("Personnages imposés : %s." % a.cast) if a.cast else "Choisis les personnages dans le casting existant."
    series = ""
    if a.series:
        ctx = os.path.join(series_dir(a.series), "contexte.md")
        if not os.path.exists(ctx):
            sys.exit("série inconnue : " + a.series)
        series = skill("series-context") + "\n\nContexte de la série (contexte.md) :\n" + \
            open(ctx, encoding="utf-8").read() + "\n\nCette vidéo est l'épisode suivant de cette série.\n\n"
    print("1/4 script", flush=True)
    insp = INS.prompt(a.inspiration)
    claude(series + skill("retention") + "\n\n" + RF.PROMPT + "\n" + insp + ("" if a.hook else hook) + """

Durée demandée : mode %s, %d à %d s ; vise %d s, soit AU MOINS %d mots (la voix ne ralentit jamais).
Histoire demandée : %s
%s
%sÉcris le script en français, en dialogue : chaque réplique d'un personnage commence par son nom en majuscules suivi
de " : " (par exemple « LÉO : Je n'ai rien fait ! »), avec les noms du casting ; le narrateur parle sans nom, ou avec
« NARRATEUR : » quand il reprend après une réplique. Garde surtout de la narration et quelques répliques fortes.
%s(Si l'histoire ci-dessus est déjà un script complet, garde-le mot pour mot.) Puis lance
exactement : python make_video.py new %s --text "<le script>"
Ne fais rien d'autre : pas de voix, pas de mise en scène, pas de rendu. Ne pose aucune question.""" % (
        a.mode, lo, hi, target, round(target * WORDS_PER_S), a.story, cast,
        ("Le script commence exactement par cette accroche, mot pour mot : « %s »\n" % a.hook.strip()) if a.hook else "",
        LOOP_SCRIPT if a.boucle is not False else "", a.name))
    found = RF.apply_to_clip(os.path.join(CLIPS, a.name))
    if found and not a.no_search:
        found = RF.auto_search(os.path.join(CLIPS, a.name), freesound_key())
    if found:
        print("références : " + ", ".join("%s %s (%s)" % (m["kind"], m["what"], m["status"]) for m in found), flush=True)
    if D.apply_to_clip(os.path.join(CLIPS, a.name)):
        print("dialogue : une voix par personnage", flush=True)
    print("2/4 voix", flush=True)
    voice(a.name, target)
    print("3/4 mise en scène", flush=True)
    claude(skill("style-roblox") + """

Mise en scène automatique, sans poser de question, de bounce/clips/%s (script et voix déjà faits, en français).
Suis le skill make-town-video, étapes 2, 3 et 5 seulement : lis bounce/STORY_PIPELINE.md, la docstring de
bounce/tools/plan_story.py et examples/demo/plan.json, puis remplis plan.json (cast, set, place, do de chaque beat ;
le texte des beats reste celui du script, et le "speaker" de chaque beat reste tel quel). %s
Beat 1 = l'accroche : grosse action dès la première image. Un plan toutes les %s à %s s.%s
%s%s%s
Puis lance python make_video.py check %s et corrige plan.json jusqu'à 0 problème. Pas de preview, pas de rendu.""" % (
        a.name, cast, ("%.1f" % mn).replace(".", ","), ("%.1f" % (mx - 0.1)).replace(".", ","),
        ("\n\n" + skill("style-ref2")) if st else "",
        RF.staging_note(os.path.join(CLIPS, a.name)), ("\n" + insp) if insp else "",
        LOOP_STAGING if a.boucle is not False else "", a.name))
    for _ in range(2):  # rhythm gate: re-stage until every shot <= 2.5 s and the first cut < 2 s
        bad = rhythm_problems(shot_lengths(os.path.join(CLIPS, a.name)), mx, first)
        if not bad:
            break
        print("rythme :", "; ".join(bad), flush=True)
        claude("Dans bounce/clips/%s/plan.json, ces plans sont trop longs : %s. Ajoute des \"shots\" (coupes) dans les "
               "beats concernés pour qu'aucun plan ne dépasse %.1f s et que la première coupe arrive avant %.1f s, puis "
               "relance python make_video.py check %s jusqu'à 0 problème. Ne pose aucune question." % (
                   a.name, "; ".join(bad), mx, first, a.name))
    else:
        bad = rhythm_problems(shot_lengths(os.path.join(CLIPS, a.name)), mx, first)
        if bad:
            sys.exit("rythme toujours trop lent : " + "; ".join(bad))
    if a.style:
        pj = os.path.join(CLIPS, a.name, "plan.json")
        json.dump(dict(json.load(open(pj, encoding="utf-8")), style=a.style), open(pj, "w", encoding="utf-8"),
                  indent=1, ensure_ascii=False)
    print("score et auto-correction", flush=True)
    d = os.path.join(CLIPS, a.name)
    SC.autocorrect(d, revoice=lambda: voice(a.name, target), check=lambda: plan_problems(a.name))
    prepare_plan(d)
    print("4/4 rendu Blender 1080x1920 (long)", flush=True)
    r0 = time.time()
    run([PY, os.path.join("bounce", "tools", "story_render.py"), os.path.join(CLIPS, a.name)] + final(a))
    render = time.time() - r0
    out = assemble(a.name, root=series_dir(a.series) if a.series else None, loop=a.boucle)
    SC.rescore(d, out)
    if a.series:
        add_episode(a.series, a.name)
    a.prompt = "Choisis le personnage principal, l'expression la plus forte de l'histoire et un titre accrocheur."
    a.titre = a.perso = a.visage = a.pose = None
    cmd_miniature(a)
    json.dump(dict(mode=a.mode, render_s=round(render), total_s=round(time.time() - t)),
              open(os.path.join(out, "stats.json"), "w"))
    print("rendu %.0f s, total %.0f s" % (render, time.time() - t))


def prepare_plan(d):
    """plan.json as the engine reads it (presets expanded, the ref2 look), just before a render; a cartoon plan
    also has the renderer run the cartoon look (STUDIO_LOOK_SCRIPT, engine patch 03)."""
    pj = os.path.join(d, "plan.json")
    plan = R.prepare(json.load(open(pj, encoding="utf-8")))
    json.dump(plan, open(pj, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.environ.pop("STUDIO_LOOK_SCRIPT", None)
    if plan.get("style") == "cartoon":
        os.environ["STUDIO_LOOK_SCRIPT"] = CARTOON
    lipsync.apply(d)  # faces per frame of the characters who speak (STUDIO_LIPSYNC=0: off)


def freesound_key():
    sys.path.insert(0, TS)
    import settings
    return settings.key("FREESOUND_API_KEY")


def cmd_refs(a):
    """References again on a made video: free files searched for what is missing, then the project rebuilt
    (scenes kept, nothing re-rendered)."""
    d = os.path.join(CLIPS, a.name)
    print("1/2 références", flush=True)
    marks = RF.refresh(d) if a.no_search else RF.auto_search(d, freesound_key())
    print("références : " + (", ".join("%s %s (%s)" % (m["kind"], m["what"], m["status"]) for m in marks) or "aucune"),
          flush=True)
    print("2/2 montage", flush=True)
    assemble(a.name, only=set(), root=root_of(a.name))


def cmd_scene(a):
    d = os.path.join(CLIPS, a.name)
    sc = scenes_of(load_story(d).SEGMENTS)
    if not a.k or not 1 <= a.k <= len(sc):
        sys.exit("donne un numéro de scène de 1 à %d" % len(sc))
    segs = ",".join(map(str, sc[a.k - 1][1]))
    prepare_plan(d)
    run([PY, os.path.join("bounce", "tools", "story_render.py"), d] + final(a) + ["--segs", segs])
    assemble(a.name, only={a.k}, root=root_of(a.name))


def plan_problems(name):
    """The problems `make_video.py check` finds in a clip's plan.json (its "    - ..." lines)."""
    r = subprocess.run([PY, "make_video.py", "check", name], cwd=TS, env=env(), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return [l.strip("- ") for l in r.stdout.splitlines() if l.startswith("    - ")] or \
        ([] if r.returncode == 0 else ["check a échoué : " + r.stderr[-300:]])


def cmd_score(a):
    """Viral score and auto-correction of a video (score.py); --rendu re-renders it when the best version changed."""
    d = os.path.join(CLIPS, a.name)
    if not os.path.exists(os.path.join(d, "plan.json")):
        sys.exit("vidéo inconnue : " + a.name)
    root = root_of(a.name)
    project = os.path.join(root or PROJECTS, a.name)
    target = round(json.load(open(os.path.join(d, "timings.json"), encoding="utf-8"))["duration"])
    lock = [PY, os.environ["STUDIO_GPU_LOCK"]] if os.environ.get("STUDIO_GPU_LOCK") else []  # a script that holds
    # the machine's GPU lock while it runs the command after it: one Blender render at a time

    def preview():
        prepare_plan(d)
        run(lock + [PY, os.path.join("bounce", "tools", "story_render.py"), d, "--res", "540x960", "--samples", "8",
                    "--jobs", a.jobs])
    print("1/3 score et auto-correction", flush=True)
    r = SC.autocorrect(d, project, revoice=lambda: voice(a.name, target), check=lambda: plan_problems(a.name),
                       preview=preview if a.apercu else None)
    if (a.rendu or a.apercu) and (r["modifie"] or a.apercu):
        print("2/3 rendu Blender 1080x1920 de la meilleure version", flush=True)
        prepare_plan(d)
        run(lock + [PY, os.path.join("bounce", "tools", "story_render.py"), d] + FINAL + ["--jobs", a.jobs])
        print("3/3 montage", flush=True)
        assemble(a.name, root=root)
    SC.rescore(d, project)


def keep_other_beats(before, after, beats):
    """plan.json after a retouch, with every beat outside `beats` put back as it was. Returns (plan, beats restored)."""
    restored = [i for i in range(len(before["beats"])) if i not in beats and after["beats"][i] != before["beats"][i]]
    for i in restored:
        after["beats"][i] = before["beats"][i]
    return after, restored


def cmd_retouche(a):
    """Change one scene from a prompt: Claude edits only that scene's beats, then only its clip is re-rendered."""
    d = os.path.join(CLIPS, a.name)
    sc = scenes_of(load_story(d).SEGMENTS)
    if not a.k or not 1 <= a.k <= len(sc):
        sys.exit("donne un numéro de scène de 1 à %d" % len(sc))
    if not a.prompt:
        sys.exit("--prompt est obligatoire : dis ce qu'il faut changer")
    place, beats = sc[a.k - 1]
    pj = os.path.join(d, "plan.json")
    before = json.load(open(pj, encoding="utf-8"))
    print("1/3 retouche de la scène %d (%s)" % (a.k, place), flush=True)
    claude(skill("style-roblox") + """

Retouche de la scène %d de bounce/clips/%s, sans poser de question. Demande : %s
Dans plan.json, ne modifie QUE les beats d'indice %s (comptés à partir de 0) ; leur "text" ne change pas, les autres
beats ne bougent pas. Puis lance python make_video.py check %s et corrige ces beats jusqu'à 0 problème.
Pas de preview, pas de rendu.""" % (a.k, a.name, a.prompt, ", ".join(map(str, beats)), a.name))
    after, restored = keep_other_beats(before, json.load(open(pj, encoding="utf-8")), set(beats))
    if restored:
        print("beats hors de la scène remis comme avant :", restored, flush=True)
        json.dump(after, open(pj, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    bad = rhythm_problems(shot_lengths(d))
    if bad:
        sys.exit("rythme trop lent après la retouche : " + "; ".join(bad))
    prepare_plan(d)
    print("2/3 rendu de la scène %d seulement" % a.k, flush=True)
    run([PY, os.path.join("bounce", "tools", "story_render.py"), d] + final(a) + ["--segs", ",".join(map(str, beats))])
    print("3/3 montage", flush=True)
    same = [s[0] for s in scenes_of(load_story(d).SEGMENTS)] == [s[0] for s in sc]
    assemble(a.name, only={a.k} if same else None, root=root_of(a.name))  # scenes regrouped: every clip re-cut


# ---------------------------------------------------------------- versions: other languages, other formats
def ff(*args, cwd=None):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, cwd=cwd)


H264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17", "-preset", "medium"]


def rendered(d, out):
    """The engine's bake of every rendered segment, and where each one sits: (scene clip, its first frame there)."""
    bakes = [json.load(open(os.path.join(d, "segs", str(i), "bake.json"), encoding="utf-8"))
             for i in range(len(glob.glob(os.path.join(d, "segs", "*", "bake.json"))))]
    if not bakes:
        sys.exit("pas de rendu pour %s (segs/*/bake.json)" % os.path.basename(d))
    fps = bakes[0]["fps"]
    scenes = json.load(open(os.path.join(out, "scenes.json"), encoding="utf-8"))["scenes"]
    at, where = 0, []
    for b in bakes:
        k = max(s["n"] for s in scenes if round(s["at"] * fps) <= at)
        where.append((os.path.join(out, "clips", "scene_%02d.mp4" % k), at - round(scenes[k - 1]["at"] * fps)))
        at += len(b["frames"])
    return bakes, fps, where


def concat(parts, dst):
    lst = dst + ".txt"
    open(lst, "w", encoding="utf-8").write("".join("file '%s'\n" % p.replace("\\", "/") for p in parts))
    ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", dst)
    os.remove(lst)
    for p in parts:
        os.remove(p)


def version_export(out, vdir, name, fmt, vtt, dst, fps, dur, sound=None, shift=None):
    """export.<version>.mp4 from vdir (video.mp4, audio/voix.wav, audio/fond.wav): captions burned in the format's safe
    zone, sound mastered like the master (-14 LUFS), or taken from `sound` (an mp4 already mastered). A master with a
    HUD (style ref2) also gets an OpenFilm project in vdir (HUD moved and retimed), rendered by OpenFilm when it is here."""
    loop = SC.load(os.path.join(out, "scenes.json"), {}).get("boucle", True)
    open(os.path.join(vdir, "captions.vtt"), "w", encoding="utf-8").write(vtt)
    hud = re.findall(r"  <iframe id=\"hud_.*</iframe>", open(os.path.join(out, "film.html"), encoding="utf-8").read())
    if hud:
        if shift:
            hud = [re.sub(r'at="([\d.]+)"', lambda m: 'at="%.3f"' % shift(float(m.group(1))), r) for r in hud]
        shutil.copytree(os.path.join(out, "hud"), os.path.join(vdir, "hud"), dirs_exist_ok=True)
        os.makedirs(os.path.join(vdir, "clips"), exist_ok=True)
        shutil.copyfile(os.path.join(vdir, "video.mp4"), os.path.join(vdir, "clips", "scene_01.mp4"))
        w, h = V.SIZES[fmt]
        open(os.path.join(vdir, "film.html"), "w", encoding="utf-8").write(
            film_html(name, [(1, "version", 0.0, dur)], dur, V.hud_rows(hud, fmt) if fmt != "9:16" else hud)
            .replace("width=1080, height=1920", "width=%d, height=%d" % (w, h)))
        if os.path.exists(R.OPENFILM):
            R.render_export(vdir, fps)
            shutil.copyfile(os.path.join(vdir, "export.mp4"), dst)
            if loop:
                boucle.sound(dst)
            return
        print("interface (HUD) : OpenFilm absent, ouvre %s/film.html dans OpenFilm pour la voir" % vdir, flush=True)
    open(os.path.join(vdir, "captions.ass"), "w", encoding="utf-8").write(V.ass(vtt, fmt))
    ff("-i", "video.mp4", "-vf", "ass=captions.ass", "-an", *H264, "-t", "%.3f" % dur, "captioned.mp4", cwd=vdir)
    if sound:
        ff("-i", os.path.join(vdir, "captioned.mp4"), "-i", sound, "-map", "0:v", "-map", "1:a", "-c", "copy", dst)
    else:
        A.export(vdir, os.path.join(vdir, "captioned.mp4"), dur, [], None)
        os.replace(os.path.join(vdir, "export.mp4"), dst)
    os.remove(os.path.join(vdir, "captioned.mp4"))
    if loop:
        boucle.sound(dst)


def cmd_traduire(a):
    """Same images, translated script, same voices: each beat's images fit to its new length (no re-render)."""
    lang, d = a.langue, os.path.join(CLIPS, a.name)
    out = os.path.join(root_of(a.name) or PROJECTS, a.name)
    plan = json.load(open(os.path.join(d, "plan.json"), encoding="utf-8"))
    tm = json.load(open(os.path.join(d, "timings.json"), encoding="utf-8"))
    beats = plan["beats"]
    bakes, fps, where = rendered(d, out)
    if len(bakes) != len(beats):
        sys.exit("%d plans rendus pour %d beats : refais le rendu avant de traduire" % (len(bakes), len(beats)))
    print("1/4 traduction (%s)" % V.LANGS[lang], flush=True)
    dst = os.path.join(d, "script.%s.txt" % lang)
    if os.path.exists(dst):
        os.remove(dst)
    claude(V.translate_prompt(lang, beats, dst))
    if not os.path.exists(dst):
        sys.exit("Claude n'a pas écrit " + dst)
    try:
        lines = V.read_translation(open(dst, encoding="utf-8").read(), len(beats))
    except ValueError as e:
        sys.exit(str(e))
    shutil.copyfile(dst, os.path.join(out, "script.%s.txt" % lang))
    print("2/4 voix", flush=True)
    work = os.path.join(d, "langues", lang)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(os.path.join(work, "audio"))
    who = [b.get("speaker") or D.NARRATOR for b in beats]
    sys.path.insert(0, TS)
    import settings
    eleven = bool(settings.key("ELEVENLABS_API_KEY"))
    chosen = json.load(open(VOICES, encoding="utf-8")) if os.path.exists(VOICES) else {}
    if eleven and ELEVEN_VOICE:
        chosen.setdefault(D.NARRATOR, dict(provider="elevenlabs", voice=ELEVEN_VOICE))
    used = os.path.join(d, "audio", "voices.json")  # the voices the master was made with: the same ids again
    chosen.update(json.load(open(used, encoding="utf-8")) if os.path.exists(used) else {})
    voices = D.plan_voices(list(zip(who, lines)), plan.get("cast", {}), chosen, eleven, EDGE_VOICE)
    for w, v in voices.items():
        print("  voix de %s : %s (%s)" % (w, v["voice"], v["provider"]), flush=True)
    D.make_voice(work, [list(x) for x in zip(who, lines)], voices, PY, TS)
    open(os.path.join(work, "script.txt"), "w", encoding="utf-8").write(" ".join(lines))
    run([PY, os.path.join("bounce", "tools", "vo_prep.py"), work, os.path.join(work, "script.txt"), str(tm["duration"]), "0.4"])
    nt = json.load(open(os.path.join(work, "timings.json"), encoding="utf-8"))
    print("3/4 images (mêmes rendus, recalés)", flush=True)
    src, f = [], 0
    for b in bakes:
        src.append((f / fps, (f + len(b["frames"])) / fps))
        f += len(b["frames"])
    new = V.starts(lines, nt["times"], nt["duration"])
    bad = V.misfits(src, new)
    if bad:
        print("plans trop éloignés de leur nouvelle durée (à re-rendre si ça se voit) : %s" % bad, flush=True)
    vdir = os.path.join(out, "versions", lang)
    shutil.rmtree(vdir, ignore_errors=True)
    os.makedirs(vdir)
    parts = []
    for i, (s0, ln, speed, n) in enumerate(V.retime(src, new, fps)):
        clip, first = where[i]
        parts.append(os.path.join(vdir, "b%03d.mp4" % i))
        ff("-ss", "%.4f" % (first / fps), "-t", "%.4f" % ln, "-i", clip, "-vf",
           "setpts=%.5f*(PTS-STARTPTS),fps=%d,tpad=stop_mode=clone:stop_duration=600" % (speed, fps),
           "-frames:v", str(n), "-an", *H264, parts[-1])
    concat(parts, os.path.join(vdir, "video.mp4"))
    print("4/4 export", flush=True)
    words = " ".join(lines).split()
    speakers = D.word_speakers([[w, t] for w, t in zip(who, lines)], len(words))
    vtt_text = R.vtt_phrases(words, nt["times"], nt["duration"], speakers) \
        if plan.get("style") == "ref2" or any(b.get("speaker") for b in beats) else vtt(words, nt["times"], nt["duration"])
    open(os.path.join(out, "captions.%s.vtt" % lang), "w", encoding="utf-8").write(vtt_text)
    import numpy as np
    vo, sr = read_wav(os.path.join(work, "audio", "vo.wav"))
    ref, _ = read_wav(os.path.join(out, "audio", "voix.wav"))
    rms = lambda x: float(np.sqrt(np.mean(x * x))) + 1e-9
    os.makedirs(os.path.join(vdir, "audio"))
    write_wav(os.path.join(vdir, "audio", "voix.wav"), vo * rms(ref) / rms(vo), sr)  # as loud as the master's voice
    # shortcut: the music+effects bed is the master's, untouched (sounds placed on the old beats stay there)
    shutil.copyfile(os.path.join(out, "audio", "fond.wav"), os.path.join(vdir, "audio", "fond.wav"))
    version_export(out, vdir, a.name, "9:16", vtt_text, os.path.join(out, "export.%s.mp4" % lang), fps, nt["duration"],
                   shift=lambda t: V.remap(t, src, new))
    json.dump(dict(langue=lang, duration=nt["duration"], voices=voices, re_rendre=bad),
              open(os.path.join(vdir, "info.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("version ->", os.path.join(out, "export.%s.mp4" % lang), flush=True)


def cmd_format(a):
    """16:9 or 1:1 from the vertical master: each shot cropped around its characters, blurred image where it does
    not fill, captions (and HUD) moved into the format's safe zone, the master's mastered sound."""
    fmt, d = a.format, os.path.join(CLIPS, a.name)
    out = os.path.join(root_of(a.name) or PROJECTS, a.name)
    plan = json.load(open(os.path.join(d, "plan.json"), encoding="utf-8"))
    bakes, fps, where = rendered(d, out)
    print("1/2 cadrage %s (suit les personnages)" % fmt, flush=True)
    vdir = os.path.join(out, "versions", V.TAG[fmt])
    shutil.rmtree(vdir, ignore_errors=True)
    os.makedirs(vdir)
    per_clip = {}
    for b, (clip, first) in zip(bakes, where):
        per_clip.setdefault(clip, []).extend(
            (first + f0, V.crop_at(fmt, c)) for f0, _, c in V.shots(b, set(plan.get("cast", {}))))
    parts = []
    for clip, windows in per_clip.items():
        parts.append(os.path.join(vdir, "s%02d.mp4" % len(parts)))
        ff("-i", clip, "-filter_complex", "[0:v]" + V.crop_filter(fmt, windows), "-an", *H264, parts[-1])
    concat(parts, os.path.join(vdir, "video.mp4"))
    print("2/2 export", flush=True)
    vtt_text = V.vtt_for(open(os.path.join(out, "captions.vtt"), encoding="utf-8").read(), fmt)
    open(os.path.join(out, "captions.%s.vtt" % V.TAG[fmt]), "w", encoding="utf-8").write(vtt_text)
    dur = json.load(open(os.path.join(out, "scenes.json"), encoding="utf-8"))["duration"]
    shutil.copytree(os.path.join(out, "audio"), os.path.join(vdir, "audio"))
    version_export(out, vdir, a.name, fmt, vtt_text, os.path.join(out, "export.%s.mp4" % V.TAG[fmt]), fps, dur,
                   sound=os.path.join(out, "export.mp4"))
    print("version ->", os.path.join(out, "export.%s.mp4" % V.TAG[fmt]), flush=True)


# ---------------------------------------------------------------- thumbnail
THUMB_W, THUMB_H = 1080, 1920


def thumb_spec(name, out):
    """miniature.json of a project, made with defaults the first time: the narrator, shocked, the hook as title."""
    p = os.path.join(out, "miniature.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    plan = json.load(open(os.path.join(CLIPS, name, "plan.json"), encoding="utf-8"))
    hook = open(os.path.join(CLIPS, name, "script.txt"), encoding="utf-8").read().split(".")[0]
    hook = hook.split(",", 1)[-1].strip() if hook.lower().startswith("dans cette ville") else hook
    spec = dict(perso=next(iter(plan.get("cast", {}).values()), "red"), visage="shock", pose="hands_on_head", yaw=10,
                titre=" ".join(hook.split()[:6]).upper(), fond_s=1.0)
    json.dump(spec, open(p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return spec


def wrap(draw, text, font, width):
    lines, line = [], ""
    for w in text.split():
        t = (line + " " + w).strip()
        if line and draw.textlength(t, font=font) > width:
            lines.append(line)
            line = w
        else:
            line = t
    return lines + [line] if line else lines


def compose_thumb(bg, hero, title, dst):
    """1080x1920 thumbnail: the video's frame softened behind, the posed character big at the bottom, the title on top."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
    im = Image.open(bg).convert("RGB")
    s = max(THUMB_W / im.width, THUMB_H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)))
    im = im.crop(((im.width - THUMB_W) // 2, (im.height - THUMB_H) // 2,
                  (im.width - THUMB_W) // 2 + THUMB_W, (im.height - THUMB_H) // 2 + THUMB_H))
    im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(10))).enhance(0.8)
    h = Image.open(hero).convert("RGBA")
    h = h.crop(h.getbbox())
    k = THUMB_W * 1.05 / h.width
    h = h.resize((round(h.width * k), round(h.height * k)))
    im.paste(h, ((THUMB_W - h.width) // 2, THUMB_H - h.height + round(h.height * 0.08)), h)
    d = ImageDraw.Draw(im)
    font_path = next((f for f in [r"C:\Windows\Fonts\ariblk.ttf", "/System/Library/Fonts/Supplemental/Arial Black.ttf",
                                  "/usr/share/fonts/truetype/msttcorefonts/Arial_Black.ttf"] if os.path.exists(f)), None)
    size = 150
    while True:  # biggest size that fits in 3 lines
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size)
        lines = wrap(d, title, font, THUMB_W - 120)
        if len(lines) <= 3 or size <= 70:
            break
        size -= 10
    y = 150
    for i, line in enumerate(lines):
        x = (THUMB_W - d.textlength(line, font=font)) / 2
        d.text((x, y), line, font=font, fill="#FFE11A" if i == len(lines) - 1 else "white",
               stroke_width=max(6, size // 12), stroke_fill="black")
        y += round(size * 1.12)
    im.save(dst, quality=92)


def cmd_miniature(a):
    root = root_of(a.name)
    out = os.path.join(root or PROJECTS, a.name)
    if not os.path.exists(os.path.join(out, "export.mp4")):
        sys.exit("pas encore de vidéo pour " + a.name)
    spec = thumb_spec(a.name, out)
    p = os.path.join(out, "miniature.json")
    if a.prompt:
        claude("""Miniature TikTok de la vidéo %s. Script : %s
Modifie seulement le fichier %s selon cette demande, sans poser de question : %s
Champs : perso (un dossier de assets/avatars_classic), visage (un de assets/generated/faces), pose (une pose valide
du skill style-roblox), yaw (-30 à 30), titre (2 à 6 mots, MAJUSCULES, qui donne envie de regarder), fond_s
(seconde de la vidéo prise comme fond).""" % (a.name, open(os.path.join(CLIPS, a.name, "script.txt"), encoding="utf-8").read(),
                                               p, a.prompt))
        spec = json.load(open(p, encoding="utf-8"))
    for k in ("perso", "visage", "pose", "titre"):
        if getattr(a, k, None):
            spec[k] = getattr(a, k)
    json.dump(spec, open(p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("1/2 personnage posé (Blender)", flush=True)
    run([PY, "-c", "import sys, json; sys.path.insert(0, 'bounce/tools'); import thumb; s = json.loads(sys.argv[1]); "
         "thumb.CHARS = {'miniature': dict(avatar=s['perso'], face=s['visage'], pose=s['pose'], yaw=s.get('yaw', 10))}; "
         "sys.argv = ['thumb', 'render', '--only', 'miniature', '--res', '2000', '--samples', '64', '--engine', 'eevee']; "
         "thumb.main()", json.dumps(spec)])
    print("2/2 composition", flush=True)
    bg = os.path.join(out, "_fond.jpg")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(spec.get("fond_s", 1.0)), "-i", os.path.join(out, "export.mp4"),
                    "-frames:v", "1", bg], check=True)
    dst = os.path.join(out, "miniature.jpg")
    compose_thumb(bg, os.path.join(TS, "bounce", "out", "thumbs", "miniature_close.png"), spec["titre"], dst)
    os.remove(bg)
    print("miniature ->", dst)


def style_arg(v):
    try:
        if v in ("ref2", "cartoon") or R.load(v):
            return v
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("style inconnu : %s (ref2, cartoon ou perso:<id>)" % v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["make", "scene", "retouche", "miniature", "assemble", "qc", "refs", "rythme",
                                        "score", "traduire", "format"])
    ap.add_argument("name")
    ap.add_argument("k", nargs="?", type=int)
    ap.add_argument("--story")
    ap.add_argument("--mode", choices=list(MODES), default="court")
    ap.add_argument("--cast")
    ap.add_argument("--series", help="dossier de série (projets/series/<series>/contexte.md)")
    ap.add_argument("--jobs", default="auto", help="segments rendus en même temps (auto : selon la mémoire vidéo)")
    ap.add_argument("--qualite", choices=list(PROFILS), default="normal",
                    help="make / scene / retouche : brouillon (rapide), normal, haute (lent, le plus beau)")
    ap.add_argument("--style", type=style_arg,
                    help="make : ref2 = style de la référence 2 (docs/analyse-reference-2.md), cartoon = Cartoon 3D, "
                    "perso:<id> = un style copié (STUDIO_PROJECTS/styles/<id>, copier_style.py)")
    ap.add_argument("--hook", help="make : l'accroche choisie (hooks.py), première phrase mot pour mot")
    ap.add_argument("--inspiration", help="make : dossier STUDIO_PROJECTS/inspiration/<id> (fiche.txt mesurée)")
    ap.add_argument("--no-search", action="store_true", help="make / refs : pas de recherche d'images et de sons libres")
    ap.add_argument("--sons-ref", help="assemble : vidéo locale dont les sons marquants deviennent des sons libres "
                    "du même type (rien n'est extrait de la vidéo)")
    ap.add_argument("--boucle", action=argparse.BooleanOptionalAction,
                    help="make / assemble : la fin se raccorde au début (oui par défaut, gardé par projet)")
    ap.add_argument("--musique", help="assemble : fichier de musique libre (baissée sous la voix, sons calés sur ses temps)")
    ap.add_argument("--prompt", help="retouche / miniature : ce qu'il faut changer, en clair")
    ap.add_argument("--langue", choices=list(V.LANGS), help="traduire : en (anglais) ou es (espagnol)")
    ap.add_argument("--format", choices=list(V.TAG), help="format : 16:9 (YouTube) ou 1:1 (carré)")
    for k in ("titre", "perso", "visage", "pose"):
        ap.add_argument("--" + k, help="miniature : %s imposé" % k)
    ap.add_argument("--apercu", action="store_true", help="score : aperçu 540x960 après chaque correction (GPU)")
    ap.add_argument("--rendu", action="store_true", help="score : refait le rendu final si la vidéo a changé")
    a = ap.parse_args()
    if a.cmd not in ("make", "qc") and not os.path.isfile(os.path.join(CLIPS, a.name, "story.py")):
        sys.exit("Le dossier moteur du projet « %s » est introuvable (%s) : impossible de le modifier. Restaure-le depuis "
                 "une sauvegarde, ou relance une génération." % (a.name, os.path.join(CLIPS, a.name)))
    if a.cmd == "make":
        if not a.story:
            ap.error("--story est obligatoire")
        cmd_make(a)
    elif a.cmd == "scene":
        cmd_scene(a)
    elif a.cmd == "retouche":
        cmd_retouche(a)
    elif a.cmd == "miniature":
        cmd_miniature(a)
    elif a.cmd == "refs":
        cmd_refs(a)
    elif a.cmd == "score":
        cmd_score(a)
    elif a.cmd in ("traduire", "format"):
        if not (a.langue if a.cmd == "traduire" else a.format):
            ap.error("--langue est obligatoire" if a.cmd == "traduire" else "--format est obligatoire")
        (cmd_traduire if a.cmd == "traduire" else cmd_format)(a)
    elif a.cmd == "rythme":
        L = shot_lengths(os.path.join(CLIPS, a.name))
        print("%d plans, max %.2f s, médiane %.2f s, première coupe %.2f s" % (
            len(L), max(L), sorted(L)[len(L) // 2], L[0]))
        bad = rhythm_problems(L)
        print("\n".join(bad) or "rythme ok")
        sys.exit(1 if bad else 0)
    elif a.cmd == "qc":
        QC.run(os.path.join(root_of(a.name) or PROJECTS, a.name), os.path.join(CLIPS, a.name))
    else:
        assemble(a.name, root=root_of(a.name), sons_ref=a.sons_ref, musique=a.musique, loop=a.boucle)


if __name__ == "__main__":
    main()
