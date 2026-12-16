"""python studio/setup/test_installateur.py : what goes into the exe, and the data folder it chose."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import construire_exe  # noqa: E402


class Embarque(unittest.TestCase):
    def test_files(self):
        for p in ("studio/app/server.mjs", "docs/connexions.md", "keys.env.example", "openfilm/package.json"):
            self.assertTrue(construire_exe.garde(p), p)
        for p in ("CLAUDE.md", "openfilm/CLAUDE.md", "docs/plan-v3.md", "keys.env", "openfilm/.env", "studio/setup/publier_autorise.txt"):
            self.assertFalse(construire_exe.garde(p), p)

    def test_optional_tasks(self):
        t = construire_exe.taches()
        self.assertIn('"c_librosa"', t)
        self.assertNotIn('"c_git"', t)
        self.assertIn("unchecked", next(line for line in t.splitlines() if "c_whisper" in line))


SYSTEM = os.environ.get("SystemRoot", "")
PS64 = os.path.join(SYSTEM, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
PS32 = os.path.join(SYSTEM, "SysWOW64", "WindowsPowerShell", "v1.0", "powershell.exe")


@unittest.skipUnless(os.path.exists(PS32), "64-bit Windows only")
class Script(unittest.TestCase):
    def lancer(self, ps, script, *args, **env):
        return subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, *args],
                              env=dict(os.environ, **env), capture_output=True, encoding="utf-8", errors="replace",
                              timeout=300)

    def test_32_bit_setup_sees_the_same_components(self):
        script = os.path.join(HERE, "install.ps1")
        a, b = (self.lancer(ps, script, "-Etat") for ps in (PS64, PS32))
        self.assertEqual(json.loads(b.stdout), json.loads(a.stdout), b.stderr)

    def test_winget_nothing_newer_is_not_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            for p in ("studio/setup/install.ps1", "studio/pipeline/paths.py"):
                os.makedirs(os.path.dirname(os.path.join(tmp, p)), exist_ok=True)
                shutil.copy(os.path.join(REPO, p), os.path.join(tmp, p))
            # a made-up package: should the fake winget be missed, the real one finds nothing to touch
            with open(os.path.join(tmp, "studio/setup/composants.json"), "w") as f:
                json.dump([{"id": "git", "nom": "Faux", "niveau": "obligatoire", "type": "winget", "paquet": "Faux.Paquet"}], f)
            with open(os.path.join(tmp, "winget.cmd"), "w") as f:
                f.write("@exit /b -1978335189\n")
            r = self.lancer(PS32, os.path.join(tmp, "studio/setup/install.ps1"), "-Oui", "-Composants", "git", "-Forcer",
                            PATH=tmp + os.pathsep + os.environ["PATH"], STUDIO_DATA=os.path.join(tmp, "data"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class DossierChoisi(unittest.TestCase):
    """A copy of the two path modules in a throwaway app, with and without the installer's marker."""

    def lire(self, marker):
        with tempfile.TemporaryDirectory() as tmp:
            for p in ("studio/pipeline/paths.py", "studio/app/paths.mjs", "studio/app/publish.mjs"):
                os.makedirs(os.path.dirname(os.path.join(tmp, p)), exist_ok=True)
                shutil.copy(os.path.join(REPO, p), os.path.join(tmp, p))
            data, local = os.path.join(tmp, "mes donnees é"), os.path.join(tmp, "local")
            os.makedirs(os.path.join(tmp, "Documents", "town-story-engine"))  # an older install
            if marker:
                with open(os.path.join(tmp, "dossier-donnees.txt"), "w", encoding="utf-8-sig") as f:
                    f.write(data + "\r\n")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("STUDIO_", "TOWN_"))}
            env.update(LOCALAPPDATA=local, USERPROFILE=tmp, HOME=tmp, PYTHONIOENCODING="utf-8")
            py = subprocess.run([sys.executable, "-c", "import json,paths;print(json.dumps([paths.DATA,paths.TS,paths.PROJECTS]))"],
                                cwd=os.path.join(tmp, "studio", "pipeline"), env=env, capture_output=True, encoding="utf-8", check=True)
            js = subprocess.run(["node", "--input-type=module", "-e",
                                 "const p = await import('./paths.mjs'); console.log(JSON.stringify([p.DATA, p.TS, p.PROJECTS]))"],
                                cwd=os.path.join(tmp, "studio", "app"), env=env, capture_output=True, encoding="utf-8", check=True)
            norm = lambda out: [os.path.normcase(os.path.realpath(x)) for x in json.loads(out)]
            self.assertEqual(norm(py.stdout), norm(js.stdout))
            return norm(py.stdout), lambda *p: os.path.normcase(os.path.realpath(os.path.join(tmp, *p)))

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("node"), "Windows with Node")
    def test_marker(self):
        got, at = self.lire(True)
        self.assertEqual(got, [at("mes donnees é"), at("mes donnees é", "town-story-engine"), at("mes donnees é", "projets")])
        got, at = self.lire(False)
        self.assertEqual(got, [at("local", "StudioTikTok"), at("Documents", "town-story-engine"), at("projets")])


if __name__ == "__main__":
    unittest.main()
