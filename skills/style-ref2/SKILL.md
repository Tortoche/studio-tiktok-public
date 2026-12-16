---
name: style-ref2
description: Style « référence 2 » pour une vidéo Roblox du Studio TikTok (rythme serré, interface de jeu à l'écran, qui parle au-dessus des sous-titres, presets d'animation). À ajouter à la mise en scène quand la vidéo est faite avec --style ref2.
---

# Style « référence 2 »

Mesures et raisons : `docs/analyse-reference-2.md`. Le studio s'occupe seul de la lumière chaude, de l'étalonnage,
des coupes en zoom (un plan de plus de 1,5 s est recoupé en zooms de ~1 s), des bruitages et de la musique.
Dans `plan.json`, en plus des champs du moteur :

- **Rythme** : beaucoup de réactions en gros plan (`"size": "close"`), des inserts courts. Chaque beat a une action
  visible dès son premier mot.
- **Interface de jeu** (`"hud"` sur un beat, 1 beat sur 3 environ, jamais deux beats de suite) :
  - `{"kind": "timer", "label": "TEMPS RESTANT", "value": "6 H"}` ou `"from": 598` (secondes, compte à rebours) ;
  - `{"kind": "bar", "label": "MENSONGES", "from": 40, "to": 65}` (la barre monte, « +25 % » saute) ;
  - `{"kind": "phone", "name": "Léa"}` (appel entrant) ;
  - `{"kind": "card", "text": "PLUS QUE 6 H"}` (carton plein écran, rayons noir et or) : sur un beat court qui
    change de moment (« LE LENDEMAIN », « 3 JOURS PLUS TARD »).
  Les mots de l'interface viennent de l'histoire : un chiffre qui monte, un temps qui file.
- **Qui parle** : `"speaker": "<rôle du cast>"` sur un beat dont le texte est une réplique du personnage ; sinon le
  narrateur (rien à écrire).
- **Presets d'animation** : dans la liste `"presets"` du beat (pas dans `do` : le check du moteur ne les connaît
  pas), `{"who": "jax", "preset": "panique", "at": "w3"}`. Noms : panique, fou_rire, honte, triomphe, reflexion,
  colere, chute, salut, frime, bof, pleure, gene.
