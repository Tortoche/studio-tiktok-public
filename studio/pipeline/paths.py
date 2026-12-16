"""Where the studio keeps what is not in the repo, the same on every computer (studio/app/paths.mjs mirrors this).

    STUDIO_DATA      the studio's data folder: %LOCALAPPDATA%\\StudioTikTok on Windows, ~/.local/share/studio-tiktok
                     elsewhere, unless the Connexions page chose another one (reglages.env at that default place)
    TOWN_STORY_DIR   Town Story Engine (and its keys.env): <data>/town-story-engine
    STUDIO_ASSETS    the free CC0 asset banks: <data>/assets-libres
    STUDIO_PROJECTS  the videos: <repo>/projets

StudioTikTok-Setup.exe writes the chosen data folder in <repo>/dossier-donnees.txt: it replaces the default one,
and the videos go to <data>/projets.

A computer set up before these existed keeps its engine and banks in ~/Documents: they are used where they are.
Importing this module also puts the folders in the environment, so the engine's own processes find the same ones.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOME = os.path.expanduser("~")


def _marker():
    """The data folder chosen by StudioTikTok-Setup.exe, written beside the app (nothing in a git checkout)."""
    try:
        with open(os.path.join(REPO, "dossier-donnees.txt"), encoding="utf-8-sig") as f:
            return f.read().strip() or None
    except OSError:
        return None


def _data():
    if os.environ.get("STUDIO_DATA"):
        return os.environ["STUDIO_DATA"]
    if sys.platform == "win32":
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local"), "StudioTikTok")
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"), "studio-tiktok")
    global OWN
    OWN = bool(CHOSEN) and os.path.normcase(os.path.abspath(CHOSEN)) != os.path.normcase(base)
    base = CHOSEN or base
    settings = os.path.join(base, "reglages.env")
    if os.path.exists(settings):
        with open(settings, encoding="utf-8") as f:
            for line in f:
                name, _, value = line.partition("=")
                if name.strip() == "STUDIO_DATA" and value.strip():
                    return value.strip().strip("\"'")
    return base


def _place(env, name):
    if os.environ.get(env):
        return os.environ[env]
    here, old = os.path.join(DATA, name), os.path.join(HOME, "Documents", name)
    return old if not OWN and not os.path.isdir(here) and os.path.isdir(old) else here


CHOSEN, OWN = _marker(), False  # OWN: a folder of its own, never the old ones in Documents
DATA = _data()
TS = _place("TOWN_STORY_DIR", "town-story-engine")
ASSETS = _place("STUDIO_ASSETS", "assets-libres")
# installed by the exe: the videos live with the data, so uninstalling the app leaves them
PROJECTS = os.environ.get("STUDIO_PROJECTS") or os.path.join(DATA if CHOSEN else REPO, "projets")
KEYS = os.path.join(TS, "keys.env")
os.environ.update(TOWN_STORY_DIR=TS, STUDIO_ASSETS=ASSETS)
_rhubarb = os.path.join(DATA, "outils", "Rhubarb-Lip-Sync-1.14.0-Windows", "rhubarb.exe")
if os.path.exists(_rhubarb):
    os.environ.setdefault("RHUBARB", _rhubarb)

if __name__ == "__main__":
    for k in ("DATA", "TS", "ASSETS", "PROJECTS", "KEYS"):
        print(f"{k:9} {globals()[k]}")
