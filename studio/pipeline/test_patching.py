"""engine/patching.py: a stack of patches with adjacent hunks stays "applied" on a second run.
    python studio/pipeline/test_patching.py
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine"))
import patching  # noqa: E402

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    repo, patching.PATCHES = os.path.join(tmp, "repo"), os.path.join(tmp, "patches")
    os.makedirs(repo)
    os.makedirs(patching.PATCHES)

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=true", *args],
                              cwd=repo, capture_output=True, check=True).stdout

    def write(*lines):
        with open(os.path.join(repo, "f.txt"), "w", newline="\n") as f:
            f.write("".join(x + "\n" for x in lines))

    def patch(name):
        with open(os.path.join(patching.PATCHES, name), "wb") as f:
            f.write(git("diff"))
        git("add", "f.txt")

    base = [str(i) for i in range(10)]
    git("init", "-q")
    write(*base)
    git("add", "f.txt")
    git("commit", "-qm", "base")
    assert patching.applied(repo) == set()
    write(*base[:5], "first", *base[5:])
    patch("01.patch")
    assert patching.applied(repo) == {"01.patch"}
    write(*base[:5], "second", "first", *base[5:])  # lands inside 01's context
    patch("02.patch")
    git("reset", "-q")  # like the engine: patched files, nothing staged
    assert subprocess.run(["git", "apply", "--reverse", "--check", os.path.join(patching.PATCHES, "01.patch")],
                          cwd=repo, capture_output=True).returncode != 0, "the case the naive check gets wrong"
    assert patching.applied(repo) == {"01.patch", "02.patch"}
    assert git("diff", "--cached") == b"", "the real index must not move"
print("patching OK")
