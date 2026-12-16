"""Self-check of versions.py (languages, formats) and a whole `traduire` on a tiny made-up video, with a fake
claude.cmd and a fake voice:  python studio/pipeline/test_versions.py  (ffmpeg and Town Story's venv needed)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dialogue as D  # noqa: E402
import style_ref2 as R  # noqa: E402
import studio as S  # noqa: E402
import versions as V  # noqa: E402

# ---------------------------------------------------------------- translation brief and its answer
beats = [dict(text="Dans cette ville, les menteurs tombent."), dict(text="Je n'ai rien fait !", speaker="jax")]
p = V.translate_prompt("en", beats, "C:/x/script.en.txt")
assert "anglais" in p and "exactement 2 lignes" in p and "C:/x/script.en.txt" in p and "accroche" in p
assert "1. Dans cette ville" in p and "2. JAX : Je n'ai rien fait !" in p and "Jax reste Jax" in p
assert V.read_translation("1. In this town, liars fall.\n\n2) JAX : I did nothing!\n", 2) == \
    ["In this town, liars fall.", "I did nothing!"]
try:
    V.read_translation("only one line", 2)
    raise AssertionError("a short translation must be refused")
except ValueError as e:
    assert "1 lignes au lieu de 2" in str(e)

# ---------------------------------------------------------------- retiming the same images
new = V.starts(["a b", "c d e"], [[0.1, .3], [.3, .6], [1.2, 1.4], [1.4, 1.6], [1.6, 2]], 2.5)
assert new == [(0.0, 1.2), (1.2, 2.5)]
src = [(0.0, 1.0), (1.0, 2.0)]
plan = V.retime(src, new, 24)
assert sum(n for *_, n in plan) == 60                       # every frame of the new voice is covered
assert plan[0] == (0.0, 1.0, 1.2, 29) and plan[1][2] == 1.25  # stretched, then capped (the rest is held)
assert V.retime([(0, 1)], [(0, 0.5)], 24)[0][2] == 0.8       # sped up at most 0.8, the rest cut
assert V.misfits(src, new) == [] and V.misfits(src, [(0, 0.5), (0.5, 2.5)]) == [1, 2]
assert V.remap(0.5, src, new) == 0.6 and abs(V.remap(1.5, src, new) - 1.85) < 1e-9

# ---------------------------------------------------------------- crop that follows the characters
cam = dict(pos=[0, -10, 2], target=[0, 0, 2], fov=60, roll=0, sx=0, sy=0)
x, y = V.project(cam, [0, 0, 2])
assert abs(x - 540) < 1e-6 and abs(y - 960) < 1e-6           # what the camera looks at is the middle
assert V.project(cam, [2, 0, 2])[0] > 540 and V.project(cam, [0, 0, 4])[1] < 960  # right is right, up is up
assert V.project(cam, [0, -20, 2]) is None                     # behind the camera
fr = lambda cut, x: dict(cut=cut, cam=cam, actors=dict(jax=dict(loc=[x, 0, 2 - V.CHEST]), x0=dict(loc=[-3, 0, 0])))
sh = V.shots(dict(frames=[fr(1, 0), fr(1, 0), fr(2, 3), fr(2, 3), fr(2, 3)]), {"jax"})
assert [s[:2] for s in sh] == [(0, 2), (2, 3)] and abs(sh[0][2][0] - 540) < 1e-6 and sh[1][2][0] > 700
assert V.shots(dict(frames=[dict(cut=1, cam=cam, actors={})]))[0][2] is None
assert V.crop_at("1:1", None) == (54, 474)                     # nobody: the middle
assert V.crop_at("1:1", (0, 0)) == (0, 0) and V.crop_at("16:9", (2000, 5000)) == (108, 705)  # kept inside the image
f = V.crop_filter("1:1", [(0, (10, 20)), (48, (30, 40))])
assert f.startswith("crop=972:972:if(lt(n\\,48)\\,10\\,30):if(lt(n\\,48)\\,20\\,40),scale=1080:1080") and "boxblur" not in f
assert "boxblur" in V.crop_filter("16:9", [(0, (0, 0))]) and "overlay=(W-w)/2" in V.crop_filter("16:9", [(0, (0, 0))])

# ---------------------------------------------------------------- captions and HUD inside each safe zone
for fmt, (w, h) in V.SIZES.items():
    top, bottom, side = V.SAFE[fmt]
    for font, lines in ((92, 1), (64, 2)):
        x0, y0, x1, y1 = V.caption_box(fmt, font, lines)
        assert x0 >= side * w - 1e-6 and x1 <= w * (1 - side) + 1e-6 and y0 >= top * h and y1 <= h * (1 - bottom), (fmt, font)
    for kind, box in R.BOXES.items():
        bx, by, bw, bh = V.hud_box(fmt, box)
        assert bx >= side * w - 1 and bx + bw <= w * (1 - side) + 1 and by >= top * h - 1 and by + bh <= h * (1 - bottom) + 1, \
            (fmt, kind, (bx, by, bw, bh))
row = '  <iframe id="hud_01" title="timer" src="hud/hud_01.html#t=0,2.000" at="1.000" ' \
      'style="left: 0px; top: 150px; width: 1080px; height: 300px"></iframe>'
assert 'style="left: 656px; top: 84px; width: 608px; height: 169px"' in V.hud_rows([row], "16:9")[0]

v = S.vtt(["In", "this", "town,"], [[0, .3], [.3, .5], [.5, .9]], 1.2)
assert V.cues(v) == [(0, .3, None, "in"), (.3, .5, None, "this"), (.5, 1.2, None, "town")]
ph = R.vtt_phrases(["I", "lied."], [[0, .4], [.4, 1]], 1.5, ["jax", "jax"])
assert V.cues(ph) == [(0, 1.5, "JAX", "I lied.")]
a = V.ass(ph, "16:9")
assert "PlayResX: 1920" in a and "Arial Black,64," in a and "{\\pos(960,864)}{\\fs36\\c&H001AE1FF&}JAX\\N{\\r}I lied." in a
v9 = V.ass(R.vtt_phrases(["anticonstitutionnellement"], [[0, 1]], 1, ["jax"]), "9:16")  # inside x 60-960
assert ",60,120,0,1" in v9 and "\\pos(510," in v9 and "{\\fs45}anticonstitutionnellement" in v9, v9
assert "position:50%" in V.vtt_for(ph, "16:9") and "position:47%" in V.vtt_for(ph, "9:16")
assert "line:80%" in V.vtt_for(v, "16:9") and "font-size: 92px" in V.vtt_for(v, "16:9")
assert "00:00:01.000 --> 00:00:02.400" in V.vtt_for(v, "1:1", shift=lambda t: 2 * t)

# ---------------------------------------------------------------- a whole `traduire`: fake claude.cmd, fake voice
tmp = tempfile.mkdtemp(prefix="versions_test_")
try:
    clip, out = os.path.join(tmp, "clips", "v"), os.path.join(tmp, "projets", "v")
    for k in range(2):
        os.makedirs(os.path.join(clip, "segs", str(k)))
        json.dump(dict(fps=24, frames=[fr(k + 1, k)] * 24), open(os.path.join(clip, "segs", str(k), "bake.json"), "w"))
    os.makedirs(os.path.join(clip, "audio"))
    json.dump(dict(cast={"jax": "jax"}, beats=beats), open(os.path.join(clip, "plan.json"), "w", encoding="utf-8"))
    json.dump(dict(words="a b c d e f g h i".split(), times=[[i * .2, i * .2 + .15] for i in range(9)], duration=2.0),
              open(os.path.join(clip, "timings.json"), "w"))
    os.makedirs(os.path.join(out, "clips"))
    os.makedirs(os.path.join(out, "audio"))
    S.ff("-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=24", "-t", "2", "-pix_fmt", "yuv420p",
         os.path.join(out, "clips", "scene_01.mp4"))
    import numpy as np
    tone = lambda n, f=220: (0.3 * np.sin(np.arange(n) * 2 * np.pi * f / 48000)).astype(np.float32)
    S.write_wav(os.path.join(out, "audio", "voix.wav"), tone(96000), 48000)
    S.write_wav(os.path.join(out, "audio", "fond.wav"), tone(96000, 110) * 0.3, 48000)
    open(os.path.join(out, "film.html"), "w", encoding="utf-8").write(S.film_html("v", [(1, "school", 0, 2)], 2))
    json.dump(dict(duration=2.0, scenes=[dict(n=1, place="school", at=0, length=2)]), open(os.path.join(out, "scenes.json"), "w"))
    # fake claude.cmd first in PATH: writes the translation where the brief says (passed by the test, cmd.exe drops
    # the prompt's newlines)
    bin_ = os.path.join(tmp, "bin")
    os.makedirs(bin_)
    open(os.path.join(bin_, "fake.py"), "w").write(
        "import os\nopen(os.environ['FAKE_OUT'], 'w', encoding='utf-8').write('1. In this town, liars fall.\\n2. JAX : I did nothing!\\n')\n")
    open(os.path.join(bin_, "claude.cmd"), "w").write('@"%s" "%%~dp0fake.py"\n' % sys.executable)
    os.environ["PATH"] = bin_ + os.pathsep + os.environ["PATH"]
    os.environ["FAKE_OUT"] = os.path.join(clip, "script.en.txt")
    S.CLIPS, S.PROJECTS, S.VOICES = os.path.join(tmp, "clips"), os.path.join(tmp, "projets"), os.path.join(tmp, "voix.json")
    heard = []

    def fake_voice(work, lines, voices, py, ts):  # one 0.25 s burst per word, the speakers' voices recorded
        heard.append((lines, voices))
        n = sum(len(t.split()) for _, t in lines)
        S.write_wav(os.path.join(work, "audio", "vo_raw.wav"),
                    np.concatenate([np.concatenate([tone(12000, 300), np.zeros(4800, np.float32)])] * n), 48000)
    D.make_voice = fake_voice
    S.cmd_traduire(type("A", (), dict(name="v", langue="en"))())
    lines, voices = heard[0]
    assert lines == [["narrateur", "In this town, liars fall."], ["jax", "I did nothing!"]], lines
    assert voices["narrateur"]["voice"] == S.EDGE_VOICE and voices["jax"]["provider"] == "edge"
    assert open(os.path.join(out, "script.en.txt"), encoding="utf-8").read().startswith("1. In this town")
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0",
                            os.path.join(out, "export.en.mp4")], capture_output=True, text=True).stdout.split()
    assert probe == ["video,1080,1920", "audio"], probe
    cap = open(os.path.join(out, "captions.en.vtt"), encoding="utf-8").read()
    assert "JAX" in cap and "I did nothing!" in cap, cap                  # dialogue: who speaks above the phrase
    assert json.load(open(os.path.join(out, "versions", "en", "info.json")))["langue"] == "en"
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("versions ok")
