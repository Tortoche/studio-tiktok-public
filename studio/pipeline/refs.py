"""Cultural references in a video: a script may carry markers, never spoken, that the studio turns into media.

    [musique: artiste – titre, 0:42]   a 1 to 3 s micro-extract of the person's own file, from 0:42, faded, under the voice
    [son: nom du mème]                 a meme sound from the person's References library, by name or tag
    [image: description]               a picture from the library, shown ~2 s at that moment
    [perso-ref: description]           a Roblox character "inspired by" (outfit, accessories; never a real face)

The References library (projets/references) holds the person's own files, and free files found for a marker right
after the script (auto_search: Wikimedia Commons pictures, Freesound sounds, CC0 / CC BY only, with licence and credit;
off with --no-search or STUDIO_REFS_SEARCH=0). A song is never downloaded: the person adds their own file, and the
Publier panel says to add the official sound in TikTok when posting, with its title and moment.
"""
import json
import os
import re
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request

import dialogue as D
from paths import PROJECTS

LIB = os.path.join(PROJECTS, "references")
INDEX = os.path.join(LIB, "index.json")
MARK = re.compile(r"\[\s*(musique|son|image|perso-ref)\s*:\s*([^\]]+?)\s*\]", re.I)
EXTRACT = 2.5      # seconds of a song, faded in and out
SHOW = 2.0         # seconds a picture stays
AUDIO = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")
IMAGE = (".png", ".jpg", ".jpeg", ".webp", ".gif")


def norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode()))


def extract(text):
    """(text without markers, markers with the index of the spoken word they come before).
    Speaker names ("LÉO : ") are not spoken, so they are not counted."""
    marks, parts, pos = [], [], 0
    for m in MARK.finditer(text):
        parts.append(text[pos:m.start()])
        kind, what = m.group(1).lower(), m.group(2).strip()
        start = 0.0
        t = re.search(r",\s*(\d+):(\d{2})\s*$", what)
        if kind == "musique" and t:
            start, what = int(t.group(1)) * 60 + int(t.group(2)), what[:t.start()].strip()
        said = D.SPEAKER.sub(" ", re.sub(r"\s+", " ", "".join(parts)))
        marks.append(dict(kind=kind, what=what, start=start, word=len(said.split())))
        pos = m.end()
    parts.append(text[pos:])
    clean = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", re.sub(r"[ \t]{2,}", " ", "".join(parts)))
    return re.sub(r"\n{3,}", "\n\n", clean).strip(), marks


def library():
    try:
        return json.load(open(INDEX, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def match(mark, items=None):
    """The library item that best fits a marker (every word of the marker's name found in the item's name + tags)."""
    want = set(norm(mark["what"]).split()) - {"le", "la", "les", "de", "du", "des", "un", "une", "et"}
    kinds = AUDIO if mark["kind"] in ("musique", "son") else IMAGE
    best, score = None, 0
    for it in items if items is not None else library():
        if not it["file"].lower().endswith(kinds):
            continue
        have = set(norm(it.get("name", "") + " " + " ".join(it.get("tags", []))).split())
        s = len(want & have) / max(1, len(want))
        if s > score:
            best, score = it, s
    return best if score >= 0.5 else None


def apply_to_clip(clip):
    """Take the markers out of script.txt and plan.json (they must not be spoken) into refs.json. None if none."""
    sp = os.path.join(clip, "script.txt")
    clean, marks = extract(open(sp, encoding="utf-8").read())
    if not marks:
        return None
    open(sp, "w", encoding="utf-8").write(clean + "\n")
    pp = os.path.join(clip, "plan.json")
    if os.path.exists(pp):
        plan = json.load(open(pp, encoding="utf-8"))
        for b in plan.get("beats", []):
            b["text"] = extract(b.get("text", ""))[0]
        plan["beats"] = [b for b in plan.get("beats", []) if b["text"].strip()]
        json.dump(plan, open(pp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    json.dump(match_all(marks), open(os.path.join(clip, "refs.json"), "w", encoding="utf-8"), indent=1,
              ensure_ascii=False)
    return marks


def match_all(marks, items=None):
    """Each marker with its library file (or none), status, source and licence."""
    items = library() if items is None else items
    for m in marks:
        it = None if m["kind"] == "perso-ref" else match(m, items)
        m.update(file=it["file"] if it else None,
                 status="perso" if m["kind"] == "perso-ref" else "ok" if it else "à ajouter",
                 source=(it.get("source") or "ton fichier") if it else None,
                 license=it.get("license") if it else None, credit=it.get("credit") if it else None)
    return marks


def refresh(clip):
    """refs.json matched again with the library as it is now (a file may have been added since). [] if no marker."""
    marks = load(clip)
    if marks:
        json.dump(match_all(marks), open(os.path.join(clip, "refs.json"), "w", encoding="utf-8"), indent=1,
                  ensure_ascii=False)
    return marks


def load(clip):
    p = os.path.join(clip, "refs.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


IMG_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%%;background:transparent;overflow:hidden}
img{width:100%%;height:100%%;object-fit:contain;filter:drop-shadow(0 12px 30px rgba(0,0,0,.45))}
</style></head><body><img id="i" src="%s" alt="">
<script>
// OpenFilm draws the page frame by frame: a quick pop in, a slow zoom, a fade out over the last 0.25 s
const img = document.getElementById('i'), END = %.3f;
window.film = {
  width: 600, height: 600,
  ready: () => img.decode(),
  frame(t) {
    const k = Math.min(1, t / 0.3), pop = k < 1 ? 0.4 + 0.75 * k - 0.15 * k * k * k : 1 + 0.03 * (t - 0.3);
    img.style.transform = `scale(${pop}) rotate(${(1 - k) * -6}deg)`;
    img.style.opacity = Math.min(k * 2, 1, (END - t) / 0.25);
  },
};
</script></body></html>"""


def tracks(clip, out, times, duration):
    """film.html rows for the references found: (sound rows, picture rows). Copies only what the video uses."""
    sounds, pics = [], []
    os.makedirs(os.path.join(out, "refs"), exist_ok=True)
    for n, m in enumerate(load(clip), 1):
        if not m.get("file"):
            continue
        t = times[min(m["word"], len(times) - 1)] if times else 0.0
        at = t[0] if isinstance(t, (list, tuple)) else t  # captions: [start, end] per word
        if at >= duration:
            continue
        src = os.path.join(LIB, m["file"])
        if not os.path.exists(src):
            continue
        if m["kind"] in ("musique", "son"):
            ln = EXTRACT if m["kind"] == "musique" else min(3.0, duration - at)
            dst = "refs/ref_%02d.m4a" % n
            fade = "afade=t=in:d=0.15,afade=t=out:st=%.2f:d=0.4" % max(0.1, ln - 0.4)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "%.2f" % m["start"], "-t", "%.2f" % ln, "-i", src,
                            "-af", fade, "-ac", "2", "-ar", "48000", "-c:a", "aac", "-b:a", "160k",
                            os.path.join(out, dst)], check=True)
            ln = min(ln, probe(os.path.join(out, dst)))  # a short file (or a late start) gives less
            if ln <= 0.05:
                continue
            # the voice stays on top: a song sits low, a meme sound a little higher
            sounds.append('  <audio id="ref_%02d" title="%s" src="%s#t=0,%.3f" at="%.3f" volume="%s"></audio>'
                          % (n, m["what"].replace('"', "'"), dst, ln, at, "0.35" if m["kind"] == "musique" else "0.6"))
        elif m["kind"] == "image":
            ext = os.path.splitext(src)[1].lower()
            img, page = "refs/ref_%02d%s" % (n, ext), "refs/ref_%02d.html" % n
            with open(src, "rb") as f, open(os.path.join(out, img), "wb") as g:
                g.write(f.read())
            show = min(SHOW, duration - at)
            open(os.path.join(out, page), "w", encoding="utf-8").write(IMG_PAGE % (os.path.basename(img), show))
            pics.append('  <iframe id="ref_%02d" title="%s" src="%s#t=0,%.3f" at="%.3f" '
                        'style="left: 240px; top: 230px; width: 600px; height: 600px"></iframe>'  # above the captions (58 %)
                        % (n, m["what"].replace('"', "'"), page, show, at))
    return sounds, pics


def publish_notes(marks):
    """What to do when posting: songs to add as the official sound in TikTok (never put in the video whole)."""
    title = lambda what: re.split(r"\s+[–—-]\s+", what, maxsplit=1)[-1]
    return ["Ajoute le son officiel « %s » dans TikTok%s au moment de publier." %
            (title(m["what"]), " (à partir de %d:%02d)" % divmod(int(m["start"]), 60) if m["start"] else "")
            for m in marks if m["kind"] == "musique"]


def staging_note(clip):
    """For the staging prompt: the characters "inspired by" a celebrity (outfit in words, never a real face)."""
    looks = [m["what"] for m in load(clip) if m["kind"] == "perso-ref"]
    return ("Personnages « inspirés de » à habiller (choisis un personnage du casting et décris sa tenue dans plan.json ;"
            " jamais le visage, le nom ni la photo d'une vraie personne) : " + " ; ".join(looks) + ".") if looks else ""


PROMPT = """Références culturelles : repère dans l'histoire les artistes, morceaux, mèmes, sons connus et personnalités.
Pour chacun, place dans le script un repère entre crochets, jamais dit à voix haute, juste avant la phrase concernée :
[musique: Artiste – Titre, 0:42] (le moment le plus connu du morceau), [son: nom exact du mème sonore],
[image: ce qu'on montre : une pochette, un objet, un mème ; jamais la photo d'une vraie personne],
[perso-ref: tenue et accessoires d'un personnage Roblox inspiré de la personnalité, sans son nom ni son visage].
Au plus 4 repères, seulement quand l'histoire en parle ; aucun sinon.
"""


# ---------------------------------------------------------------- free files for a marker (only CC0, CC BY, CC BY-SA)
# shortcut: STUDIO_REFS_TEST_BASE points both searches at one fake local server, for tests only
TEST = os.environ.get("STUDIO_REFS_TEST_BASE")
COMMONS = TEST + "/commons" if TEST else "https://commons.wikimedia.org/w/api.php"
FREESOUND = TEST + "/freesound" if TEST else "https://freesound.org/apiv2"
FREE = re.compile(r"^(cc0|cc[- ]by(-sa)?( \d\.\d)?|public domain|pd\b|creative commons 0|attribution$)", re.I)
PERSON = re.compile(r"\d{4} births|people|portrait|personnes|musicians|singers|rappers|actors|actresses", re.I)
UA = {"User-Agent": "StudioTikTok/1.0 (local video studio)"}


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return r.read()


def _text(html):
    return re.sub(r"<[^>]+>", "", html or "").strip()


def search_image(query):
    """(bytes, ext, info) of a free picture on Wikimedia Commons, never a photo of a person; None if nothing fits."""
    q = urllib.parse.urlencode(dict(action="query", format="json", generator="search", gsrnamespace=6, gsrlimit=8,
                                    gsrsearch=query + " filetype:bitmap", prop="imageinfo", iiurlwidth=800,
                                    iiprop="url|extmetadata"))
    pages = json.loads(_get(COMMONS + "?" + q)).get("query", {}).get("pages", {})
    for pg in sorted(pages.values(), key=lambda x: x.get("index", 0)):
        ii = (pg.get("imageinfo") or [{}])[0]
        meta = {k: _text(v.get("value")) for k, v in ii.get("extmetadata", {}).items()}
        lic = meta.get("LicenseShortName", "")
        if not FREE.match(lic) or PERSON.search(meta.get("Categories", "")):
            continue
        url = ii.get("thumburl") or ii.get("url")
        ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
        if ext not in IMAGE:
            continue
        return _get(url), ext, dict(source="Wikimedia Commons", url=ii.get("descriptionurl", url), license=lic,
                                    credit=meta.get("Artist") or "Wikimedia Commons")
    return None


def search_sound(query, key):
    """(bytes, ext, info) of a CC0 / CC BY sound on Freesound (needs FREESOUND_API_KEY); None if nothing fits."""
    if not key:
        return None
    q = urllib.parse.urlencode(dict(query=query, fields="id,name,license,username,previews,url,duration",
                                    filter="duration:[0 TO 8]", page_size=8, token=key))
    for r in json.loads(_get(FREESOUND + "/search/text/?" + q)).get("results", []):
        lic = r.get("license", "")
        name = "CC0" if "zero" in lic or "/publicdomain/" in lic else "CC BY" if "/licenses/by/" in lic else None
        if not name or not r.get("previews", {}).get("preview-hq-mp3"):
            continue
        return _get(r["previews"]["preview-hq-mp3"]), ".mp3", dict(source="Freesound", url=r.get("url", ""),
                                                                 license=name, credit=r.get("username", "Freesound"))
    return None


def store(data, ext, name, tags=(), **info):
    """A file into the library (index.json), as the References page does. Returns the item."""
    os.makedirs(LIB, exist_ok=True)
    base = (re.sub(r"[^a-z0-9]+", "_", norm(name)).strip("_")[:40] or "ref") + "_%x" % int(time.time() * 1000)
    open(os.path.join(LIB, base + ext), "wb").write(data)
    item = dict(id=base, file=base + ext, kind="image" if ext in IMAGE else "audio", name=name, tags=list(tags),
                added=int(time.time() * 1000), **info)
    json.dump(library() + [item], open(INDEX, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return item


def auto_search(clip, freesound_key=None):
    """Free files for the markers still "à ajouter" (pictures, meme sounds; never a song), then refs.json again."""
    if os.environ.get("STUDIO_REFS_SEARCH") == "0":
        return load(clip)
    for m in refresh(clip):  # the library as it is now: a file may have been removed
        if m.get("status") != "à ajouter" or m["kind"] not in ("image", "son"):
            continue
        try:
            got = search_image(m["what"]) if m["kind"] == "image" else search_sound(m["what"], freesound_key)
        except (OSError, ValueError) as e:  # offline, site down: the marker stays "à ajouter"
            print("  recherche « %s » impossible : %s" % (m["what"], e), flush=True)
            continue
        if got:
            it = store(got[0], got[1], m["what"], ["auto"], **got[2])
            print("  trouvé « %s » : %s, %s (%s)" % (m["what"], it["source"], it["license"], it["credit"]), flush=True)
        else:
            print("  rien de libre pour « %s »" % m["what"], flush=True)
    return refresh(clip)
