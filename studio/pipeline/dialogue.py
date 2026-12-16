"""Scripts written as dialogue: "LÉO : Je n'ai rien fait." lines, the narrator elsewhere. One voice per speaker.

The script Claude writes keeps its speakers as uppercase names before " : ". Town Story's `new` flattens it to one line,
so speakers are found inline. Then:
  - script.txt becomes the plain text (what the captions show and the aligner follows),
  - dialogue.json keeps [[speaker, text], ...] and the plan skeleton gets one beat per sentence with its speaker,
  - the voice is made line by line, each with its speaker's voice (projets/voix.json, chosen on the Personnages page;
    free French voices otherwise), joined into audio/vo_raw.wav for vo_prep as before.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata

NARRATOR = "narrateur"
# free French voices (Microsoft Edge), given in order to speakers who have none chosen
FREE = ["fr-FR-HenriNeural", "fr-FR-DeniseNeural", "fr-FR-EloiseNeural", "fr-FR-VivienneMultilingualNeural",
        "fr-CA-AntoineNeural", "fr-CA-SylvieNeural", "fr-BE-GerardNeural", "fr-CH-ArianeNeural", "fr-CA-JeanNeural",
        "fr-BE-CharlineNeural"]
GAP = 0.18  # silence between two lines (s); vo_prep trims long pauses anyway

# an uppercase name (1-3 words) then " : ", at the start or after a sentence end
SPEAKER = re.compile(r"(?:^|(?<=[.!?…»\"]\s))([A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸ][A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸ'’\-]*(?: [A-ZÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸ'’\-]+){0,2})\s?:\s")


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    return re.sub(r"[^a-z0-9]+", "_", "".join(c for c in s if unicodedata.category(c) != "Mn").lower()).strip("_")


def parse(text):
    """[[speaker, text], ...]: text before any name is the narrator's; a name holds until the next one."""
    text = re.sub(r"\s+", " ", text).strip()
    out, who, at = [], NARRATOR, 0
    for m in SPEAKER.finditer(text):
        if text[at:m.start()].strip():
            out.append([who, text[at:m.start()].strip()])
        who, at = m.group(1).strip().lower(), m.end()  # as written (its pill shows it in capitals)
    if text[at:].strip():
        out.append([who, text[at:].strip()])
    return out


def speakers(lines):
    return sorted({w for w, _ in lines})


def sentences(t):
    return [s.strip() for s in re.findall(r"[^.!?…]+[.!?…»\"]*", t) if s.strip()]


def apply_to_clip(clip):
    """After `make_video.py new`: plain script.txt, dialogue.json, plan skeleton with each beat's speaker.
    Returns the lines, or None when the script has no named speaker (nothing changes then)."""
    sp = os.path.join(clip, "script.txt")
    lines = parse(open(sp, encoding="utf-8").read())
    if speakers(lines) == [NARRATOR]:
        return None
    open(sp, "w", encoding="utf-8").write(" ".join(t for _, t in lines))
    json.dump(lines, open(os.path.join(clip, "dialogue.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    pp = os.path.join(clip, "plan.json")
    plan = json.load(open(pp, encoding="utf-8")) if os.path.exists(pp) else dict(cast={})
    plan["beats"] = [dict(text=s, speaker=w, set="baseplate", place={}, do=[]) for w, t in lines for s in sentences(t)]
    json.dump(plan, open(pp, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return lines


def load(clip):
    p = os.path.join(clip, "dialogue.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def keys_of(who):
    """The names a speaker may be filed under: "La directrice" -> la_directrice, directrice."""
    k = norm(who)
    return [k, re.sub(r"^(le|la|les|l)_", "", k)]


def voice_for(who, cast, chosen, free_left, narrator_voice):
    """The voice of a speaker: chosen for its avatar (cast maps the script's names to avatars) or its name, else free."""
    if who == NARRATOR:
        return chosen.get(NARRATOR) or dict(provider="edge", voice=narrator_voice)
    cast = {norm(k): v for k, v in cast.items()}
    for k in keys_of(who):
        v = chosen.get(cast.get(k, "")) or chosen.get(k)
        if v:
            return v
    return dict(provider="edge", voice=free_left.pop(0) if free_left else FREE[0])


def plan_voices(lines, cast, chosen, has_eleven, narrator_voice):
    """{speaker: {provider, voice}}; an ElevenLabs voice without a key falls back to a free one."""
    free_left = [v for v in FREE if v not in {c.get("voice") for c in chosen.values()}]
    out = {}
    for who in dict.fromkeys(w for w, _ in lines):
        v = voice_for(who, cast, chosen, free_left, narrator_voice)
        if v.get("provider") == "elevenlabs" and not has_eleven:
            v = dict(provider="edge", voice=free_left.pop(0) if free_left else FREE[0])
        out[who] = dict(provider=v.get("provider", "edge"), voice=v["voice"])
    return out


def word_speakers(lines, n):
    """Who says each of the n aligned words (counted per line; scaled when the aligner split words differently)."""
    per = [(w, len(t.split())) for w, t in lines]
    total = sum(c for _, c in per) or 1
    out = []
    for w, c in per:
        out += [w] * c
    if len(out) == n:
        return out
    return [out[min(len(out) - 1, int(i * total / max(n, 1)))] for i in range(n)]


SYNTH = r"""
import json, os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "audio_tools"))
import make_voice as MV
job = json.load(open(sys.argv[1], encoding="utf-8"))
for i, (p, v, text, out) in enumerate(job):
    os.makedirs(out, exist_ok=True)
    print("ligne", i + 1, p, v, flush=True)
    MV.PROVIDERS[p](text, v, 1.1, out)
"""


def make_voice(clip, lines, voices, py, ts):
    """Each line with its speaker's voice, joined with short gaps into audio/vo_raw.wav."""
    tmp = tempfile.mkdtemp(prefix="dialogue_")
    job = [[voices[w]["provider"], voices[w]["voice"], t, os.path.join(tmp, "%03d" % i)] for i, (w, t) in enumerate(lines)]
    jp = os.path.join(tmp, "job.json")
    json.dump(job, open(jp, "w", encoding="utf-8"), ensure_ascii=False)
    subprocess.run([py, "-c", SYNTH, jp], cwd=ts, check=True)
    parts = []
    for _, _, _, d in job:
        raw = [f for f in os.listdir(d) if f.startswith("vo_raw.")][0]
        wav = os.path.join(d, "line.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(d, raw), "-af",
                        "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur=%g" % GAP,
                        "-ar", "48000", "-ac", "1", wav], check=True)
        parts.append(wav)
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w", encoding="utf-8").write("".join("file '%s'\n" % p.replace("\\", "/") for p in parts))
    out = os.path.join(clip, "audio", "vo_raw.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for old in ("vo_raw.mp3", "vo_raw.wav"):
        if os.path.exists(os.path.join(clip, "audio", old)):
            os.remove(os.path.join(clip, "audio", old))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out], check=True)
    json.dump(voices, open(os.path.join(clip, "audio", "voices.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return out


if __name__ == "__main__":  # python dialogue.py "<script>": show how it is read
    for w, t in parse(" ".join(sys.argv[1:])):
        print("%-12s %s" % (w, t))
