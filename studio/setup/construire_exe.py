"""Builds dist/StudioTikTok-Setup.exe (pnpm exe). Needs Inno Setup 6: winget install -e --id JRSoftware.InnoSetup

Only files tracked by git go in, minus internal notes; the public-export scan refuses keys and personal data.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import publier_public  # noqa: E402

DOCS = {"docs/connexions.md", "docs/dependances.md"}  # every other doc is internal
OUT = ("openfilm/.github/", "openfilm/docs/", "studio/setup/publier_", "studio/setup/test_", "studio/setup/installateur.iss",
       "studio/setup/construire_exe.py")


def garde(path):
    """True for a tracked file (with /) that goes into the installer."""
    name = path.rsplit("/", 1)[-1]
    if name == "CLAUDE.md" or (name.endswith(".env") and name != "keys.env.example"):
        return False
    if path.startswith("docs/"):
        return path in DOCS
    return not path.startswith(OUT)


def taches():
    """The [Tasks] lines of the optional components: light ones ticked, heavy ones not."""
    with open(os.path.join(HERE, "composants.json"), encoding="utf-8") as f:
        composants = json.load(f)
    groupes = {"leger": ("Facultatif :", ""), "lourd": ("Lourd, à la demande :", "; Flags: unchecked")}
    return "".join('Name: "c_%s"; Description: "%s"; GroupDescription: "%s"%s\n' % (c["id"], c["nom"], *groupes[c["niveau"]])
                   for c in composants if c["niveau"] in groupes)


def iscc():
    found = [shutil.which("iscc")] + glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"))
    found += glob.glob(os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Inno Setup 6", "ISCC.exe"))
    exe = next((f for f in found if f), None)
    if not exe:
        sys.exit("Inno Setup 6 absent : winget install -e --id JRSoftware.InnoSetup")
    return exe


def git(*args):
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True).stdout.decode("utf-8")


def main():
    compiler = iscc()
    oublis = git("ls-files", "--others", "--exclude-standard")
    if oublis:
        sys.exit("Fichiers non suivis par git (ils manqueraient dans l'exe) : git add d'abord.\n" + oublis)
    paths = [p for p in git("ls-files", "-z").split("\0") if p and garde(p) and os.path.isfile(os.path.join(REPO, p))]
    files = {}
    for p in paths:
        with open(os.path.join(REPO, p), "rb") as f:
            files[p] = f.read()
    found = publier_public.scan(files, [], frozenset(publier_public.lines(publier_public.ALLOW)))
    if found:
        sys.exit("Clé ou donnée personnelle dans les fichiers à embarquer :\n" +
                 "\n".join("  %s:%s %s" % (p, line, kind) for p, line, kind, _ in found[:20]))
    dist = os.path.join(REPO, "dist")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "app")
        for p, data in files.items():
            os.makedirs(os.path.dirname(os.path.join(src, p)), exist_ok=True)
            with open(os.path.join(src, p), "wb") as f:
                f.write(data)
        include = os.path.join(tmp, "composants.iss")
        with open(include, "w", encoding="utf-8-sig") as f:
            f.write(taches())
        subprocess.run([compiler, "/Qp", "/DSrc=" + src, "/DSortie=" + dist, "/DTaches=" + include,
                        "/DVersion=" + git("log", "-1", "--date=format:%Y.%m.%d", "--format=%cd").strip(),
                        os.path.join(HERE, "installateur.iss")], check=True)
    exe = os.path.join(dist, "StudioTikTok-Setup.exe")
    print("%s (%.1f Mo, %d fichiers)" % (exe, os.path.getsize(exe) / 1e6, len(files)))


if __name__ == "__main__":
    main()
