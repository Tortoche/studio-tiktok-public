"""Inspiration: a video, sound or picture the person likes, measured locally with ffmpeg (never put in a video).

    python studio/pipeline/inspiration.py <folder>     folder = STUDIO_PROJECTS/inspiration/<id>

The folder holds source.<ext> (a dropped file) or link.json ({"url": ...}): a link is fetched with yt-dlp only when
yt-dlp is installed (the engine's venv or the PATH). Writes fiche.json (numbers) and fiche.txt (a few lines for the
script and staging prompts).
"""
import glob
import json
import os
import re
import shutil
import statistics
import subprocess
import sys

from paths import PROJECTS, TS

INSP = os.path.join(PROJECTS, "inspiration")
IMAGE = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
SCENE = 0.28  # a cut: the frame differs from the one before by more than this


def ffmpeg(*args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stderr


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json",
                        path], capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    kinds = {s.get("codec_type") for s in j.get("streams", [])}
    return float(j.get("format", {}).get("duration") or 0), kinds


def analyse(path):
    """Numbers of one file: duration, cuts, median shot, first cut, saturation, brightness, loudness."""
    duration, kinds = probe(path)
    if not kinds & {"video", "audio"}:
        raise ValueError("fichier illisible : ce n'est pas une vidéo, un son ou une image")
    image = path.lower().endswith(IMAGE)
    f = dict(kind="image" if image else "vidéo" if "video" in kinds else "audio", duration=round(duration, 2))
    if "video" in kinds:
        if not image:
            cuts = [float(t) for t in re.findall(r"pts_time:([\d.]+)",
                                                ffmpeg("-i", path, "-an", "-vf", "select='gt(scene,%s)',showinfo" % SCENE,
                                                       "-f", "null", "-"))]
            shots = [b - a for a, b in zip([0.0] + cuts, cuts + [duration]) if b > a]
            f.update(cuts=len(cuts), median_shot=round(statistics.median(shots), 2) if shots else round(duration, 2),
                     first_cut=round(cuts[0], 2) if cuts else None)
        log = ffmpeg("-i", path, "-an", "-vf", ("" if image else "fps=2,") + "scale=320:-2,signalstats,metadata=print",
                     "-f", "null", "-")
        mean = lambda k: round(statistics.mean(map(float, re.findall(r"lavfi\.signalstats\.%s=([\d.]+)" % k, log)) or [0]), 1)
        f.update(saturation=mean("SATAVG"), brightness=mean("YAVG"))
    if "audio" in kinds:
        log = ffmpeg("-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-")
        v = lambda k: float((re.search(r"%s: (-?[\d.]+) dB" % k, log) or [0, "nan"])[1])
        f.update(mean_volume=v("mean_volume"), max_volume=v("max_volume"))
    return f


def text(f):
    """A few French lines from the numbers."""
    n = lambda x: ("%.1f" % x).replace(".", ",")
    out = []
    if f["kind"] == "vidéo":
        out.append("Vidéo de %s s : %d coupes, un plan toutes les %s s (médiane)%s." % (
            n(f["duration"]), f["cuts"], n(f["median_shot"]),
            ", première coupe à %s s" % n(f["first_cut"]) if f.get("first_cut") is not None else ", aucune coupe"))
    elif f["kind"] == "audio":
        out.append("Son de %s s." % n(f["duration"]))
    else:
        out.append("Image fixe.")
    if "saturation" in f:
        sat = "terne" if f["saturation"] < 25 else "aux couleurs normales" if f["saturation"] < 55 else "très saturée"
        lum = "sombre" if f["brightness"] < 80 else "lumineuse" if f["brightness"] > 150 else "ni sombre ni claire"
        out.append("Image %s, %s (saturation %s, luminosité %s/255)." % (sat, lum, n(f["saturation"]), n(f["brightness"])))
    if f.get("mean_volume") == f.get("mean_volume") and "mean_volume" in f:  # not NaN
        loud = "fort" if f["mean_volume"] > -18 else "calme" if f["mean_volume"] < -30 else "moyen"
        out.append("Son %s (moyenne %s dB, crête %s dB)." % (loud, n(f["mean_volume"]), n(f["max_volume"])))
    return " ".join(out)


def ytdlp():
    """yt-dlp from the engine's venv, else the PATH; None if not installed (a link is then only kept)."""
    venv = os.path.join(TS, ".venv", "Scripts" if os.name == "nt" else "bin", "yt-dlp" + (".exe" if os.name == "nt" else ""))
    return venv if os.path.exists(venv) else shutil.which("yt-dlp")


def source(folder):
    found = [p for p in glob.glob(os.path.join(folder, "source.*")) if not p.endswith(".part")]
    if found:
        return found[0]
    link = os.path.join(folder, "link.json")
    exe = ytdlp()
    if not os.path.exists(link) or not exe:
        return None
    url = json.load(open(link, encoding="utf-8"))["url"]
    subprocess.run([exe, "--no-playlist", "-f", "b[ext=mp4]/bv*+ba/b", "--merge-output-format", "mp4", "-o", os.path.join(folder, "source.%(ext)s"), url], check=True)
    return source(folder) if glob.glob(os.path.join(folder, "source.*")) else None


def make(folder):
    """fiche.json + fiche.txt for one inspiration folder; None if there is nothing to measure yet."""
    src = source(folder)
    if not src:
        return None
    f = analyse(src)
    f["text"] = text(f)
    json.dump(f, open(os.path.join(folder, "fiche.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(os.path.join(folder, "fiche.txt"), "w", encoding="utf-8").write(f["text"] + "\n")
    return f


def prompt(ident):
    """For the script and staging prompts: what the inspiration looks and sounds like ("" if none or not measured)."""
    p = os.path.join(INSP, os.path.basename(ident or ""), "fiche.txt")
    if not ident or not os.path.exists(p):
        return ""
    return ("Inspiration (une vidéo que la personne aime ; ne la copie pas, reprends seulement son rythme, son ton et "
            "son ambiance) : " + open(p, encoding="utf-8").read().strip() + "\n\n")


if __name__ == "__main__":
    try:
        r = make(sys.argv[1])
    except ValueError as e:
        open(os.path.join(sys.argv[1], "fiche.json"), "w", encoding="utf-8").write(json.dumps(dict(error=str(e)), ensure_ascii=False))
        sys.exit(str(e))
    print(r["text"] if r else "rien à analyser : yt-dlp n'est pas installé, dépose le fichier à la place")
