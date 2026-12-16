"""Self-check of boucle.py:  python studio/pipeline/test_boucle.py   (numpy, ffmpeg)"""
import os
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boucle as B  # noqa: E402

SR = 8000
x = np.random.default_rng(1).uniform(-0.5, 0.5, 3 * SR).astype(np.float32)
y = B.seam(x, SR)
assert len(y) == len(x) and abs(y[-1] - x[0]) < 1e-6 and np.array_equal(y[:SR], x[:SR])  # the last sample meets the first
loop = np.arange(2 * SR, dtype=np.float32) / (2 * SR)
assert abs(B.into_start(x, loop, SR)[-1] - loop[-1]) < 1e-6
quiet = np.concatenate([x[:SR], x[SR:] * 0.5])
z = B.level_to_start(quiet, SR)
assert abs(np.abs(z[-400:]).mean() / np.abs(z[:400]).mean() - 1) < 0.15
assert len(B.seam(x[:1], SR)) == 1

# a picture that ends far from its first frame, a sound that ends 4 times louder
mp4 = os.path.join(tempfile.mkdtemp(prefix="boucle_test_"), "export.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=270x480:r=24:d=1.5", "-f", "lavfi", "-i",
                "color=black:s=270x480:r=24:d=1.5", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-filter_complex",
                "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a]volume='if(lt(t,2.5),1,4)':eval=frame[a]", "-map", "[v]", "-map",
                "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", mp4], check=True)
sim, jump = B.measure(mp4)
assert sim < 0.3 and jump > 6, (sim, jump)
B.video(mp4)
after, _ = B.measure(mp4)
assert after >= 0.92, after
assert abs(B.probe(mp4)[1] - 3) < 0.1 and os.listdir(os.path.dirname(mp4)) == ["export.mp4"]
print("boucle ok")

# the sound: a loud start against a near-silent end (15 dB and more) is joined under the threshold, picture untouched
mp4 = os.path.join(tempfile.mkdtemp(prefix="boucle_test_"), "export.mp4")
for gain, label in (("if(lt(t,2),1,0.1)", "quiet end"), ("if(lt(t,1),0.01,1)", "quiet start")):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=white:s=270x480:r=24:d=3", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=3", "-af", "volume='%s':eval=frame" % gain, "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", mp4], check=True)
    assert B.measure(mp4)[1] > B.LOOP_DB, label
    B.sound(mp4)
    assert B.measure(mp4)[1] <= B.LOOP_DB, (label, B.measure(mp4)[1])
print("raccord son ok")
