"""Download Poly Haven assets (CC0) into the free-assets folder, outside the repo, and record each file in its
catalogue.json (source, URL, licence, author), which style_ref2.credits() reads for CREDITS.md.

    python -I studio/assets/fetch_polyhaven.py                                 the set the studio uses (pnpm setup)
    python -I studio/assets/fetch_polyhaven.py <hdri,hdri,...> <model,model,...> [<texture,...>]  others

Folder: STUDIO_ASSETS (see studio/pipeline/paths.py) (the engine's sets.ASSETS_LIBRES). Used by the ref2 look:
models placed by the indoor sets (sets_school.py, window_sun); textures (1k colour, normal, roughness) put on the
sets' flat-colour floors, walls and props by studio/pipeline/rendu_blender.py. Already-downloaded files are skipped.
"""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
from paths import ASSETS as ROOT  # noqa: E402
UA = {'User-Agent': 'studio-tiktok-asset-fetch/1.0'}
def get(u): return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=120)
cat_path = os.path.join(ROOT, 'catalogue.json')
cat = json.load(open(cat_path, encoding='utf-8')) if os.path.exists(cat_path) else {}
def save(url, rel, asset):
    dst = os.path.join(ROOT, 'polyhaven', rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not os.path.exists(dst):
        open(dst, 'wb').write(get(url).read())
    cat['polyhaven/' + rel.replace(os.sep, '/')] = {'source': 'Poly Haven', 'url': f'https://polyhaven.com/a/{asset}', 'licence': 'CC0 1.0', 'author': 'Poly Haven'}
HDRIS, MODELS, TEXTURES = (sys.argv[1:4] + [None, None, None])[:3] if len(sys.argv) > 2 else (None, None, None)
HDRIS = HDRIS or 'wide_street_01,rooitou_park,pretoria_gardens,spruit_sunrise'
MODELS = MODELS or 'potted_plant_02,sofa_02,alarm_clock_01,wooden_table_02'
for h in HDRIS.split(','):
    f = json.load(get(f'https://api.polyhaven.com/files/{h}'))
    save(f['hdri']['2k']['hdr']['url'], f'hdri/{h}_2k.hdr', h)
for m in MODELS.split(','):
    g = json.load(get(f'https://api.polyhaven.com/files/{m}')).get('gltf', {}).get('1k', {}).get('gltf')
    if not g:
        print('no gltf:', m); continue
    save(g['url'], f'models/{m}/{m}_1k.gltf', m)
    for rel, inc in g.get('include', {}).items():
        save(inc['url'], f'models/{m}/{rel}', m)
TEXTURES = TEXTURES or 'laminate_floor_02,painted_plaster_wall,ceiling_interior,wood_table_001,rough_linen'
for t in TEXTURES.split(','):
    f = json.load(get(f'https://api.polyhaven.com/files/{t}'))
    for key, suffix in (('Diffuse', 'diff'), ('nor_gl', 'nor_gl'), ('Rough', 'rough')):
        save(f[key]['1k']['jpg']['url'], f'textures/{t}/{t}_{suffix}_1k.jpg', t)
json.dump(cat, open(cat_path, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print('ok', len(cat))
