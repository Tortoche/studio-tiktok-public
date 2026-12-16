"""A project's sound: free sounds by type, the music's tempo, sounds on the beat, the music ducked under the voice.

sons.json in the project, made by assemble if missing, then kept (edit it, or delete it to start again):
  {"musique": {"fichier": "assets/sons/m.mp3", "bpm": 112.0, "depart": 0.05, "sous_voix_db": 15, "licence": "..."},
   "sons": [{"t": 3.2, "type": "whoosh", "volume": 0.35, "origine": "plan", "fichier": "assets/sons/whoosh_0.wav"}]}
  a sound without "fichier" gets the next free sound of its type (sons_types.json); "cale": false keeps it off the beat.
Never a sound taken from a reference video: analyse() only reads when its salient sounds happen and guesses their type.

    python audio.py analyse video.mp4     moments -> guessed type (the table assemble --sons-ref uses)
    python audio.py tempo musique.mp3     bpm and first beat
    python audio.py niveau film.mp4       integrated loudness (LUFS)
"""
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from paths import TS  # noqa: E402

TYPES = json.load(open(os.path.join(HERE, "sons_types.json"), encoding="utf-8"))
SFX_DIR = os.path.join(TS, "assets", "sfx")
TOL, MAX_SHOT = 0.12, 2.4  # snap within 0.12 s of a beat; a shot never longer than 2.4 s (studio.rhythm_problems)
UNDER, GAP = 15, 6  # music this many dB under the voice while someone speaks (>= 12 measured), and between phrases
LUFS = -14
CEIL = 10 ** (-1.5 / 20)  # limiter ceiling: -1 dBTP with 0.5 dB kept for the AAC encoder
# voice chain: rumble under 80 Hz cut, « s » softened, 3:1 compression from -20 dB, +2.5 dB of presence at 3.5 kHz
VOICE = ("highpass=f=80,deesser=i=0.4,acompressor=threshold=-20dB:ratio=3:attack=5:release=80:makeup=2,"
         "equalizer=f=3500:t=q:w=1.2:g=2.5")
HOP = 256


# ---------------------------------------------------------------- reading and measuring
def read(path, sr):
    """Any audio or video file -> mono float32 at sr (ffmpeg)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def write(path, x, sr):
    w = wave.open(path, "w")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    w.close()


def frames_db(x, hop=HOP):
    n = len(x) // hop
    return 10 * np.log10(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1) + 1e-10)


def loudness(path):
    """Integrated loudness (LUFS, ffmpeg ebur128)."""
    err = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", err)[-1])


def mean_volume(path, t0=0.0, t1=None):
    """Mean level in dB (ffmpeg volumedetect) between t0 and t1 seconds."""
    trim = "atrim=%.3f%s," % (t0, ":%.3f" % t1 if t1 else "")
    err = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", trim + "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return float(re.findall(r"mean_volume: (-?[\d.]+) dB", err)[-1])


# ---------------------------------------------------------------- tempo and beats
def tempo(x, sr):
    """(bpm, first beat in s): librosa if installed, else the autocorrelation of the onset strength."""
    try:
        import librosa
        bpm, beats = librosa.beat.beat_track(y=x, sr=sr, units="time")
        bpm = float(np.atleast_1d(bpm)[0])
        return round(bpm, 2), round(float(beats[0]) % (60 / bpm), 3) if len(beats) else 0.0
    except ImportError:
        pass
    hop = 128
    e = frames_db(x, hop)
    o = np.maximum(0, np.diff(e, prepend=e[0]))  # onset strength: energy rises
    o = np.convolve(o, [1, 2, 3, 2, 1], "same")  # a beat between two frames still makes one peak
    o = o - o.mean()
    ac = np.fft.irfft(np.abs(np.fft.rfft(o, 2 * len(o))) ** 2)[:len(o)]
    fps = sr / hop
    lags = np.arange(int(fps * 60 / 200), int(fps * 60 / 60) + 1)  # 60-200 bpm
    prior = np.exp(-0.5 * (np.log2(60 * fps / lags / 120) / 1.0) ** 2)  # mild pull to 120 bpm against octave errors
    k = lags[np.argmax(ac[lags] * prior)]
    m = max(1, min(8, int(len(o) / 2 / k)))  # the m-th peak, m beats away, gives the lag m times more precisely
    j = int(np.argmax(ac[m * k - m:m * k + m + 1])) + m * k - m
    a, b, c = ac[j - 1], ac[j], ac[j + 1]  # parabolic peak: a lag between frames
    lag = (j + (0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0)) / m
    idx = lambda ph: np.round(ph + lag * np.arange(int((len(o) - ph) / lag))).astype(int)
    phase = max(np.arange(int(lag)), key=lambda ph: o[idx(ph)].sum())
    return round(float(60 * fps / lag), 2), round(float(phase / fps), 3)


def beat_grid(bpm, start, length, duration):
    """Beat times over duration, the music (length s) looped from 0: its beats start again with every loop."""
    one = np.arange(start, length, 60 / bpm)
    return [round(k * length + b, 3) for k in range(int(duration // length) + 1) for b in one if k * length + b < duration]


def snap(times, grid, tol=TOL, max_gap=MAX_SHOT):
    """Sorted times, each moved to the nearest beat when within tol, unless that puts it out of order or leaves a gap
    to its neighbours longer than max_gap (or than the gap it had)."""
    out, g = list(times), np.asarray(grid, float)
    if not len(g):
        return out
    fits = lambda a, b, a0, b0: a <= b and b - a <= max(max_gap, b0 - a0)
    for i, t in enumerate(times):
        b = round(float(g[np.abs(g - t).argmin()]), 3)
        if abs(b - t) > tol:
            continue
        if (i == 0 or fits(out[i - 1], b, times[i - 1], t)) and \
                (i + 1 == len(times) or fits(b, times[i + 1], t, times[i + 1])):
            out[i] = b
    return out


# ---------------------------------------------------------------- ducking
def speech(voice, sr, hop=HOP):
    """Per frame: someone speaks (voice within 30 dB of its loud parts); pauses under 0.3 s count as speech."""
    e = frames_db(voice, hop)
    act = e > np.percentile(e, 95) - 30
    fill, k = int(0.3 * sr / hop), 0
    while k < len(act):
        if not act[k]:
            j = k
            while j < len(act) and not act[j]:
                j += 1
            if 0 < k and j < len(act) and j - k < fill:
                act[k:j] = True
            k = j
        else:
            k += 1
    return act


def duck(music, voice, sr, under=UNDER, gap=GAP, hop=HOP):
    """The music under under dB below each phrase of the voice (from 0.08 s before it), back to gap dB under the
    voice 0.12 s after it (the usual 0.4 s pause between two sentences lets it breathe). Levels are RMS: each
    phrase's, and the music's loud parts (90th percentile over 0.5 s)."""
    music = np.pad(music, (0, max(0, len(voice) - len(music))))[:len(voice)]
    act = speech(voice, sr, hop)
    ev = frames_db(voice, hop)
    n = len(act)
    sm = int(0.5 * sr / hop)
    em = 10 * np.log10(np.convolve(10 ** (frames_db(music, hop) / 10), np.ones(sm) / sm, "same") + 1e-12)
    m = float(np.percentile(em, 90))
    p = lambda x: 10 * np.log10(np.mean(10 ** (x / 10)) + 1e-12)  # mean power of frame levels, in dB
    v = p(ev[act]) if act.any() else -30.0
    pre, post = int(0.08 * sr / hop), int(0.12 * sr / hop)
    wide = act.copy()
    for k in np.flatnonzero(act):
        wide[max(0, k - pre):k + post + 1] = True
    tgt = np.full(n, v - gap - m)
    k = 0
    while k < n:  # each phrase at its own level: a soft one pulls the music lower
        if not wide[k]:
            k += 1
            continue
        j = k
        while j < n and wide[j]:
            j += 1
        tgt[k:j] = (p(ev[k:j][act[k:j]]) if act[k:j].any() else v) - under - m
        k = j
    w = max(1, int(0.06 * sr / hop))  # 60 ms ramps, centred: within the 0.08 s lead, speech is always fully ducked
    tgt = np.convolve(np.pad(tgt, w, mode="edge"), np.ones(w) / w, "same")[w:-w]
    g = np.interp(np.arange(len(music)), (np.arange(len(tgt)) + 0.5) * hop, tgt)
    return music * 10 ** (g / 20)


# ---------------------------------------------------------------- what a video's sounds are
def classify(attack, length, centroid, flatness):
    """Guessed type of a salient sound: attack and length in s, spectral centroid in Hz, flatness 0 (tone)-1 (noise)."""
    if attack >= 0.4:
        return "riser"
    if length <= 0.3:
        return "hit" if centroid < 1200 else "pop" if centroid > 3000 else "coup"
    if length <= 1.0:
        return "whoosh" if flatness > 0.3 else "ding"
    return "foule_ooh" if flatness > 0.3 else "trombone"


def analyse(path, sr=22050, hop=HOP):
    """Salient sounds of a local video or audio file: [{"t", "type", "duree", "fort"}], at most one per 0.25 s.
    A sound is salient 9 dB over the level around it (median of 1.5 s)."""
    x = read(path, sr)
    e = frames_db(x, hop)
    if len(e) < 3:
        return []
    fps = sr / hop
    e = np.convolve(e, np.ones(3) / 3, "same")
    half = int(0.75 * fps)
    pad = np.pad(e, half, mode="edge")
    floor = np.median(np.lib.stride_tricks.sliding_window_view(pad, 2 * half + 1), axis=1)[:len(e)]
    over = e - floor
    out, last = [], -1e9
    for k in range(1, len(e) - 1):
        if over[k] < 9 or e[k] < e[k - 1] or e[k] < e[k + 1] or (k - last) / fps < 0.25:
            continue
        a = k
        while a > 0 and e[a - 1] > floor[k] + 3 and e[a - 1] < e[a] + 1:
            a -= 1
        b = k
        while b + 1 < len(e) and e[b + 1] > floor[k] + 3 and (b - k) / fps < 3:
            b += 1
        seg = x[a * hop:(b + 1) * hop]
        win = seg[:4096] * np.hanning(min(4096, len(seg)))
        sp = np.abs(np.fft.rfft(win)) ** 2 + 1e-12  # power spectrum
        f = np.fft.rfftfreq(len(win), 1 / sr)
        cen = float((f * sp).sum() / sp.sum())
        flat = float(np.exp(np.mean(np.log(sp))) / np.mean(sp))
        typ = classify((k - a) / fps, (b - a + 1) / fps, cen, flat)
        out.append(dict(t=round(a / fps, 3), type=typ, duree=round((b - a + 1) / fps, 2), fort=round(float(over[k]), 1)))
        last = k
    return out


# ---------------------------------------------------------------- sons.json -> sounds of the film
def licence(key):
    return TYPES["_licences"].get(key, key)


def pick(typ, n, project, cache):
    """n-th free sound of type typ, in project/assets/sons (local bank) or project/assets (OpenFilm library):
    (file relative to the project, its name, its licence), or None."""
    if typ not in TYPES or typ.startswith("_"):
        raise ValueError("type de son inconnu : %s (connus : %s)" % (typ, ", ".join(k for k in TYPES if k[0] != "_")))
    t = TYPES[typ]
    local = [f for f in t["local"] if os.path.exists(os.path.join(SFX_DIR, f))]
    if local:
        f = local[n % len(local)]
        os.makedirs(os.path.join(project, "assets", "sons"), exist_ok=True)
        shutil.copyfile(os.path.join(SFX_DIR, f), os.path.join(project, "assets", "sons", f))
        return posixpath.join("assets", "sons", f), f, licence(t["licence"])
    import style_ref2 as R
    got = R.library(t["bibliotheque"], "sfx", project, cache, n % 3)
    return (got[0], "%s (%s)" % (got[1], got[2]), licence("openfilm")) if got else None


def soundtrack(project, events, duration, ref=None, music=None, prompt=None, under=UNDER, loop=False):
    """sons.json made if missing (events: (type, s, volume) from the plan) or read; ref: a local video whose salient
    sounds are added as free sounds of their guessed type; music: a music file, else prompt: OpenFilm's library;
    under: dB of music under the voice when sons.json does not say (a style's "musique"); loop: the music's end flows
    into its start (boucle.py) instead of fading out.
    Writes audio/musique.wav (looped, ducked), snaps the sounds to its beats, fills the missing files.
    Returns (placed sounds, music file or None, credits {file: (name, licence)}, beat grid)."""
    p = os.path.join(project, "sons.json")
    cfg = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {
        "musique": {}, "sons": [dict(t=round(t, 3), type=k, volume=v, origine="plan") for k, t, v in events]}
    if ref:
        cfg["sons"] = [s for s in cfg["sons"] if s.get("origine") != "analyse"] + [
            dict(t=a["t"], type=a["type"], volume=0.6, origine="analyse") for a in analyse(ref)]
    cache, used, grid = {}, {}, []
    m = cfg.setdefault("musique", {})
    if music:
        os.makedirs(os.path.join(project, "assets", "sons"), exist_ok=True)
        shutil.copyfile(music, os.path.join(project, "assets", "sons", os.path.basename(music)))
        m.clear()
        m.update(fichier=posixpath.join("assets", "sons", os.path.basename(music)), nom=os.path.basename(music),
                 licence="fournie par toi : vérifie qu'elle est libre")
    elif not m.get("fichier") and prompt:
        import style_ref2 as R
        got = R.library(prompt, "music", project, cache)
        if got:
            m.update(fichier=got[0], nom="%s (%s)" % (got[1], got[2]), licence=licence("openfilm"))
    voix = os.path.join(project, "audio", "voix.wav")
    sr = wave.open(voix).getframerate()
    bed = None
    if m.get("fichier"):
        x = read(os.path.join(project, m["fichier"]), sr)
        if "bpm" not in m:
            m["bpm"], m["depart"] = tempo(x, sr)
        voice = read(voix, sr)
        n = len(voice)
        src = np.tile(x, n // max(1, len(x)) + 1)[:n]
        if loop:
            import boucle
            src = boucle.into_start(src, x, sr)
        bed = duck(src, voice, sr, m.setdefault("sous_voix_db", under))
        if loop:
            bed = boucle.level_to_start(bed, sr)
        else:
            f = int(min(1.0, n / sr / 4) * sr)  # fade out at the end
            bed[n - f:] *= np.linspace(1, 0, f)
        write(os.path.join(project, "audio", "musique.wav"), bed, sr)
        grid = beat_grid(m["bpm"], m["depart"], len(x) / sr, duration)
        used[m["fichier"]] = (m.get("nom", m["fichier"]), m.get("licence", "?"))
    cfg["sons"].sort(key=lambda s: s["t"])
    free = [s for s in cfg["sons"] if s.get("cale", True)]
    for s, t in zip(free, snap([s["t"] for s in free], grid)):
        s["t"] = t
    placed, last, count = [], -9.0, {}
    for s in cfg["sons"]:
        if s["t"] - last < 0.25 or s["t"] >= duration:  # never two hits on top of each other
            continue
        if not s.get("fichier"):
            got = pick(s["type"], count.get(s["type"], 0), project, cache)
            count[s["type"]] = count.get(s["type"], 0) + 1
            if not got:
                continue
            s["fichier"], s["source"], s["licence"] = got
        last = s["t"]
        placed.append(s)
        used[s["fichier"]] = (s.get("source", s["fichier"]), s.get("licence", "?"))
    json.dump(cfg, open(p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return placed, ("audio/musique.wav" if bed is not None else None), used, grid


def film_rows(placed, music, duration):
    """film.html rows: the sounds (title = their type) and the ducked music."""
    sfx = ['  <audio id="sfx_%02d" title="%s" src="%s#t=0,%.2f" at="%.3f" volume="%s"></audio>'
           % (k, s["type"], s["fichier"], s.get("duree", 1.2), s["t"], s.get("volume", 0.6))
           for k, s in enumerate(placed, 1)]
    mus = ['  <audio id="musique" title="musique, baissée sous la voix" src="%s#t=0,%.3f" at="0.000"></audio>'
           % (music, duration)] if music else []
    return sfx, mus


def voice_chain(path):
    """The voice track cleaned in place: rumble cut (high-pass), softer « s » (de-esser), light compression, presence."""
    tmp = path[:-4] + "_vc.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-af", VOICE, "-c:a", "pcm_s16le", tmp], check=True)
    os.replace(tmp, path)


def master_wav(src, dst):
    """src brought to -14 LUFS (±0.3) with true peaks under -1 dBTP: measured gain, then a limiter on the sound
    oversampled 4x (it catches the peaks between samples), measured again as delivered (stereo)."""
    from score import loudness as lufs_peak  # the score's measure (integrated LUFS, true peak)
    gain = LUFS - lufs_peak(src)[0]
    for _ in range(4):  # the limiter takes some loudness off: measure again and make up for it
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", "volume=%.2fdB,aresample=192000,alimiter=limit="
                        "%.4f:attack=1:release=50:level=false,aresample=48000" % (gain, CEIL), "-ac", "2",
                        "-c:a", "pcm_f32le", dst], check=True)
        miss = LUFS - lufs_peak(dst)[0]
        if abs(miss) < 0.3:
            break
        gain += miss


def mux(video, wav, dst):
    """dst: video's picture (copied) and wav as AAC."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", dst + ".tmp.mp4"], check=True)
    os.replace(dst + ".tmp.mp4", dst)


def master(mp4):
    """An export made elsewhere (OpenFilm) mastered like ours. Returns ((LUFS, dBTP) before, after)."""
    from score import loudness as lufs_peak
    before, wav = lufs_peak(mp4), mp4[:-4] + "_a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-vn", "-c:a", "pcm_f32le", wav], check=True)
    master_wav(wav, wav[:-4] + "_m.wav")
    mux(mp4, wav[:-4] + "_m.wav", mp4)
    os.remove(wav)
    os.remove(wav[:-4] + "_m.wav")
    return before, lufs_peak(mp4)


def export(project, video, duration, placed=(), music=None):
    """export.mp4: video's picture, and voice + background + music + sounds mixed, then mastered (master_wav).
    Returns ((LUFS, dBTP) of the raw mix, of export.mp4)."""
    from score import loudness as lufs_peak
    ins, parts = [], []
    tracks = [("audio/voix.wav", 0, 1, duration), ("audio/fond.wav", 0, 1, duration)]
    tracks += [(music, 0, 1, duration)] if music else []
    tracks += [(s["fichier"], s["t"], s.get("volume", 0.6), s.get("duree", 1.2)) for s in placed]
    for k, (f, t, v, ln) in enumerate(tracks):
        ins += ["-i", os.path.join(project, f)]
        parts.append("[%d:a]aformat=sample_rates=48000:channel_layouts=mono,atrim=0:%.3f,adelay=%d:all=1,volume=%s[a%d]"
                     % (k, ln, int(round(t * 1000)), v, k))
    fc = ";".join(parts) + ";%samix=inputs=%d:normalize=0:duration=longest,atrim=0:%.3f[out]" % (
        "".join("[a%d]" % k for k in range(len(tracks))), len(tracks), duration)
    mix, dst = os.path.join(project, "audio", "_mix.wav"), os.path.join(project, "export.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[out]", "-c:a", "pcm_f32le",
                    mix], check=True)
    before, out = lufs_peak(mix), mix[:-4] + "_l.wav"
    master_wav(mix, out)
    mux(video, out, dst)
    os.remove(mix)
    os.remove(out)
    return before, lufs_peak(dst)


if __name__ == "__main__":
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "analyse":
        print("%8s  %-10s %6s %6s" % ("moment", "type", "durée", "dB"))
        for a in analyse(path):
            print("%8.2f  %-10s %6.2f %6.1f" % (a["t"], a["type"], a["duree"], a["fort"]))
    elif cmd == "tempo":
        print("%.2f bpm, premier temps à %.3f s" % tempo(read(path, 22050), 22050))
    else:
        print("%.1f LUFS" % loudness(path))
