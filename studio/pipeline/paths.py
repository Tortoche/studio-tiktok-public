"""Where the studio keeps what is not in the repo, the same on every computer (studio/app/paths.mjs mirrors this).

    STUDIO_DATA      the studio's data folder: %LOCALAPPDATA%\\StudioTikTok on Windows, ~/.local/share/studio-tiktok
                     elsewhere, unless the Connexions page chose another one (reglages.env at that default place)
    TOWN_STORY_DIR   Town Story Engine (and its keys.env): <data>/town-story-engine
    STUDIO_ASSETS    the free CC0 asset banks: <data>/assets-libres
    STUDIO_PROJECTS  the videos: <repo>/projets

A computer set up before these existed keeps its engine and banks in ~/Documents: they are used where they are.
Importing this module also puts the folders in the environment, so the engine's own processes find the same ones.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOME = os.path.expanduser("~")


def _data():
    if os.environ.get("STUDIO_DATA"):
        return os.environ["STUDIO_DATA"]
    if sys.platform == "win32":
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local"), "StudioTikTok")
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"), "studio-tiktok")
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
    return old if not os.path.isdir(here) and os.path.isdir(old) else here


DATA = _data()
TS = _place("TOWN_STORY_DIR", "town-story-engine")
ASSETS = _place("STUDIO_ASSETS", "assets-libres")
PROJECTS = os.environ.get("STUDIO_PROJECTS") or os.path.join(REPO, "projets")
KEYS = os.path.join(TS, "keys.env")
os.environ.update(TOWN_STORY_DIR=TS, STUDIO_ASSETS=ASSETS)

if __name__ == "__main__":
    for k in ("DATA", "TS", "ASSETS", "PROJECTS", "KEYS"):
        print(f"{k:9} {globals()[k]}")
