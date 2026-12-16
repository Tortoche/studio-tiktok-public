"""Self-check of audio.py:  python studio/pipeline/test_audio.py  (needs ffmpeg)"""
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio as A  # noqa: E402

SR = 22050
rs = np.random.RandomState(1)


def clicks(bpm, start, seconds, sr=SR):
    x = np.zeros(int(seconds * sr), np.float32)
    for t in np.arange(start, seconds, 60 / bpm):
        i = int(t * sr)
        x[i:i + 200] += np.hanning(400)[200:] * np.sin(np.arange(200) * 0.9) * 0.8
    return x


# tempo of a synthetic click track: librosa if here (its tempo comes in steps: 129.2 for 128), then the
# autocorrelation path (the engine's venv has no librosa), used for the rest of this test
if __import__("importlib.util").util.find_spec("librosa"):
    got, _ = A.tempo(clicks(128, 0.05, 20), SR)
    assert abs(got - 128) < 2, got
sys.modules["librosa"] = None  # import librosa -> ImportError
for sr in (22050, 48000):
    for bpm, start in ((100, 0.2), (128, 0.05), (75, 0.4), (112, 0.1)):
        got, first = A.tempo(clicks(bpm, start, 20, sr), sr)
        assert abs(got - bpm) < 0.2, (bpm, got)
        assert min(abs(first - start - k * 60 / bpm) for k in (-1, 0, 1)) < 0.02, (start, first)

# beats start again with every loop of the music
assert A.beat_grid(120, 0.1, 1.2, 3) == [0.1, 0.6, 1.1, 1.3, 1.8, 2.3, 2.5]

# snapping: within 0.12 s only, keeps the order, never makes a gap over 2.4 s (or longer than it was)
g = [k * 0.5 for k in range(20)]
assert A.snap([0.45, 1.3, 2.05], g) == [0.5, 1.3, 2.0]
assert A.snap([0.0, 2.35], g + [2.45]) == [0.0, 2.35]          # 2.45 would leave a 2.45 s shot
assert A.snap([0.0, 3.1], g) == [0.0, 3.0]                      # already over 2.4: may get shorter
assert A.snap([0.52, 0.55], g) == [0.5, 0.5] and A.snap([1.0], []) == [1.0]

# guessed types of salient sounds
assert A.classify(0.6, 1.2, 2000, 0.5) == "riser"
assert A.classify(0.01, 0.2, 300, 0.2) == "hit" and A.classify(0.01, 0.1, 5000, 0.2) == "pop"
assert A.classify(0.05, 0.5, 4000, 0.6) == "whoosh" and A.classify(0.01, 0.6, 1800, 0.05) == "ding"
x = rs.randn(6 * SR).astype(np.float32) * 0.003                # quiet room
t = np.arange(int(0.15 * SR)) / SR
x[SR:SR + len(t)] += np.sin(2 * np.pi * 70 * t) * np.exp(-t * 20) * 0.9           # 1 s: low thump
n = int(0.5 * SR)
x[3 * SR:3 * SR + n] += rs.randn(n) * np.hanning(n) * 0.4                          # 3 s: noise swell
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, "s.wav")
    A.write(p, x, SR)
    found = [(round(a["t"]), a["type"]) for a in A.analyse(p)]
    assert (1, "hit") in found and (3, "whoosh") in found, found

    # ducking: voice 1 s on / 1 s off, a steady music; measured by ffmpeg volumedetect
    sr = 48000
    on = (np.arange(10 * sr) // sr) % 2 == 0
    voice = (np.convolve(rs.randn(10 * sr), np.ones(6) / 6, "same") * 0.25 * on).astype(np.float32)  # speech-like: no hiss
    music = (np.sin(2 * np.pi * 220 * np.arange(10 * sr) / sr) * 0.5).astype(np.float32)
    A.write(os.path.join(td, "v.wav"), voice, sr)
    A.write(os.path.join(td, "m.wav"), A.duck(music, voice, sr), sr)
    for k in (0, 2, 4):
        v = A.mean_volume(os.path.join(td, "v.wav"), k + 0.1, k + 0.9)
        m = A.mean_volume(os.path.join(td, "m.wav"), k + 0.1, k + 0.9)
        up = A.mean_volume(os.path.join(td, "m.wav"), k + 1.45, k + 1.85)
        assert v - m >= 12, ("musique pas assez basse sous la voix", k, v, m)
        assert up - m >= 6, ("la musique ne remonte pas entre les phrases", k, m, up)

    # a project: sons.json made, sounds on the music's beats, music ducked, export at -14 LUFS
    pr = os.path.join(td, "projet")
    os.makedirs(os.path.join(pr, "audio"))
    A.write(os.path.join(pr, "audio", "voix.wav"), voice[:8 * sr], sr)
    A.write(os.path.join(pr, "audio", "fond.wav"), music[:8 * sr] * 0.05, sr)
    A.write(os.path.join(td, "musique.wav"), clicks(120, 0.0, 8, sr), sr)
    placed, mus, used, grid = A.soundtrack(pr, [("whoosh", 1.07, 0.35), ("pop", 2.9, 0.6), ("pop", 3.05, 0.6)], 8,
                                           music=os.path.join(td, "musique.wav"))
    cfg = json.load(open(os.path.join(pr, "sons.json"), encoding="utf-8"))
    assert abs(cfg["musique"]["bpm"] - 120) < 1 and mus == "audio/musique.wav", cfg["musique"]
    assert [s["t"] for s in placed] == [1.0, 3.0], (cfg["musique"], placed)             # snapped; the second pop is too close
    assert all(os.path.exists(os.path.join(pr, s["fichier"])) for s in placed) and len(used) == 3, used
    sfx, rows = A.film_rows(placed, mus, 8)
    assert 'title="whoosh"' in sfx[0] and 'at="1.000"' in sfx[0] and "audio/musique.wav#t=0,8.000" in rows[0]
    # an edited sons.json is kept on the next run: a new type, no file -> the next free sound of that type
    json.dump(dict(cfg, sons=[dict(cfg["sons"][0], type="ding", fichier="")]), open(os.path.join(pr, "sons.json"), "w"))
    again, _, _, _ = A.soundtrack(pr, [], 8)
    assert again[0]["type"] == "ding" and "ui_confirm" in again[0]["fichier"], again
    vid = os.path.join(td, "v.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=108x192:d=8:r=24", "-c:v", "libx264",
                    vid], check=True)
    A.export(pr, vid, 8, placed, mus)
    lufs = A.loudness(os.path.join(pr, "export.mp4"))
    assert abs(lufs - A.LUFS) < 1.0, lufs
    # ref2: plan events -> sound types; a HUD widget pops on the beat
    import style_ref2 as R
    plan = {"beats": [{"text": "a b", "set": "x"}, {"text": "c", "set": "x", "do": [{"do": "shock", "at": "w0"}],
                                                   "hud": {"kind": "bar", "label": "L", "from": 1, "to": 2}}]}
    spans, times = [(0, 1.2), (1.2, 2.5)], [[0, .3], [.3, .6], [1.2, 1.5]]
    ev = [(k, round(t, 3), v) for k, t, v in R.sound_events(plan, spans, times, 2.5, td)]
    assert ev == [("whoosh", 1.05, 0.35), ("hit", 1.2, 0.6), ("ding", 1.35, 0.6)], ev
    assert 'at="1.250"' in R.hud_clips(plan, spans, td, [1.4])[0] and 'at="1.200"' in R.hud_clips(plan, spans, td)[0]
print("ok audio")
