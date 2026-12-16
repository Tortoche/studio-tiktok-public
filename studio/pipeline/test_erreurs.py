"""French messages instead of the engine's or Claude's raw output.
    python studio/pipeline/test_erreurs.py
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import studio  # noqa: E402

r = subprocess.run([sys.executable, os.path.join(HERE, "studio.py"), "retouche", "absent", "1", "--prompt", "x"],
                   env=dict(os.environ, TOWN_STORY_DIR=tempfile.gettempdir() + "/pas-de-moteur", PYTHONIOENCODING="utf-8"),
                   capture_output=True, text=True, encoding="utf-8")
assert r.returncode == 1 and "introuvable" in r.stderr and "Traceback" not in r.stderr, r.stderr

out = io.StringIO()
done = subprocess.CompletedProcess([], 1, "Not logged in · Please run /login", "")
with mock.patch.object(studio.subprocess, "run", return_value=done), contextlib.redirect_stdout(out):
    try:
        studio.claude("x")
    except SystemExit as e:
        assert "pas connecté" in str(e)
    else:
        raise AssertionError("claude() must stop")
assert "Not logged in" not in out.getvalue()
print("erreurs OK")
