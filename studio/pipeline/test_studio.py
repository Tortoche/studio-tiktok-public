"""Self-check of the pure parts of studio.py:  python studio/pipeline/test_studio.py"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import studio as S  # noqa: E402

seg = lambda place: ("b", 0, 1, place, None)
assert S.scenes_of([seg("school"), seg("school"), seg("hall"), seg("school")]) == \
    [("school", [0, 1]), ("hall", [2]), ("school", [3])]
assert S.scenes_of([]) == []

v = S.vtt(["Dans", "cette", "ville,", "«", "BOUM"], [[0, .3], [.3, .5], [.5, .9], [.9, .9], [.9, 1.2]], 1.5)
cues = [l for l in v.splitlines() if "-->" in l]
assert v.startswith("WEBVTT") and len(cues) == 4, cues          # the lone « is dropped
assert cues[0].startswith("00:00:00.000 --> 00:00:00.300") and cues[-1].startswith("00:00:00.900 --> 00:00:01.500")
assert "\nville\n" in v and "\nboum\n" in v

h = S.film_html("t", [(1, "school", 0.0, 2.5), (2, "hall", 2.5, 1.25)], 3.75)
assert 'src="clips/scene_02.mp4#t=0,1.250" at="2.500"' in h and "audio/voix.wav#t=0,3.750" in h
assert '<meta name="viewport" content="width=1080, height=1920">' in h
assert S.rhythm_problems([1.9, 2.4, 1.3]) == []
assert len(S.rhythm_problems([2.1, 2.6])) == 2   # first cut too late + one shot too long
assert S.rhythm_problems([1.9, 1.2], mx=1.5, first=1.0) and not S.rhythm_problems([0.9, 1.2], mx=1.5, first=1.0)
assert S.style_notes(None) == (1.3, 2.5, 2.0, "")                       # the house rhythm without a style
assert S.style_notes(dict(S.R.REF2, accroche={"modele": "question", "mots": 7}))[3].startswith("Accroche sur le modèle")
import argparse  # noqa: E402
assert S.style_arg("ref2") == "ref2" and S.style_arg("cartoon") == "cartoon"
for bad in ("perso:absent", "autre"):
    try:
        S.style_arg(bad)
        raise AssertionError(bad)
    except argparse.ArgumentTypeError:
        pass
assert (S.jobs_for(16, "normal"), S.jobs_for(16, "haute"), S.jobs_for(8, "normal"), S.jobs_for(8, "haute")) == (4, 4, 3, 2)
assert S.jobs_for(4, "haute") == 1 and S.jobs_for(0, "normal") == 3            # unknown card: the old default
a = type("A", (), dict(qualite="brouillon", jobs="2"))()
assert S.final(a) == ["--res", "1080x1920", "--samples", "8", "--quality", "preview", "--jobs", "2"]
assert os.environ["STUDIO_QUALITE"] == "brouillon" and os.path.exists(os.environ["STUDIO_QUALITY_SCRIPT"])

import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:  # add_episode keeps episodes in order, inside their section
    S.PROJECTS, S.CLIPS = tmp, tmp
    os.makedirs(os.path.join(tmp, "series", "s"))
    os.makedirs(os.path.join(tmp, "e2"))
    open(os.path.join(tmp, "e2", "script.txt"), "w", encoding="utf-8").write("Phrase un. Phrase deux ! Trois.")
    ctx = os.path.join(tmp, "series", "s", "contexte.md")
    open(ctx, "w", encoding="utf-8").write("# S\n\n## Épisodes\n1. e1 : avant.\n\n## Où on en est\nici\n")
    S.add_episode("s", "e2")
    t = open(ctx, encoding="utf-8").read()
    assert "1. e1 : avant.\n2. e2 : Phrase un. Phrase deux !\n\n## Où on en est" in t, t

before = {"beats": [{"t": 0}, {"t": 1}, {"t": 2}]}  # a retouch never changes beats outside its scene
after, back = S.keep_other_beats(before, {"beats": [{"t": 9}, {"t": 8}, {"t": 2}]}, {1})
assert after["beats"] == [{"t": 0}, {"t": 8}, {"t": 2}] and back == [0], (after, back)

# style référence 2
R = S.R
z = R.punch_zooms([24, 60, 72], 24)            # 1 s kept; 2.5 s -> 2 parts; 3 s -> 3 parts
assert z[:24] == [1.0] * 24 and z[24:54] == [1.0] * 30 and z[54:84] == [R.ZOOM] * 30, z
assert [round(v, 2) for v in R.visible_shots([24, 60, 72], 24)] == [1.0, 1.25, 1.25, 1.0, 1.0, 1.0]
assert max(R.visible_shots([30, 45, 100, 36], 24)) <= 1.5
assert R.shift("w3", 0.4) == "w3+0.40" and R.shift("w3-0.2", 0.5) == "w3+0.30" and R.shift(1, 0.5) == 1.5
p = R.prepare({"style": "ref2", "beats": [{"text": "a b", "presets": [{"who": "jax", "preset": "panique", "at": "w1"}]},
                                          {"text": "c", "look": "night"}]})
assert [d["do"] for d in p["beats"][0]["do"]] == ["shock", "pose"] and p["beats"][0]["do"][1]["at"] == "w1+0.40"
assert "presets" not in p["beats"][0] and p["beats"][0]["do"][1]["who"] == "jax" and p["beats"][0]["look"]["sun"]["color"] == "#ffc27a"
assert p["beats"][1]["look"] == "night"           # a beat's own look stays
assert "look" not in R.prepare({"beats": [{"text": "a"}]})["beats"][0]   # house style: untouched
plan = {"beats": [{"text": "Il ment, boum."}, {"text": "Je jure !", "speaker": "jax"}]}
times = [[0, .3], [.3, .6], [.6, 1], [1.2, 1.5], [1.5, 2], [2, 2.2]]
assert R.beat_spans(plan, times, 2.5) == [(0, 1.2), (1.2, 2.5)]
v = R.vtt_phrases(["Il", "ment,", "boum.", "Je", "jure", "!"], [[0, .3], [.3, .6], [.6, 1], [1.2, 1.5], [1.5, 2], [2, 2.2]],
                  2.5, ["narrateur"] * 3 + ["jax"] * 3)
assert v.count("-->") == 3 and "<c.qui>NARRATEUR</c>\nIl ment," in v and "<c.qui>JAX</c>\nJe jure !" in v, v
assert R.at_seconds("w1+0.1", 3, times, 1.2) == 1.6 and R.at_seconds(0.5, 3, times, 1.2) == 1.7
h = S.film_html("t", [(1, "school", 0.0, 2.5)], 2.5, ['  <iframe id="hud_01"></iframe>'], ['  <audio id="sfx_01"></audio>'])
assert h.index('id="sous-titres"') < h.index('id="interface"') < h.index('id="scenes"') < h.index('id="bruitages"')
assert 'id="musique"' not in h
assert p["beats"][0]["look"]["window_sun"] is True   # indoor sets open their windows in ref2
cr = R.credits({"x/1": "Whoosh"}, ["polyhaven/hdri/a.hdr", "inconnu.glb"],
               {"polyhaven/hdri/a.hdr": {"source": "Poly Haven", "author": "Poly Haven", "licence": "CC0 1.0", "url": "u"}})
assert "- Whoosh (`x/1`) : CC0" in cr and "Poly Haven, Poly Haven, licence CC0 1.0 (u)" in cr and "licence inconnue" in cr, cr
assert "Crédits images" not in R.credits({}, [])
with tempfile.TemporaryDirectory() as td:
    for i, keys in ((0, ["a"]), (3, ["b", "a"])):
        os.makedirs(os.path.join(td, "segs", str(i), "frames"))
        json.dump(keys, open(os.path.join(td, "segs", str(i), "frames", "assets_used.json"), "w"))
    assert R.assets_used(td) == ["a", "b"]

# style Cartoon 3D: the warm look, the look script for the renderer, a face drawn for every expression
with tempfile.TemporaryDirectory() as td:
    json.dump({"style": "cartoon", "beats": [{"text": "a"}]}, open(os.path.join(td, "plan.json"), "w"))
    S.prepare_plan(td)
    assert json.load(open(os.path.join(td, "plan.json")))["beats"][0]["look"]["window_sun"] is True
    assert os.environ["STUDIO_LOOK_SCRIPT"] == S.CARTOON and os.path.exists(S.CARTOON)
    json.dump({"beats": [{"text": "a"}]}, open(os.path.join(td, "plan.json"), "w"))
    S.prepare_plan(td)
    assert "STUDIO_LOOK_SCRIPT" not in os.environ                  # house style: the engine renders as before
sys.path.insert(0, os.path.join(S.REPO, "studio", "look"))
import faces as F  # noqa: E402
assert set(F.FACE_OF.values()) == set(F.EXPRESSIONS)
assert all(os.path.exists(os.path.join(F.OUT, e + ".png")) for e in F.EXPRESSIONS)

# dialogue: one voice per speaker
import dialogue as D
L = D.parse("Dans cette ville, personne ne ment. LÉO : J'ai fini ! MAMAN : Léo... NARRATEUR : Et là. LA DIRECTRICE : Au bureau.")
assert [w for w, _ in L] == ["narrateur", "léo", "maman", "narrateur", "la directrice"], L
assert D.parse("Juste un narrateur : rien d'autre.") == [["narrateur", "Juste un narrateur : rien d'autre."]]
V = D.plan_voices(L, {"leo": "red", "directrice": "principal"},
                  {"red": {"provider": "elevenlabs", "voice": "X"}, "principal": {"provider": "edge", "voice": "fr-FR-DeniseNeural"}},
                  True, "fr-FR-RemyMultilingualNeural")
assert V["léo"] == {"provider": "elevenlabs", "voice": "X"} and V["la directrice"]["voice"] == "fr-FR-DeniseNeural"
assert V["narrateur"]["voice"] == "fr-FR-RemyMultilingualNeural" and V["maman"]["provider"] == "edge"
assert len({v["voice"] for v in V.values()}) == 4                       # everyone sounds different
assert D.plan_voices(L, {"leo": "red"}, {"red": {"provider": "elevenlabs", "voice": "X"}}, False, "R")["léo"]["provider"] == "edge"
assert D.word_speakers(L, 14)[6:10] == ["léo", "léo", "léo", "maman"]
assert len(D.word_speakers(L, 10)) == 10


# références : repères retirés du texte dit, rangés avec le mot où ils tombent ; recherche libre contre un faux serveur
import http.server  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
RF = S.RF
clean, marks = RF.extract("Dans cette ville. [musique: Nova Lune – Ciel d'acier, 0:42] LÉO : Tout le monde\n"
                          "[son: vine boom] danse ! [perso-ref: veste argentée] Fin.")
assert clean == "Dans cette ville. LÉO : Tout le monde\ndanse ! Fin.", clean
assert [(m["kind"], m["word"], m["start"]) for m in marks] == [("musique", 3, 42), ("son", 6, 0.0), ("perso-ref", 8, 0.0)]  # "!" is a word, as in the captions
assert marks[0]["what"] == "Nova Lune – Ciel d'acier"
assert RF.publish_notes(marks) == ["Ajoute le son officiel « Ciel d'acier » dans TikTok (à partir de 0:42) au moment de publier."]
lib = [{"file": "a.mp3", "name": "Vine boom", "tags": []}, {"file": "b.png", "name": "vine boom", "tags": []}]
assert RF.match(marks[1], lib)["file"] == "a.mp3" and RF.match(dict(kind="image", what="pochette"), lib) is None


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        host = "http://127.0.0.1:%d" % self.server.server_port
        if self.path.startswith("/commons?"):
            meta = lambda lic, cat: {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a>Ana</a>"},
                                     "Categories": {"value": cat}}
            body = {"query": {"pages": {
                "1": {"index": 1, "imageinfo": [{"thumburl": host + "/f/p.png", "descriptionurl": "d1",
                                                 "extmetadata": meta("CC BY-SA 4.0", "1990 births|Singers")}]},
                "2": {"index": 2, "imageinfo": [{"thumburl": host + "/f/n.png", "extmetadata": meta("Fair use", "")}]},
                "3": {"index": 3, "imageinfo": [{"thumburl": host + "/f/ok.png", "descriptionurl": "d3",
                                                 "extmetadata": meta("CC0", "Album covers")}]}}}}
        elif self.path.startswith("/freesound/search/text/?"):
            body = {"results": [{"license": "http://creativecommons.org/licenses/by-nc/4.0/", "previews": {"preview-hq-mp3": "x"}},
                                {"license": "http://creativecommons.org/publicdomain/zero/1.0/", "username": "bob", "url": "u",
                                 "previews": {"preview-hq-mp3": host + "/f/s.mp3"}}]}
        else:
            body = None
        data = json.dumps(body).encode() if body is not None else self.path.encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)


srv = http.server.HTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % srv.server_port
RF.COMMONS, RF.FREESOUND = base + "/commons", base + "/freesound"
with tempfile.TemporaryDirectory() as tmp:
    RF.LIB, RF.INDEX = tmp, os.path.join(tmp, "index.json")
    clip = os.path.join(tmp, "clip")
    os.makedirs(clip)
    open(os.path.join(clip, "script.txt"), "w", encoding="utf-8").write(
        "Un. [image: pochette Nova Lune] Deux. [son: vine boom] Trois. [musique: Nova Lune – Ciel] Quatre.")
    RF.apply_to_clip(clip)
    assert open(os.path.join(clip, "script.txt"), encoding="utf-8").read() == "Un. Deux. Trois. Quatre.\n"
    got = {m["kind"]: m for m in RF.auto_search(clip, "k")}
    assert got["image"]["status"] == "ok" and got["image"]["license"] == "CC0", got   # a person's photo, fair use: skipped
    assert got["son"]["license"] == "CC0" and got["son"]["credit"] == "bob", got       # NC: skipped
    assert got["musique"]["status"] == "à ajouter"                                     # a song is never searched
    assert open(os.path.join(tmp, got["image"]["file"]), "rb").read() == b"/f/ok.png"
srv.shutdown()

# inspiration : 3 plans de couleur d'1 s avec un son -> 2 coupes, plan médian 1 s
import inspiration as INS  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    src = os.path.join(tmp, "source.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *sum((["-f", "lavfi", "-i", "color=%s:s=160x284:d=1:r=24" % c]
                                                        for c in ("red", "blue", "white")), []),
                    "-f", "lavfi", "-i", "sine=f=440:d=3", "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]",
                    "-map", "[v]", "-map", "3", "-shortest", "-pix_fmt", "yuv420p", src], check=True)
    f = INS.make(tmp)
    assert f["kind"] == "vidéo" and f["cuts"] == 2 and abs(f["median_shot"] - 1) < 0.1 and abs(f["first_cut"] - 1) < 0.1, f
    assert f["saturation"] > 0 and -40 < f["mean_volume"] < 0, f
    assert "2 coupes" in open(os.path.join(tmp, "fiche.txt"), encoding="utf-8").read()
print("ok")

# hook A/B: the retention rules rank a good opening first and punish an intro
import hooks  # noqa: E402
assert hooks.score("Dans cette ville, chaque fois que quelqu'un ment, il tombe par terre.")["score"] >= 80
assert hooks.score("Salut tout le monde, aujourd'hui je vais vous raconter une histoire.")["score"] < 30
print("ok hooks")
