---
name: style-roblox
description: Style visuel Roblox du Studio TikTok (personnages blocky, décors, plans, sous-titres). À utiliser pour mettre en scène, rendre ou retoucher une vidéo « Dans cette ville… » avec Town Story Engine.
---

# Style Roblox

Moteur : Town Story Engine (installé par `engine/setup.py`). Ses propres règles font foi :
`bounce/STORY_PIPELINE.md`, `bounce/tools/plan_story.py` (format de `plan.json`) et son skill `make-town-video`.

## Ce qui fait le style
- Personnages Roblox blocky en vrais vêtements Roblox, animation rebondissante, visages expressifs.
- Couleurs saturées et contrastées (étalonnage `vivid`), lumière chaude, ciel froid.
- Un plan toutes les 1,3 à 2,4 s, jamais plus de 3 s ; tailles `wide`, `medium`, `close`, `xclose`.
- Chaque phrase se joue dans le lieu qu'elle nomme ; figurants en fond (`life`).
- Ce que la phrase dit est à l'image : objets, lieux, actions (`check` le vérifie).
- Pas de chevauchement, pas de dos à la caméra, rien de caché ni de minuscule.
- Sous-titres un mot à la fois, minuscules, gros, blancs contour noir, juste sous le milieu
  (dans le Studio : piste de sous-titres `captions.vtt`, pas incrustés dans les clips).

## Leçons de mise en scène (vidéo test « menteur », 38 problèmes → 0)
- Poses valides seulement : arms_crossed, both_arms_up, facepalm, flex_l, flex_r, hands_on_face, hands_on_head,
  hips, point, shrug, ta-da, think, wave (pas de « proud »).
- Les erreurs BACK/BLOCK/EDGE viennent surtout des plans automatiques : écris des `"shots"` explicites avec `az`
  entre -20 et 20, et tourne les personnages vers la caméra (yaw entre -20 et 20 ; 0 = face caméra).
- Plusieurs chutes côte à côte : 6 studs entre les personnages, tous sur la même ligne (personne devant personne).
- Quelqu'un déjà tombé dans un beat suivant : `"lie"` avec `x`, `y`, `yaw` ET la même position dans `"place"`
  (sinon il part du centre et traverse les autres).
- CLIP sur les figurants : baisser `"life"` (ex. `[0, 1]` ou `[1, 2]`).
- Mots français dans `"at": "wN"` : compter chaque mot séparé par un espace, ponctuation isolée comprise (« : »).

## Dans le Studio TikTok
- Une **scène** = des phrases consécutives dans le même lieu = **un clip** dans `film.html`.
- Retoucher une scène : modifier ses beats dans `plan.json`, puis `pnpm video scene <nom> <n>` : seuls ses plans
  sont re-rendus.
- Rendu final : 1080×1920, 24 échantillons, qualité `final`.
