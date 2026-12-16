"""pnpm publier-public [--verifier]: one clean commit of main on the public repository, only if the scan finds nothing.

Exported: the files tracked on the local branch main (so no history, keys.env or projects), minus CLAUDE.md and the
internal docs. Every exported file and its name are scanned first. The personal words to refuse are read from a file
outside the repo (DENY below), one per line; without it nothing is pushed. --verifier: export and scan only.
The app's icon is the OpenFilm logo here: the public copy gets LOGO at the same path instead.
openfilm/ holds made-up test values: publier_autorise.txt allows each one by file and fingerprint, nothing else.
"""
import hashlib
import ipaddress
import os
import re
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PUBLIC = "https://github.com/Tortoche/studio-tiktok-public"
AUTHOR = ("Tortoche", "105551741+Tortoche@users.noreply.github.com")
DENY = os.path.join(os.path.expanduser("~"), "Documents", "studio-relais", "publier-deny.txt")
ALLOW = os.path.join(HERE, "publier_autorise.txt")
KEPT_DOCS = {"docs/connexions.md"}
ICON, LOGO = "studio/app/public/icon.ico", "studio/setup/logo_public.ico"

B = r"(?<![A-Za-z0-9_+/-])"  # a key starts a word: not the middle of a slug or of base64 data
PATTERNS = {
    "clé": B + r"(?:sk-ant-[\w-]{20,}|sk-(?:proj|svcacct)-[\w-]{20,}|sk-or-v1-\w{20,}|sk-(?:test[-_])?[A-Za-z0-9]{16,}"
           r"|sk-old-build-\d+|sk_[a-f0-9]{30,}|AIza[\w-]{35}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}"
           r"|github_pat_\w{30,}|xox[baprs]-[A-Za-z0-9-]{10,}|GOCSPX-[\w-]{20,}|ya29\.[\w-]{30,}|1//0[\w-]{30,}"
           r"|EAA(?![A-Za-z0-9]*AAAAAA)[A-Za-z0-9]{60,}(?![A-Za-z0-9+/=])|eyJ[\w-]{20,}\.eyJ[\w-]{20,}\.[\w-]{10,})",
    "affectation": r"(?m)(?:^[ \t]*[A-Z0-9_]*(?:API_KEY|TOKEN|SECRET|PASSWORD)[ \t]*=[ \t]*[\w./+-]{12,}[ \t]*$"
                   r"|(?i:\b(?:api_?key|secret|token|password)\b)[\"']?[ \t]*[:=][ \t]*[\"'][\w./+-]{16,}[\"'])",
    "clé privée": r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----",
    "IP privée": r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)",
    "chemin personnel": r"(?i)(?:\b[A-Z]:(?:\\+|/)Users(?:\\+|/)|(?<![\w.])/(?:home|Users)/)[^\\/\s\"'`<>%$*|{}()\[\]…]+",
    "appareil": r"\b(?:DESKTOP|LAPTOP)-[A-Z0-9]{6,}\b|\b(?:iPhone|iPad|MacBook)(?: de |-de-)\w+|\b\w+'s (?:iPhone|iPad|MacBook)\b",
    "e-mail": r"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}",
}
PRIVATE = [ipaddress.ip_network("%s.0.0/%d" % n) for n in (("10.0", 8), ("172.16", 12), ("192.168", 16), ("100.64", 10))]
FINE_EMAIL = re.compile(r"(?i)noreply|@(?:[\w-]+\.)*example(?:\.(?:com|org|net))?$|\.(?:test|invalid|local|png|jpe?g|webp|svg|patch)$|^git@")


def counts(kind, value):
    if kind == "IP privée":
        try:
            return any(ipaddress.ip_address(value) in n for n in PRIVATE)
        except ValueError:
            return False
    return not (kind == "e-mail" and FINE_EMAIL.search(value))


def fingerprint(path, value):
    return "%s %s" % (path, hashlib.sha256(value.encode()).hexdigest()[:16])


def scan(files, words, allowed=frozenset()):
    """[(path, line, kind, value)] for {path: bytes}. `allowed` only ever applies to openfilm/, never to `words`."""
    deny = [re.compile(r"(?i)(?<![^\W_])%s(?![^\W_])" % re.escape(w)) for w in words]
    out = []
    for path, data in files.items():
        text = path + "\n" + data.decode("utf-8", "replace")  # line 0 = the file's name
        found = [(m, k) for k, p in PATTERNS.items() for m in re.finditer(p, text) if counts(k, m.group(0))]
        if path.startswith("openfilm/"):
            found = [(m, k) for m, k in found if fingerprint(path, m.group(0)) not in allowed]
        found += [(m, "mot interdit") for r in deny for m in r.finditer(text)]
        out += [(path, text.count("\n", 0, m.start()), k, m.group(0)) for m, k in found]
    return out


def git(*args, repo=REPO, data=None, **env):
    return subprocess.run(["git", "-C", repo, *args], input=data, capture_output=True, check=True,
                          env=dict(os.environ, **env)).stdout


def exported(path):
    return path != "CLAUDE.md" and (not path.startswith("docs/") or path in KEPT_DOCS)


def export(ref="main"):
    """(tree id, {path: bytes}) of what would be published: the tree is exactly the scanned files."""
    entries = [e for e in git("ls-tree", "-r", "-z", "--full-tree", ref).split(b"\0") if e]
    kept = [e for e in entries if exported(e.split(b"\t", 1)[1].decode())]
    logo = git("rev-parse", "%s:%s" % (ref, LOGO)).strip()  # missing: stop, never publish the other one
    kept = [b"100644 blob %s\t%s" % (logo, ICON.encode()) if e.endswith(b"\t" + ICON.encode()) else e for e in kept]
    with tempfile.TemporaryDirectory() as tmp:
        index = os.path.join(tmp, "index")
        git("update-index", "-z", "--index-info", data=b"".join(e + b"\0" for e in kept), GIT_INDEX_FILE=index)
        tree = git("write-tree", GIT_INDEX_FILE=index).decode().strip()
    blobs = git("cat-file", "--batch", data=b"".join(e.split()[2] + b"\n" for e in kept))
    files, at = {}, 0
    for e in kept:
        end = blobs.index(b"\n", at)
        size = int(blobs[at:end].split()[2])
        files[e.split(b"\t", 1)[1].decode()] = blobs[end + 1:end + 1 + size]
        at = end + size + 2
    return tree, files


def lines(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return [l.split("  #")[0].strip() for l in f if l.strip() and not l.startswith("#")]


def push(tree):
    """One commit on the public main, its parent the public history only. None if nothing changed."""
    objects = os.path.abspath(os.path.join(REPO, git("rev-parse", "--git-common-dir").decode().strip(), "objects"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        subprocess.run(["git", "clone", "--quiet", "--bare", PUBLIC, tmp], check=True)
        env = dict(GIT_ALTERNATE_OBJECT_DIRECTORIES=objects, GIT_AUTHOR_NAME=AUTHOR[0], GIT_AUTHOR_EMAIL=AUTHOR[1],
                   GIT_COMMITTER_NAME=AUTHOR[0], GIT_COMMITTER_EMAIL=AUTHOR[1])
        head = git("for-each-ref", "--format=%(objectname)", "refs/heads/main", repo=tmp).decode().strip()
        if head and git("rev-parse", head + "^{tree}", repo=tmp).decode().strip() == tree:
            return None
        commit = git("commit-tree", tree, *(["-p", head] if head else []), "-m", "Studio TikTok", repo=tmp, **env)
        commit = commit.decode().strip()
        git("push", PUBLIC, commit + ":refs/heads/main", repo=tmp, **env)
        return commit


def main(argv):
    if set(argv) - {"--verifier"}:
        sys.exit("usage : pnpm publier-public [--verifier]")
    words = lines(DENY)
    tree, files = export()
    host = socket.gethostname()  # this computer's own name is a device name too
    found = scan(files, words + ([host] if len(host) > 3 else []), frozenset(lines(ALLOW)))
    print("%d fichiers exportés depuis main" % len(files))
    for path, line, kind, value in found:
        shown = value[:4] + "…" if kind in ("clé", "affectation", "mot interdit") else value
        hint = "   (à autoriser si fictif : %s)" % fingerprint(path, value) \
            if path.startswith("openfilm/") and kind != "mot interdit" else ""
        print("  %s:%d  %s  %s%s" % (path, line, kind, shown, hint))
    if not words:
        sys.exit("Liste des mots interdits absente ou vide (%s) : rien n'est poussé." % DENY)
    if found:
        sys.exit("%d trouvaille(s) : rien n'est poussé." % len(found))
    print("Scan propre.")
    if not argv:
        commit = push(tree)
        print("Poussé sur %s : %s" % (PUBLIC, commit[:8]) if commit else "Le dépôt public est déjà à jour.")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    main(sys.argv[1:])
