"""Which engine/patches are already in the engine. Run alone, prints their names (used by pnpm doctor)."""
import os
import subprocess
import tempfile

PATCHES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "patches")


def names():
    return sorted(os.listdir(PATCHES)) if os.path.isdir(PATCHES) else []


def applied(engine):
    """Peels the stack off, last patch first, in a throwaway index: a later patch may touch the lines
    next to an earlier one, so checking each patch alone against the files says "not applied"."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))

        def git(*args):
            return subprocess.run(["git", *args], cwd=engine, env=env, capture_output=True, text=True)

        git("read-tree", "HEAD")
        paths = [line.split("\t")[2] for n in names()
                 for line in git("apply", "--numstat", os.path.join(PATCHES, n)).stdout.splitlines()]
        git("add", "--", *sorted({p for p in paths if os.path.exists(os.path.join(engine, p))}))
        return {n for n in reversed(names())
                if git("apply", "--cached", "-R", "--whitespace=nowarn", os.path.join(PATCHES, n)).returncode == 0}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(PATCHES), "..", "studio", "pipeline"))
    from paths import TS
    print("\n".join(sorted(applied(TS))))
