"""Hook A/B: Claude proposes three opening lines for a story, each scored before anything is rendered, by the rules of
skills/retention (measured on the reference corpus): the rule of the world in the first sentence, visible action at
once, 2 to 4.5 s of voice, no intro, an open loop. The person picks one in a click; make --hook starts the script with it.

    python studio/pipeline/hooks.py "<story>"           prints {"hooks": [{"text", "score", "reasons"}...]}
    python studio/pipeline/hooks.py --score "<line>"    scores one line only (no Claude)
"""
import json
import re
import shutil
import subprocess
import sys
import unicodedata

WORDS_PER_S = 3.9
ACTION = ("tombe", "tomb", "explos", "court", "grandi", "retreci", "vole", "disparai", "crie", "brul", "fond", "gonfl",
          "flott", "saut", "cass", "tourne", "devien", "transform", "pouss", "envole", "meurt", "rapetiss", "brill")
RULE = ("chaque fois", "quand", "des que", "tout le monde", "personne", "jamais", "toujours", "si tu", "si quelqu", "interdit")
INTRO = ("salut", "bonjour", "coucou", "aujourd'hui je", "dans cette video", "abonne")


def _plain(s):
    return unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode()


def score(text):
    """0-100 and the reasons, by the retention rules. Pure: no network, no Claude."""
    t, low = text.strip(), _plain(text)
    words = len(re.findall(r"[\w'’-]+", t))
    secs = words / WORDS_PER_S
    pts, why = 0, []
    if low.startswith("dans cette ville"):
        pts += 25; why.append("+ commence par « Dans cette ville »")
    else:
        why.append("- ne commence pas par « Dans cette ville »")
    if any(r in low for r in RULE):
        pts += 20; why.append("+ pose une règle du monde")
    else:
        why.append("- pas de règle claire (chaque fois, personne, jamais…)")
    if any(a in low for a in ACTION):
        pts += 20; why.append("+ une action qu'on voit tout de suite")
    else:
        why.append("- rien qu'on voit bouger")
    if 2 <= secs <= 4.5:
        pts += 20; why.append("+ %.1f s de voix (2 à 4,5 s)" % secs)
    else:
        pts += 8 if secs < 6 else 0
        why.append("- %.1f s de voix (idéal 2 à 4,5 s)" % secs)
    if re.search(r"\d|un metre|mille|cent ", low):
        pts += 5; why.append("+ un chiffre concret")
    if t.endswith("?") or re.search(r"\b(mais|sauf)\b", low):
        pts += 10; why.append("+ une boucle ouverte (question, « mais », « sauf »)")
    if any(i in low for i in INTRO):
        pts -= 30; why.append("- une intro (salut, aujourd'hui…) fait partir")
    return {"text": t, "score": max(0, min(100, pts)), "reasons": why}


PROMPT = """Tu écris l'accroche (première phrase, dite en 2 à 4 secondes) d'une vidéo courte « Dans cette ville… »
pour TikTok, public 10-16 ans. Règles : commence par « Dans cette ville, », pose une règle absurde du monde, avec une
action qu'on voit tout de suite (quelqu'un tombe, explose, grandit…), 8 à 17 mots, pas d'intro.
Histoire : %s

Propose 3 accroches vraiment différentes (angle, image, chute). Réponds seulement en JSON : ["…", "…", "…"]"""


def propose(story):
    exe = shutil.which("claude") or "claude"
    r = subprocess.run([exe, "-p", PROMPT % story.strip()], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       encoding="utf-8", timeout=180)
    if r.returncode:
        raise SystemExit("Claude n'est pas connecté (page Connexions)." if "Not logged in" in r.stdout + r.stderr else
                         "Claude a échoué : " + r.stderr[-300:])
    m = re.search(r"\[.*\]", r.stdout, re.S)
    lines = json.loads(m.group(0)) if m else [l.strip("-• ").strip() for l in r.stdout.splitlines() if l.strip()][:3]
    return sorted((score(str(x)) for x in lines[:3] if str(x).strip()), key=lambda h: -h["score"])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--score":
        print(json.dumps(score(" ".join(sys.argv[2:])), ensure_ascii=False))
    else:
        print(json.dumps({"hooks": propose(sys.argv[1])}, ensure_ascii=False))
