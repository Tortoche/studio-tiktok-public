"""Install Town Story Engine (MIT, github.com/CocajolaOffical/town-story-engine) for the studio.

    python engine/setup.py          install, then say what is still missing
    python engine/setup.py --fix    also install what is missing (Blender, FFmpeg, Python packages; winget on Windows)

It is not copied into this repo (its assets are ~150 MB): it is cloned to TOWN_STORY_DIR
(see studio/pipeline/paths.py), given its own Python venv (.venv) with its requirements,
its studio patches applied (engine/patches), then its own setup_check.py says what is still missing (Blender 5.1+, FFmpeg).
"""
import os
import subprocess
import sys

URL = "https://github.com/CocajolaOffical/town-story-engine"
COMMIT = "709befbdfc002d8065014fffa1e86fe174f5b930"  # the engine version the studio and engine/patches were tested on
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "studio", "pipeline"))
from paths import TS as DIR  # noqa: E402  (the same folders on every computer)
import patching  # noqa: E402
PY = os.path.join(DIR, ".venv", "Scripts" if os.name == "nt" else "bin", "python")

# that version only, without its history; a download that stopped half way is taken up again
if not os.path.exists(os.path.join(DIR, "requirements.txt")):
    os.makedirs(DIR, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=DIR, check=True)
    subprocess.run(["git", "remote", "add", "origin", URL], cwd=DIR, capture_output=True)  # already there on a retry
    for cmd in (["fetch", "-q", "--depth", "1", "origin", COMMIT], ["checkout", "-q", "FETCH_HEAD"]):
        subprocess.run(["git"] + cmd, cwd=DIR, check=True)
if not os.path.exists(PY) and not os.path.exists(PY + ".exe"):
    subprocess.run([sys.executable, "-m", "venv", os.path.join(DIR, ".venv")], check=True)
# the studio's own changes to the engine (engine/patches/*.patch, in order); a patch already in it is skipped
done, failed = patching.applied(DIR), []
for name in patching.names():
    if name in done:
        continue
    r = subprocess.run(["git", "apply", "--whitespace=nowarn", os.path.join(patching.PATCHES, name)], cwd=DIR, capture_output=True, text=True)
    print(("patch appliqué : " if r.returncode == 0 else "patch NON appliqué (le moteur a changé ?) : ") + name)
    if r.returncode:
        print(r.stderr[-600:])
        failed.append(name)
subprocess.run([PY, "-m", "pip", "install", "-q", "-r", "requirements.txt"], cwd=DIR, check=True)
# yt-dlp: the studio's Inspiration fetches a pasted TikTok / Instagram / YouTube link with it (optional: a failure is fine)
if subprocess.run([PY, "-m", "pip", "install", "-q", "-U", "yt-dlp"], cwd=DIR).returncode:
    print("yt-dlp non installé : l'Inspiration marchera avec des fichiers déposés seulement")
# keys.env: the one private keys file (the studio's Connexions page fills it), never in a repo
KEYS = os.path.join(DIR, "keys.env")
if not os.path.exists(KEYS):
    with open(os.path.join(DIR, "keys.example.env"), encoding="utf-8") as f, open(KEYS, "w", encoding="utf-8") as out:
        out.write(f.read())
    print("keys.env créé (vide) :", KEYS)
subprocess.run([PY, "setup_check.py"] + (["--fix"] if "--fix" in sys.argv else []), cwd=DIR)
print("Town Story Engine ->", DIR)
if failed:  # non-zero: the installer must not announce a success
    sys.exit("Installation incomplète : correctif(s) du moteur non appliqué(s) : " + ", ".join(failed))
