"""Self-check of lipsync.py:  python studio/pipeline/test_lipsync.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lipsync as L  # noqa: E402

# text -> visemes
assert L.visemes("maman") == ["U", "A", "U", "A"]
assert L.visemes("bonjour") == ["U", "O", "U"]
assert L.visemes("Je") == ["E"] and L.visemes("des") == ["E"]       # one-vowel words keep their e
assert L.visemes("tombent") == ["O", "U"]                           # silent -ent
assert L.visemes("bonne") == ["U", "O"] and L.visemes("ami") == ["A", "U", "E"]  # no nasal before a vowel/double
assert L.visemes("toi") == ["U", "A"] and L.visemes("eau") == ["O"]
assert L.visemes("qu'il") == ["E"] and L.visemes("...") == ["X"]

# text -> expression
for text, e in [("Quoi ?! Tu as fait ça ?", "choc"), ("Hahaha, trop drôle !", "rire"), ("Arrête, tais-toi !", "colere"),
                ("Au secours, un monstre !", "peur"), ("Euh… c'est pas moi.", "gene"),
                ("Je suis tout seul maintenant.", "triste"), ("Je dis au prof que mon chien a mangé mes devoirs.", "neutre"),
                ("ARRÊTE TOUT DE SUITE !!", "colere")]:
    assert L.expression(text) == e, (text, L.expression(text))
assert set(L.EXPRS) == {"neutre", "choc", "rire", "colere", "peur", "gene", "triste"}

# words -> one face per frame for the speaker only, from the first word to the end of the line (+TAIL)
lines = [["narrateur", "Il entre."], ["léo", "Oh non ?!"]]
words, times = ["Il", "entre.", "Oh", "non", "?!"], [[0, .3], [.3, .7], [1.0, 1.3], [1.3, 1.6], [1.6, 1.6]]
tr = L.track(words, times, lines, lambda w: "leo" if w == "léo" else None, ["neutre", "choc"], "F", fps=10)
assert list(tr) == ["leo"]
sp = tr["leo"]
assert sp[0][0] == 0.95 and sp[-1][1] == 1.95, sp                   # frames 10..19 (1.6 s + 0.35 s tail)
assert all(f.startswith("F/choc_") for _, _, f in sp)
assert sp[-1][2].endswith("_X")                                     # mouth shut after the line
assert all(a[1] == b[0] for a, b in zip(sp, sp[1:]))                # no gap, no overlap
assert any(f.endswith("_O") for _, _, f in sp)                      # "oh"
tr = L.track(words, times, lines, lambda w: "leo" if w == "léo" else None, ["neutre", "choc"], "F", level=[0] * 40,
             fps=10)
assert all(f.endswith("_X") for _, _, f in tr["leo"])               # silent voice track: mouth closed
assert L.word_lines(lines, 5) == [0, 0, 1, 1, 1] and L.word_lines(lines, 10)[-1] == 1

im = L.draw_face("peur", "A")  # a face is a 1024 transparent decal
assert im.size == (1024, 1024) and im.mode == "RGBA" and im.getpixel((5, 5))[3] == 0
print("test_lipsync ok")
