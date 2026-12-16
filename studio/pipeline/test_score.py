"""Self-check of score.py:  python studio/pipeline/test_score.py   (Town Story's venv: numpy, the engine, ffmpeg)

Synthetic cases for every measure, the real clip menteur_tombe (a copy, the engine's clip is never touched) and the
loop with a fake `claude.cmd` that answers as the critics and the corrector would (deterministic)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="score_test_")
os.environ["STUDIO_PROJECTS"] = os.path.join(TMP, "projets")  # no weights, no history of the real videos
os.makedirs(os.environ["STUDIO_PROJECTS"])
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as S  # noqa: E402
import studio  # noqa: E402

# ---------------------------------------------------------------- synthetic: the code's checks and the total
words = ("Dans cette ville, chaque fois que tu mens, tu tombes. " * 6 + "Abonne-toi.").split()
times = [[0.1 + i * 0.26, 0.1 + i * 0.26 + 0.22] for i in range(len(words))]
dur = times[-1][1] + 0.2
cuts_at = [1.0 * k for k in range(1, int(dur))]
good = dict(words=words, times=times, duration=dur, shots=[1.0] * int(dur) + [dur - int(dur)],
            sfx=[(t + 0.05, "s%d" % (k % 3)) for k, t in enumerate(cuts_at)], hud=[], first_action=0.0,
            captions=S.caption_boxes(studio.vtt(words, times, dur)), hud_boxes=[], script=" ".join(words),
            similarity=0.2, rendered=True, lufs=-14.2, peak=-1.5, mix_silence=0.1, freeze=0.0, music_gap=15.0, loop=(0.99, 1.0))
c = S.code_checks(good)
assert all(ok for ok, _ in c.values()), {k: v for k, v in c.items() if not v[0]}
r = S.total(c, {k: (True, "ok") for k in S.JURY})
assert r["score"] == 100 and not r["plafonne"] and not r["a_mesurer"], r["score"]
assert sum(b["total"] for b in r["blocs"]) == 100
assert [b["total"] for b in r["blocs"]] == [25, 15, 20, 10, 15, 10, 5]

bad = dict(good, times=[[t0 + 0.5, t1 + 0.5] for t0, t1 in times], shots=[2.0] * 10 + [3.2], lufs=-10.0, peak=0.2,
           sfx=[(1.0, "boum"), (3.0, "boum")], first_action=None, similarity=0.8, music_gap=6.0, freeze=2.4,
           captions=S.caption_boxes(S.R.vtt_phrases(words, times, dur, ["leo"] * len(words))),
           hud_boxes=[("timer", (70, 170, 1010, 430))])  # the old ref2 timer, before it moved inside the safe zone
x0, y0, x1, y1 = S.SAFE
assert all(a >= x0 and b >= y0 and c <= x1 and d <= y1 for _, (a, b, c, d) in
           S.hud_boxes({"beats": [{"hud": [{"kind": "timer"}, {"kind": "bar"}]}, {"hud": {"kind": "phone"}}]}))
c = S.code_checks(bad)
for k in ("premier_mot", "premier_changement", "plans", "loudness", "originalite", "musique", "image_figee",
          "bruitages", "zones_sures"):
    assert not c[k][0], (k, c[k])
assert "3.20 s" in c["plans"][1] and "-10.0 LUFS" in c["loudness"][1], c["plans"]
r = S.total(c, {k: (True, "ok") for k in S.JURY})
assert r["plafonne"] and r["score"] <= 79 and "Premier mot avant 0,3 s" in r["bloquants"], r
# the CTA: short and at the very end passes, a long one in the middle fails
long_cta = dict(good, words=["Abonne-toi", "vite", "et", "commente", "tout", "de", "suite", "ici."] + words[8:])
assert not S.code_checks(long_cta)["cta"][0]
# not rendered: pictures and mixed sound are « à mesurer », the score is over what was measured
r = S.total(S.code_checks(dict(good, lufs=None, peak=None, freeze=None, music_gap=None, mix_silence=None, loop=None)), {})
assert set(r["a_mesurer"]) == {"-14 LUFS à ±1, sans saturation (crête ≤ -1 dBTP)", "Musique au moins 12 dB sous la voix",
                               "Aucune image figée plus de 1,5 s",
                               "Dernière image et son de fin raccordés au début (boucle.py)"} | {c[4] for c in S.CRITERIA if c[5] == "jury"}
assert r["score"] == 100
# the loop: a last frame unlike the first, or a sound level that jumps at the seam, fails
assert not S.code_checks(dict(good, loop=(0.6, 1.0)))["raccord"][0] and not S.code_checks(dict(good, loop=(0.99, 9.0)))["raccord"][0]
# calibrated weights
json.dump({"originalite": 0}, open(os.path.join(os.environ["STUDIO_PROJECTS"], "score_weights.json"), "w"))
assert S.weights()["originalite"] == 0 and S.weights()["premier_mot"] == 5
os.remove(os.path.join(os.environ["STUDIO_PROJECTS"], "score_weights.json"))

# captions never leave the safe zone, whatever the text: long phrase, long single word (broken), both caption styles
for text in ("chaque fois que quelqu'un", "anticonstitutionnellement " * 4):
    words = text.split()
    times = [[i, i + 1] for i in range(len(words))]
    for v in (S.R.vtt_phrases(words, times, len(words), ["leo"] * len(words)), studio.vtt(words, times, len(words))):
        assert "overflow-wrap: anywhere" in v
        for _, t, _, (x0, y0, x1, y1) in S.caption_boxes(v):
            assert S.SAFE[0] <= x0 and x1 <= S.SAFE[2] and S.SAFE[1] <= y0 and y1 <= S.SAFE[3], (t, x0, y0, x1, y1)
# caption boxes: a word in the middle is safe
b = S.caption_boxes(studio.vtt(["quarante-deux"], [[0, 1]], 1))[0]
assert b[2] == 1 and S.SAFE[0] <= b[3][0] and b[3][2] <= S.SAFE[2], b
assert S.similarity("Dans cette ville tout le monde vole", ["dans cette ville, tout le monde vole !"]) == 1.0
assert S.hud_boxes({"beats": [{"hud": {"kind": "timer"}}, {"hud": {"kind": "card"}}]}) == [("timer", (70, 230, 960, 490))]

# ---------------------------------------------------------------- synthetic media: loudness, silences, freezes
ff = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)
wav, mp4 = os.path.join(TMP, "s.wav"), os.path.join(TMP, "s.mp4")
ff("-f", "lavfi", "-i", "sine=f=440:d=1,volume=-12dB", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1", "-f", "lavfi",
   "-i", "sine=f=440:d=1,volume=-12dB", "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", "-ar", "44100", wav)
lufs, peak = S.loudness(wav)
assert -36 < lufs < -33 and -31 < peak < -29, (lufs, peak)  # sine at 1/8 (-18 dBFS) then -12 dB
assert 0.9 < S.longest(S.ffmpeg_log(wav, af="silencedetect=noise=-35dB:d=0.4"), "silence_duration") < 1.1
ff("-f", "lavfi", "-i", "color=c=blue:s=270x480:d=2", "-f", "lavfi", "-i", "testsrc=s=270x480:d=1", "-filter_complex",
   "[0][1]concat=n=2:v=1:a=0", mp4)
fr = S.longest(S.ffmpeg_log(mp4, vf="freezedetect=n=0.003:d=1.5"), "freeze_duration")
assert 1.8 < fr < 2.2, fr

# ---------------------------------------------------------------- the real clip menteur_tombe (a copy)
SRC = os.path.join(studio.CLIPS, "menteur_tombe")
if not os.path.exists(os.path.join(SRC, "out.mp4")):
    print("menteur_tombe absent : mesures réelles et boucle sautées")
    sys.exit(0)
MT = os.path.join(TMP, "menteur_tombe")
os.makedirs(os.path.join(MT, "audio"))
for n in ("plan.json", "timings.json", "script.txt", "sfx.json", "out.mp4", "audio/vo.wav", "audio/mix.wav",
          "audio/final_audio.wav"):
    shutil.copyfile(os.path.join(SRC, n), os.path.join(MT, n))
os.utime(os.path.join(MT, "out.mp4"))  # rendered after its plan
f = S.facts(MT)
c = S.code_checks(f)
assert f["rendered"] and len(f["shots"]) == 44 and abs(f["duration"] - 60.99) < 0.01, len(f["shots"])
assert c["plans"][0] is False and "médiane 1.35 s" in c["plans"][1], c["plans"]  # the old clip is too slow: capped
assert c["premier_mot"][0] and c["zones_sures"][0] and c["sous_titres"][0] and c["debit"][0], c
assert c["loudness"][0] and abs(f["lufs"] + 14.4) < 0.3 and f["peak"] < -1, (f["lufs"], f["peak"])
assert 11 < f["music_gap"] < 14 and f["freeze"] < 1.5, (f["music_gap"], f["freeze"])
assert not c["bruitages"][0] and not c["silences"][0], (c["bruitages"], c["silences"])
assert c["cta"][0] and "Dis-le en commentaire" in c["cta"][1], c["cta"]

# apply(): a beat's fields change, its text never; a script change needs the voice to be redone
plan0 = open(os.path.join(MT, "plan.json"), "rb").read()
done, refused = S.apply(MT, [{"beat": 2, "set": {"text": "x", "life": [3]}}, {"beat": 40, "set": {"life": [1]}},
                             {"remplacer": "Mon pote Jax", "par": "Mon ami Jax"}], script_ok=False)
p = json.load(open(os.path.join(MT, "plan.json"), encoding="utf-8"))
assert done == ["beat 2 : life"] and len(refused) == 2 and p["beats"][2]["life"] == [3] and p["beats"][2]["text"] != "x"
done, _ = S.apply(MT, [{"remplacer": "Mon pote Jax", "par": "Mon ami Jax"}], script_ok=True)
assert done and "Mon ami Jax" in open(os.path.join(MT, "script.txt"), encoding="utf-8").read()
assert any("Mon ami Jax" in b["text"] for b in json.load(open(os.path.join(MT, "plan.json"), encoding="utf-8"))["beats"])
shutil.copyfile(os.path.join(SRC, "script.txt"), os.path.join(MT, "script.txt"))
open(os.path.join(MT, "plan.json"), "wb").write(plan0)
os.utime(os.path.join(MT, "out.mp4"))

# ---------------------------------------------------------------- the loop, with a fake claude.cmd
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)
open(os.path.join(BIN, "fake_claude.py"), "w", encoding="utf-8").write('''import json, sys
p = sys.stdin.buffer.read().decode("utf-8")
open(sys.argv[0] + ".calls", "a", encoding="utf-8").write(("corrector" if "Tu corriges" in p else "critic") + "\\n")
if "Tu corriges" in p:
    print(json.dumps({"corrections": [{"beat": 16, "set": {"do": [{"who": "leo", "do": "face", "face": "shock", "at": 0}]}}],
                      "pourquoi": "la fin montre la tete de Leo du debut"}))
else:
    end = [l for l in p.splitlines() if "] beat 16," in l]
    crit = {k: {"ok": True} for k in ["enjeu", "force_accroche", "premisse", "escalade", "chute", "emotions", "commentaire",
                                       "visages"]}
    looped = bool(end) and "leo:shock" in end[0]
    for k in ("boucle", "chute", "emotions"):
        crit[k] = {"ok": looped, "preuve": "0:58.6 la fin ne revient pas au debut"}
    print("Voici mon avis : " + json.dumps({"criteres": crit}))
''')
open(os.path.join(BIN, "claude.cmd"), "w").write('@"%s" "%%~dp0fake_claude.py" %%*\n' % sys.executable)
os.environ["PATH"] = BIN + os.pathsep + os.environ["PATH"]
calls = os.path.join(BIN, "fake_claude.py.calls")

# 1. the old clip is capped at 79 (median shot 1.35 s): the fix takes it from 75 to the cap, then two rounds gain
#    nothing and the loop stops; round 2 (the first at 79) is kept
r = S.autocorrect(MT)
log = open(os.path.join(MT, "score_log.md"), encoding="utf-8").read()
assert r["tours"] == [75, 79, 79, 79] and r["tour"] == 2 and r["modifie"], r["tours"]
assert "deux tours de suite" in log and "beat 16 : do" in log and "**(bloquant)**" in log, log
assert "[accroche] 0:58.6 la fin ne revient pas au debut" in log and "Meilleure version : tour 2, 79/100" in log, log
assert open(os.path.join(MT, "plan.json"), "rb").read() != plan0  # the best version (round 2) is the one left
assert open(calls).read().count("critic") == 16 and open(calls).read().count("corrector") == 3
assert json.load(open(os.path.join(MT, "score.json"), encoding="utf-8"))["jury"]["boucle"][0] is True
open(os.path.join(MT, "plan.json"), "wb").write(plan0)

# 2. nothing blocks: the fix makes the ending loop, 85 -> 100, stop at the goal and keep round 2
os.remove(calls)
real = S.code_checks
S.code_checks = lambda f: {k: (True, "ok") for k, (ok, _) in real(f).items()}
proj = os.path.join(os.environ["STUDIO_PROJECTS"], "menteur_tombe")
os.makedirs(proj)
r = S.autocorrect(MT, proj)
S.code_checks = real
assert r["tours"] == [85, 100] and r["tour"] == 2 and r["modifie"] and r["score"] == 100, r["tours"]
assert "objectif atteint" in open(os.path.join(proj, "score_log.md"), encoding="utf-8").read()
assert json.load(open(os.path.join(MT, "plan.json"), encoding="utf-8"))["beats"][16]["do"][0]["face"] == "shock"
# after the final render the jury is not asked again: rescore keeps its verdicts and measures the rest
os.utime(os.path.join(MT, "out.mp4"))
r2 = S.rescore(MT, proj)
assert open(calls).read().count("critic") == 8 and r2["plafonne"] and "Scores des tours : 85, 100" in \
    open(os.path.join(proj, "score_log.md"), encoding="utf-8").read()
assert json.load(open(os.path.join(proj, "score.json"), encoding="utf-8"))["score"] == r2["score"] == 79

shutil.rmtree(TMP, ignore_errors=True)
print("score ok")
