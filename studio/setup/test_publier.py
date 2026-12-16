"""python studio/setup/test_publier.py: the scan before publishing. Fake values are built from pieces, so that this
file itself passes the scan."""
import publier_public as P

KEY = "sk-" + "a1" * 12
IP = "192.168." + "7.9"
FILES = {
    "a.py": ("x\nK = '%s'\nh = '%s'\n" % (KEY, IP)).encode(),
    "b.md": ("C:\\Users\\" + "someone\\x\n" + "me@" + "mail.fr\n" + "DESKTOP-" + "AB12CD3\nZaphod was here\n").encode(),
    "c.pem": ("-----BEGIN " + "PRIVATE KEY-----\n").encode(),
    ".env.x": ("POSTIZ_API_KEY=" + "0f" * 12 + "\n").encode(),
    "ok.md": b"8.8.8.8 127.0.0.1 a@example.com 1+x@users.noreply.github.com C:\\Users\\<nom> sk-drum-and-bass 10.0.1\n",
    "openfilm/t.mjs": ("const k = '%s'; // %s zaphod\n" % (KEY, IP)).encode(),
}

found = P.scan(FILES, ["zaphod"])
kinds = {(p, k) for p, _, k, _ in found}
assert {("a.py", "clé"), ("a.py", "IP privée"), ("b.md", "chemin personnel"), ("b.md", "e-mail"), ("b.md", "appareil"),
        ("b.md", "mot interdit"), ("c.pem", "clé privée"), (".env.x", "affectation"),
        ("openfilm/t.mjs", "clé")} <= kinds, kinds
assert not [f for f in found if f[0] == "ok.md"], found
assert ("a.py", 2, "clé", KEY) in found

# the allow list: exact file and value, only under openfilm/, never for a forbidden word
allow = {P.fingerprint(p, v) for p in ("a.py", "openfilm/t.mjs") for v in (KEY, IP, "zaphod")}
left = P.scan(FILES, ["zaphod"], allow)
assert [f[2] for f in left if f[0] == "openfilm/t.mjs"] == ["mot interdit"], left
assert any(f[0] == "a.py" and f[2] == "clé" for f in left)
assert P.scan({"openfilm/t.mjs": b"'sk-" + b"b2" * 12 + b"'"}, [], allow)  # another key in the same file is found

assert not P.exported("CLAUDE.md") and not P.exported("docs/relais.md") and P.exported("docs/connexions.md")
own = {"studio/setup/" + n: open(P.os.path.join(P.HERE, n), "rb").read() for n in ("publier_public.py", "test_publier.py")}
assert not P.scan(own, []), P.scan(own, [])  # the scanner and its test pass their own scan
# the public copy carries the studio's own logo where the app's icon is read from
tree, files = P.export("HEAD")
assert files[P.ICON] == files[P.LOGO]
assert P.git("rev-parse", tree + ":" + P.ICON) == P.git("rev-parse", "HEAD:" + P.LOGO)
print("ok")
