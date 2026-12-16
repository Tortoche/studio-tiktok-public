"""Self-check of qc.py:  python studio/pipeline/test_qc.py   (numpy, ffmpeg)"""
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qc  # noqa: E402

sys.stdout.reconfigure(encoding="cp1252")  # a redirected French Windows console, on any computer

y = np.full(10, 120.0)
y[2], y[7] = 16, 250  # a black frame, a lone flash
assert qc.bad_frames(y) == [2, 7]
assert qc.bad_frames(np.array([120.0] * 5 + [220.0] * 5)) == []  # a cut is not a flash

tmp = tempfile.mkdtemp(prefix="qc_test_")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def project(name, video, audio):
    p = os.path.join(tmp, name)
    os.makedirs(os.path.join(p, "clips"))
    ffmpeg("-f", "lavfi", "-i", video, "-f", "lavfi", "-i", audio, "-c:v", "libx264", "-profile:v", "high", "-preset",
           "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
           os.path.join(p, "export.mp4"))
    json.dump({"scenes": [{"n": 1, "place": "cantine", "at": 0}]}, open(os.path.join(p, "scenes.json"), "w"))
    open(os.path.join(p, "clips", "scene_01.mp4"), "wb").write(b"x")
    return p


def failed(r):
    return {i["id"] for i in r["items"] if not i["ok"]}


good = project("bon", "testsrc2=s=1080x1920:r=24:d=4", "anoisesrc=d=4:a=0.2")
qc.A.master(os.path.join(good, "export.mp4"))
r = qc.run(good, good)  # no plan.json there: no HUD
assert r["ok"] and r["rouges"] == 0, failed(r)

bad = project("mauvais", "color=black:s=540x960:r=24:d=4", "anullsrc=d=4")
os.remove(os.path.join(bad, "clips", "scene_01.mp4"))
r = qc.run(bad, bad)
assert not r["ok"] and {"format", "images_noires", "image_figee", "volume", "trous", "scenes"} <= failed(r), failed(r)
assert json.load(open(os.path.join(bad, "qc.json"), encoding="utf-8")) == r
assert os.path.exists(os.path.join(bad, "qc", "images_noires.jpg"))

open(os.path.join(bad, "export.mp4"), "wb").write(b"pas une video")  # a check that cannot run is red, never a pass
assert failed(qc.run(bad, bad)) == {"controle"}
os.remove(os.path.join(bad, "export.mp4"))
assert failed(qc.run(bad, bad)) == {"export"}
# a looped project whose sound jumps at the seam is red; not looped, it is not checked
seam = project("raccord", "testsrc2=s=1080x1920:r=24:d=4", "anoisesrc=d=4:a=0.2,volume='if(lt(t,3),1,0.1)':eval=frame")
assert "raccord" not in failed(qc.run(seam, seam))
json.dump({"boucle": True, "scenes": []}, open(os.path.join(seam, "scenes.json"), "w"))
assert "raccord" in failed(qc.run(seam, seam))
qc.boucle.sound(os.path.join(seam, "export.mp4"))
assert "raccord" not in failed(qc.run(seam, seam))
print("qc ok")
