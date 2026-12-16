"""Self-check of copier_style.py on synthetic videos made here with ffmpeg (known cuts, zooms, colours, captions,
sounds), the whole flow with a fake `claude` that answers for the captions, and the style read back by style_ref2:
    python studio/pipeline/test_copier_style.py"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import TS  # noqa: E402

try:
    import cv2
except ImportError:  # the studio runs copier_style.py with the engine's python (server.mjs PY): so does this test
    py = os.path.join(TS, ".venv", *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
    if not os.path.isfile(py) or os.path.samefile(py, sys.executable):
        raise
    sys.exit(subprocess.run([py, os.path.abspath(__file__)]).returncode)

import numpy as np

import copier_style as C  # noqa: E402

FPS, W, H = 25, 360, 640
# (start s, kind): a new texture at a cut, the same one zoomed 1.25x about 42 % height at a punch-in
SHOTS = [(0.0, "cut"), (1.0, "zoom"), (2.0, "cut"), (3.2, "cut"), (4.0, "zoom"), (5.0, "cut"), (6.5, "cut")]
DUR = 8.0


def texture(seed, tint):
    r = np.random.default_rng(seed)
    im = np.full((H, W, 3), 110, np.uint8)
    for _ in range(60):
        c = tuple(int(v) for v in r.integers(0, 255, 3))
        cv2.circle(im, (int(r.integers(0, W)), int(r.integers(0, H))), int(r.integers(10, 60)), c, -1)
    return np.clip(im.astype(int) + tint, 0, 255).astype(np.uint8)


def zoom(im, z):
    cw, ch = round(W / z), round(H / z)
    y0 = min(H - ch, max(0, round(H * 0.42 - ch / 2)))
    x0 = (W - cw) // 2
    return cv2.resize(im[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)


def video(path, tint, grey=False, captions=True, whoosh=True):
    """8 s, 5 real cuts (2.0, 3.2, 5.0, 6.5) and 2 punch-ins (1.0, 4.0); white outlined captions at 70 % height;
    a quiet music bed and a noise burst at every real cut."""
    frames, base = [], None
    for k in range(int(DUR * FPS)):
        t = k / FPS
        start, kind = [s for s in SHOTS if s[0] <= t][-1]
        i = SHOTS.index((start, kind))
        if kind == "cut":
            base = texture(i, tint)
            im = base
        else:
            base = texture(i - 1, tint)
            im = zoom(base, 1.25)
        if grey:
            im = cv2.cvtColor(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
        im = im.copy()
        if captions:
            word = ["UN", "DEUX", "TROIS", "QUATRE"][int(t * 2) % 4]
            org = (60, int(H * 0.7) + 14)
            txt = np.zeros((H, W), np.uint8)
            cv2.putText(txt, word, org, cv2.FONT_HERSHEY_DUPLEX, 1.6, 255, 3)
            im[cv2.dilate(txt, np.ones((7, 7), np.uint8)) > 0] = 0  # black outline
            im[txt > 0] = 255
        frames.append(im)
    sr = 16000
    n = np.arange(int(DUR * sr))
    a = 0.03 * np.sin(2 * np.pi * 220 * n / sr) + 0.02 * np.sin(2 * np.pi * 330 * n / sr)  # music bed
    if whoosh:
        r = np.random.default_rng(0)
        for t, kind in SHOTS[1:]:
            if kind == "cut":
                s = int(t * sr)
                a[s:s + int(0.5 * sr)] += 0.5 * r.standard_normal(int(0.5 * sr)) * np.hanning(int(0.5 * sr))
    wav = path + ".wav"
    import audio as A
    A.write(wav, a.astype(np.float32), sr)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
                          "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p",
                          "-c:a", "aac", "-shortest", path], stdin=subprocess.PIPE)
    p.communicate(b"".join(f.tobytes() for f in frames))
    os.remove(wav)
    assert p.returncode == 0


with tempfile.TemporaryDirectory() as tmp:
    warm, cold = os.path.join(tmp, "warm.mp4"), os.path.join(tmp, "grey.mp4")
    video(warm, np.array([40, 10, -40]))
    video(cold, np.array([0, 0, 0]), grey=True, captions=False, whoosh=False)

    # cuts and punch-ins, at the frame
    m, imgs = C.measure(warm, tmp)
    assert [round(s, 1) for s in m["plans"]] == [1.0, 1.0, 1.2, 0.8, 1.0, 1.5, 1.5], m["plans"]
    assert m["coupes"] == 4 and m["premiere_coupe"] == 1.0, m
    assert len(m["zooms"]) == 2 and all(1.2 <= z <= 1.3 for z in m["zooms"]), m["zooms"]
    assert [round(s, 1) for s in m["plans_coupes"]] == [2.0, 1.2, 1.8, 1.5, 1.5], m["plans_coupes"]
    # grade: warm and coloured vs grey
    g = C.grade(cold)
    assert m["chaleur"] > 10 and abs(g["chaleur"]) < 3 and g["saturation"] < 2 < m["saturation"], (m, g)
    # sound: a bed under everything, a whoosh-like sound at the cuts
    assert m["son"]["musique"] and m["son"]["coupe"], m["son"]
    assert sum(m["son"]["coupe"].values()) >= 0.75, m["son"]
    mute = os.path.join(tmp, "mute.mp4")  # a downloaded video can come without sound
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", cold, "-an", "-c", "copy", mute], check=True)
    mm, _ = C.measure(mute, tmp)
    assert mm["son"]["lufs"] is None and mm["mots_par_s"] is None and len(mm["plans"]) == 7, mm
    # captions found by colour: white, outlined, around 70 % height
    cap = C.captions_guess(imgs)
    assert cap and 0.64 <= cap["position"] <= 0.74 and cap["couleur"] > "#e0e0e0" and cap["contour"], cap
    assert C.captions_guess([np.full((H, W, 3), 128, np.uint8)] * 3) is None
    assert C.slug("Cœur Été 2!") == "c_ur_ete_2"  # as server.mjs's slug
    assert C.hook_pattern(["Tu", "savais", "que"])["modele"] == "interpellation"
    assert C.hook_pattern(["Pourquoi", "il", "ment", "?"]) == {"modele": "question", "mots": 4}

    # the whole flow, with a fake claude that answers for the captions and lists what it was shown
    fake = os.path.join(tmp, "bin")
    os.makedirs(fake)
    seen = os.path.join(tmp, "seen.txt")
    if os.name == "nt":
        open(os.path.join(fake, "claude.cmd"), "w").write(
            '@echo off\r\ndir /b image_*.png > "%s"\r\n'
            'echo {"position": 0.8, "taille": 0.05, "mots": 2, "majuscules": true, "couleur": "#ffe11a", '
            '"contour": "#000000", "description": "jaune bordé de noir, deux mots"}\r\n' % seen)
    else:
        sh = os.path.join(fake, "claude")
        open(sh, "w").write('#!/bin/sh\nls image_*.png > "%s"\necho \'{"position": 0.8, "taille": 0.05, "mots": 2, '
                            '"majuscules": true, "couleur": "#ffe11a", "contour": "#000000", "description": "x"}\'\n' % seen)
        os.chmod(sh, 0o755)
    os.environ["PATH"] = fake + os.pathsep + os.environ["PATH"]
    drop = os.path.join(tmp, "styles", "mon_style", "_sources")
    os.makedirs(drop)
    import shutil
    shutil.copy(warm, os.path.join(drop, "a.mp4"))
    st = C.make("Mon style", [os.path.join(drop, "a.mp4"), cold], root=os.path.join(tmp, "styles"))
    out = os.path.join(tmp, "styles", "mon_style")
    assert not os.path.exists(drop), "the dropped files must be deleted"
    assert len(open(seen).read().split()) == 8
    j = json.load(open(os.path.join(out, "style.json"), encoding="utf-8"))
    assert j["id"] == "mon_style" and j["sous_titres"]["mots"] == 2 and j["sous_titres"]["majuscules"] is True
    assert j["sous_titres"]["ligne"] == 80 and j["sous_titres"]["couleur"] == "#ffe11a"
    assert j["punch"]["zoom"] > 1.15 and 0.6 <= j["punch"]["part"] <= 2.0, j["punch"]
    assert 1.5 <= j["rythme"]["plan_max"] <= 4.0 and j["rythme"]["premiere_coupe"] <= 3.0, j["rythme"]
    assert set(j["look"]) == {"sat", "contrast", "warm"} and j["sources"] == 2
    f = open(os.path.join(out, "fiche.md"), encoding="utf-8").read()
    assert f.startswith("# Style « Mon style »") and "perso:mon_style" in f and "deux mots" in f
    try:
        C.make("x", [os.path.join(tmp, "rien.mp4")], root=os.path.join(tmp, "styles"))
        raise AssertionError("a missing file must fail")
    except ValueError as e:
        assert "ni fichier ni lien" in str(e)

    # the style read back like ref2, and used by the ref2 code path
    import style_ref2 as R
    R.PROJECTS = tmp
    s = R.load("perso:mon_style")
    assert s["punch"] == j["punch"] and s["sous_titres"]["mots"] == 2 and R.load("cartoon") is None
    assert R.load("ref2")["punch"]["zoom"] == 1.22
    for bad in ("perso:absent", "perso:../x"):
        try:
            R.load(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    v = R.vtt_phrases(["Il", "ment", "encore", "boum."], [[0, .3], [.3, .6], [.6, 1], [1, 1.4]], 2, ["narrateur"] * 4, s)
    assert "\nIL MENT\n" in v and "line:80%" in v and "color: #ffe11a" in v, v
    flat = dict(s, punch=dict(s["punch"], zoom=1.0))
    assert set(R.punch_zooms([24, 60, 72], 24, flat)) == {1.0}
    assert R.grade_of(s)["sat"] == s["look"]["sat"] and R.grade_of(R.REF2)["sat"] == 0.55

print("ok copier_style")
