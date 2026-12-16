"""Perfect loop: the last LENGTH seconds of a video flow into its first frame and first sound, so a rewatch has no seam.

- picture: the end dissolves into the export's own first frame (the staging asks for a last shot framed like the
  first one, so the dissolve is a match cut);
- music: its end crossfades into the end of the music file, which leads into its start (a loop file);
- background: its end crossfades into its own first samples played backwards, so the last sample meets the first;
- sound(): the final mix's two edges brought within LOOP_DB (the voice starts loud and ends in silence);
- measure(): the last frame against the first, and the sound level jump at the seam (score.py, criterion « raccord »).
"""
import json
import os
import subprocess

import numpy as np

LENGTH = 0.6  # seconds of the end that flow into the start
EDGE = 0.1  # seconds compared on each side of the seam
LOOP_DB = 8.0  # largest sound level jump accepted at the seam


def _fade(n):
    k = np.linspace(0, np.pi / 2, n)
    return np.cos(k), np.sin(k)


def seam(x, sr, length=LENGTH):
    """x whose end crossfades (equal power) into its own start played backwards: the last sample is x[0]."""
    n = min(int(length * sr), len(x) // 2)
    if n < 2:
        return x
    out, (a, b) = x.copy(), _fade(n)
    out[-n:] = x[-n:] * a + x[:n][::-1] * b
    return out


def into_start(src, loop, sr, length=LENGTH):
    """A tiled loop (src) whose end crossfades into the loop file's own end, which runs on into src[0]."""
    n = min(int(length * sr), len(src) // 2, len(loop))
    if n < 2:
        return src
    out, (a, b) = src.copy(), _fade(n)
    out[-n:] = src[-n:] * a + loop[-n:] * b
    return out


def level_to_start(x, sr, length=LENGTH):
    """The end's level brought, over the last `length` s, to the start's (the music is not ducked the same way at
    the start, under the first words, and at the end)."""
    n, e = min(int(length * sr), len(x) // 2), max(1, int(EDGE * sr))
    rms = lambda y: float(np.sqrt(np.mean(y * y))) + 1e-9
    g = min(4.0, max(0.25, rms(x[:e]) / rms(x[-e:])))
    out = x.copy()
    out[-n:] *= np.linspace(1, g, n)
    return out


def _db(y):
    return 20 * np.log10(float(np.sqrt(np.mean(y * y))) + 1e-6)


def join_levels(x, sr, target=LOOP_DB - 2, length=LENGTH):
    """x (mono or samples x channels) with an end/start level jump of at most target dB (margin for AAC): the quieter
    edge is raised over `length` s (12 dB at most, not to blow up silence), the louder one lowered by the rest."""
    e, n = int(EDGE * sr), min(int(length * sr), len(x) // 2)
    if n <= e:
        return x
    d = _db(x[:e]) - _db(x[-e:])  # > 0: the end is the quieter edge
    excess = abs(d) - target
    if excess <= 0:
        return x
    up = min(excess, 12.0)
    start, end = (-(excess - up), up) if d > 0 else (up, -(excess - up))
    ramp = np.concatenate([np.zeros(n - e), np.ones(e)])  # 0 inside, 1 over the measured edge
    ramp[:n - e] = np.linspace(0, 1, n - e)
    g = np.ones(len(x))
    g[-n:] = 10 ** (end * ramp / 20)
    g[:n] = 10 ** (start * ramp[::-1] / 20)
    return np.clip(x * g.reshape((-1,) + (1,) * (x.ndim - 1)), -0.89, 0.89)


def sound(mp4):
    """mp4's sound joined end to start (join_levels), picture copied; untouched when already within the threshold."""
    import audio
    if measure(mp4)[1] <= LOOP_DB - 2:
        return
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", mp4, "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = join_levels(np.frombuffer(raw, np.float32).reshape(-1, 2), 48000)
    wav = mp4[:-4] + "_raccord.wav"  # stereo: audio.write is mono
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "-", "-c:a",
                    "pcm_f32le", wav], input=x.astype(np.float32).tobytes(), check=True)
    audio.mux(mp4, wav, mp4)
    os.remove(wav)


def probe(mp4):
    """(fps, duration of the picture in s) by ffprobe."""
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=r_frame_rate,duration", "-of", "json", mp4],
                                  capture_output=True, text=True, check=True).stdout)["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return float(a) / float(b), float(s["duration"])


def video(mp4, length=LENGTH):
    """mp4's picture: its last `length` s dissolve into its own first frame (re-encoded H.264 High), sound copied."""
    fps, dur = probe(mp4)
    first, tmp = mp4[:-4] + "_premiere.png", mp4[:-4] + "_boucle.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-frames:v", "1", first], check=True)
    fc = ("[0:v]format=yuv420p[a];[1:v]format=yuv420p[b];"
          "[a][b]blend=all_expr='A+(B-A)*clip((T-%.3f)/%.3f\\,0\\,1)':shortest=1[v]" % (dur - length, length))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-loop", "1", "-framerate", "%g" % fps, "-i", first,
                    "-filter_complex", fc, "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-profile:v", "high",
                    "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "%g" % fps, "-c:a", "copy",
                    "-movflags", "+faststart", tmp], check=True)
    os.replace(tmp, mp4)
    os.remove(first)


def _gray(args):
    raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-vf", "scale=54:96,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 54 * 96).astype(np.float32)


def measure(mp4):
    """(similarity of the last frame to the first, 0 to 1; jump of the sound level at the seam in dB, last EDGE s
    against the first EDGE s)."""
    import audio
    first, last = _gray(["-i", mp4, "-frames:v", "1"])[0], _gray(["-sseof", "-0.5", "-i", mp4])[-1]
    x = audio.read(mp4, 48000)
    e = int(EDGE * 48000)
    return 1 - float(np.mean(np.abs(first - last))) / 255, abs(_db(x[-e:]) - _db(x[:e])) if len(x) > 2 * e else 0.0
