"""Quality control of a project's export.mp4 before it is published: a checklist, each point green or red, with the
moment and a thumbnail of what is wrong. Publishing is blocked while a point is red (« Publier quand même » skips it).

    python studio/pipeline/studio.py qc <name>      (assemble runs it at the end)

Writes qc.json and qc/<point>.jpg in the project. The measures the viral score already has (loudness, freezes, safe
zones) are score.py's own functions.
"""
import json
import os
import re
import subprocess
import sys

import numpy as np

import audio as A
import boucle
import score as SC
import style_ref2 as R

W, H = SC.W, SC.H
TIKTOK_MB = 287
MAX_S = {"TikTok": 600, "Reels": 180, "Shorts": 180}  # longest upload of each platform, in s
FPS = (23.9, 60.1)
SIZE = (36, 64)  # frames are compared this small
BLACK, FLASH = 20, 60  # mean luma (0-255, black is 16) under BLACK; a lone frame FLASH brighter or darker than both neighbours
OFFSET = 0.08  # voice against captions: 2 frames at 24 i/s
HOLE = ("-50dB", 0.3)  # a hole: no sound at all (not even the background) for 0.3 s


def probe(mp4):
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", mp4],
                                     capture_output=True, text=True, check=True).stdout)


def lumas(mp4):
    """Mean luma of every frame (the picture shrunk to SIZE)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", mp4, "-vf", "scale=%d:%d,format=gray" % SIZE, "-f", "rawvideo",
                          "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, SIZE[0] * SIZE[1]).mean(axis=1)


def bad_frames(y):
    """Frame numbers that are black, or a lone flash (a frame much brighter or darker than both its neighbours)."""
    black = set(np.flatnonzero(y < BLACK).tolist())
    mid = y[1:-1]
    spike = (np.abs(mid - y[:-2]) > FLASH) & (np.abs(mid - y[2:]) > FLASH) & \
        (np.sign(mid - y[:-2]) == np.sign(mid - y[2:]))
    return sorted(black | set((np.flatnonzero(spike) + 1).tolist()))


def offset(mp4, voice, st):
    """Seconds the export's sound lags the voice track (captions are timed on it): the energy envelopes'
    cross-correlation, within ±1 s, plus how late the sound stream starts after the picture."""
    sr, hop = 16000, 160
    env = lambda x: np.maximum(A.frames_db(x, hop), -60)
    a, b = env(A.read(mp4, sr)), env(A.read(voice, sr))
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    lags = range(-100, 101)
    c = [float(np.dot(a[max(0, k):n + min(0, k)], b[max(0, -k):n - max(0, k)])) for k in lags]
    v = next(s for s in st if s["codec_type"] == "video")
    au = next(s for s in st if s["codec_type"] == "audio")
    return lags[int(np.argmax(c))] * hop / sr + float(au.get("start_time", 0)) - float(v.get("start_time", 0))


def hud_spans(plan, tm):
    """(t0, t1, kind, box) of every HUD panel, while its beat is on screen."""
    out = []
    for b, (t0, t1) in zip(plan.get("beats", []), R.beat_spans(plan, tm["times"], tm["duration"])):
        out += [(t0, t1, k, box) for k, box in SC.hud_boxes({"beats": [b]})]
    return out


def overlap(p, q):
    return p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]


def checks(project, clip):
    """[(id, label, ok, what was measured, moment in s or None)] for project/export.mp4 (clip: the engine's clip)."""
    mp4 = os.path.join(project, "export.mp4")
    out = []
    if not os.path.exists(mp4):
        return [("export", "Vidéo exportée", False, "export.mp4 manque : refais le montage", None)]
    info = probe(mp4)
    st = info["streams"]
    v = next((s for s in st if s["codec_type"] == "video"), {})
    num, den = (v.get("r_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den or 1)
    ok = (v.get("width"), v.get("height")) == (W, H) and v.get("codec_name") == "h264" and \
        v.get("profile") == "High" and FPS[0] <= fps <= FPS[1]
    out.append(("format", "Image 1080×1920, H.264 High, 24 à 60 i/s", ok, "%sx%s, %s %s, %.2f i/s" % (
        v.get("width"), v.get("height"), v.get("codec_name"), v.get("profile"), fps), None))
    mb, dur = os.path.getsize(mp4) / 1e6, float(info["format"]["duration"])
    out.append(("poids", "Fichier de %d Mo au plus (TikTok)" % TIKTOK_MB, mb <= TIKTOK_MB, "%.0f Mo" % mb, None))
    long_ = [p for p, s in MAX_S.items() if dur > s]
    out.append(("duree", "Durée acceptée par TikTok, Reels et Shorts", not long_, "%.1f s%s" % (dur, "".join(
        ", trop longue pour %s (%d s au plus)" % (p, MAX_S[p]) for p in long_)), None))
    # picture
    y = lumas(mp4)
    bad = bad_frames(y)
    out.append(("images_noires", "Aucune image noire ni flash", not bad, "aucune" if not bad else "%d image(s), la 1re à %s" % (
        len(bad), SC._ts(bad[0] / fps)), bad[0] / fps if bad else None))
    fr, at = SC.longest_freeze(mp4)
    out.append(("image_figee", "Aucune image figée plus de 1,5 s", fr <= 1.5, "plus longue : %.1f s" % fr,
                at if fr > 1.5 else None))
    # sound
    lufs, peak = SC.loudness(mp4)
    out.append(("volume", "-14 LUFS à ±1, sans saturation (crête ≤ -1 dBTP)", -15 <= lufs <= -13 and peak <= -1.0,
                "%.1f LUFS, crête %.1f dBTP" % (lufs, peak), None))
    log = SC.ffmpeg_log(mp4, af="silencedetect=noise=%s:d=%s" % HOLE)
    hole = SC.longest(log, "silence_duration")
    at = re.search(r"silence_start: ([\d.]+)", log)
    out.append(("trous", "Aucun trou de son (silence complet)", not at, "aucun" if not at else "%.1f s à %s" % (
        hole, SC._ts(float(at.group(1)))), float(at.group(1)) if at else None))
    if SC.load(os.path.join(project, "scenes.json"), {}).get("boucle"):
        jump = boucle.measure(mp4)[1]
        out.append(("raccord", "Boucle : pas de saut de volume au raccord (%d dB au plus)" % boucle.LOOP_DB,
                    jump <= boucle.LOOP_DB, "saut de %.1f dB entre la fin et le début" % jump, max(0.0, dur - 0.1)))
    voice = os.path.join(project, "audio", "voix.wav")
    if os.path.exists(voice):
        lag = offset(mp4, voice, st)
        out.append(("decalage", "Voix et sous-titres synchrones", abs(lag) <= OFFSET, "décalage %+.2f s" % lag, None))
    # captions and HUD
    vtt = os.path.join(project, "captions.vtt")
    caps = SC.caption_boxes(open(vtt, encoding="utf-8").read()) if os.path.exists(vtt) else []
    plan, tm = (SC.load(os.path.join(clip, n)) for n in ("plan.json", "timings.json"))
    huds = hud_spans(plan, tm) if plan and tm else []
    x0, y0, x1, y1 = SC.SAFE
    off = [("sous-titre « %s »" % t, t0) for t0, t, _, b in caps if b[0] < x0 or b[1] < y0 or b[2] > x1 or b[3] > y1]
    off += [("interface « %s »" % k, t0) for t0, _, k, b in huds if b[0] < x0 or b[1] < y0 or b[2] > x1 or b[3] > y1]
    off += [("« %s » sous l'interface « %s »" % (t, k), c0) for c0, t, _, cb in caps
            for h0, h1, k, hb in huds if h0 <= c0 < h1 and overlap(cb, hb)]
    off.sort(key=lambda x: x[1])
    out.append(("zones_sures", "Sous-titres dans la zone sûre, jamais sur l'interface", not off,
                "tout est en place" if not off else "; ".join("%s à %s" % (w, SC._ts(t)) for w, t in off[:3]) +
                (" (+%d)" % (len(off) - 3) if len(off) > 3 else ""), off[0][1] if off else None))
    # scenes
    sc = SC.load(os.path.join(project, "scenes.json"), {}).get("scenes", [])
    path = lambda s: os.path.join(project, "clips", "scene_%02d.mp4" % s["n"])
    miss = [s for s in sc if not os.path.exists(path(s)) or not os.path.getsize(path(s))]
    out.append(("scenes", "Toutes les scènes ont leur clip", bool(sc) and not miss, "%d scène(s)%s" % (len(sc), "".join(
        ", la %d (%s) manque" % (s["n"], s["place"]) for s in miss[:3])), miss[0]["at"] if miss else None))
    return out


def run(project, clip):
    """The checklist, qc.json and a thumbnail of each red point that has a moment. Returns the qc.json content."""
    items = []
    shots = os.path.join(project, "qc")
    os.makedirs(shots, exist_ok=True)
    for f in os.listdir(shots):
        os.remove(os.path.join(shots, f))
    try:
        found = checks(project, clip)
    except Exception as e:  # a check that cannot run is a red point, never a silent pass
        found = [("controle", "Contrôle qualité exécuté en entier", False, str(e)[:200], None)]
    for cid, label, ok, what, t in found:
        item = dict(id=cid, label=label, ok=bool(ok), mesure=what, t=None if t is None else round(t, 2))
        if not ok and t is not None:
            jpg = os.path.join(shots, cid + ".jpg")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % t, "-i", os.path.join(project, "export.mp4"),
                            "-frames:v", "1", "-vf", "scale=180:-2", jpg])
            if os.path.exists(jpg):
                item["image"] = "qc/%s.jpg" % cid
        items.append(item)
    r = dict(ok=all(i["ok"] for i in items), rouges=sum(not i["ok"] for i in items), items=items)
    json.dump(r, open(os.path.join(project, "qc.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # a cp1252 pipe has no "≤": print "?" rather than crash
    for i in items:
        print("  %s %s : %s" % ("ok " if i["ok"] else "NON", i["label"], i["mesure"]), flush=True)
    print("contrôle qualité : %s" % ("prêt à publier" if r["ok"] else "%d point(s) rouge(s)" % r["rouges"]), flush=True)
    return r
