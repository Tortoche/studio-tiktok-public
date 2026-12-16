# Studio TikTok

Un studio de vidéos courtes verticales style Roblox, du genre « **Dans cette ville…** » : tu écris une histoire,
tu reçois la vidéo finie, prête pour TikTok, YouTube Shorts et Instagram Reels.

```
histoire  →  script (règles de rétention)  →  voix  →  mise en scène 3D  →  rendu Blender  →  montage OpenFilm
          →  bibliothèque / séries  →  publication (Postiz)  →  stats et commentaires  →  épisode suivant
```

- **Tout automatique** : pas de validation pendant la fabrication ; les retouches se font après, par prompt,
  et ne re-rendent que la scène touchée.
- **Trois durées** : court 61-90 s (61 s par défaut), moyen 91 s-3 min, long 3-8 min.
- **Bibliothèque et séries** : chaque projet s'ouvre dans l'outil de montage ; une série garde son contexte
  (ce qui s'est passé, où on en est) et peut lire les commentaires pour choisir la suite.
- **Tout tourne sur ton PC** : rendu Blender sur ta carte graphique, Claude Code avec ton abonnement.

## Architecture

| dossier | quoi |
|---|---|
| `openfilm/` | [OpenFilm](https://github.com/openfilm/openfilm) : l'éditeur (Studio), le format `film.html`, le rendu. Modifié le moins possible ; chaque changement est marqué `studio-tiktok`. |
| `engine/` | installation de [Town Story Engine](https://github.com/CocajolaOffical/town-story-engine), le moteur Blender style Roblox (installé à côté du dépôt, ~150 Mo d'assets). |
| `studio/` | notre code : pipeline histoire → projet OpenFilm, puis l'accueil, les personnages, la bibliothèque, la publication et les stats. |
| `skills/` | nos skills : `retention`, `style-roblox`, `series-context`. |
| `docs/` | [guide des connexions](docs/connexions.md). |

Un projet vidéo est un dossier `projets/<nom>/` : `film.html` (une piste de clips, **un clip par scène**,
bout à bout), `audio/voix.wav` et `audio/fond.wav` (pistes continues), `captions.vtt` (sous-titres mot à mot)
et `export.mp4` (la vidéo finale).

## Installer avec StudioTikTok-Setup.exe

Lance `StudioTikTok-Setup.exe`, choisis le dossier du programme et le dossier de données (moteur, banques, réglages,
vidéos), puis les composants facultatifs. Il installe ce qui manque depuis les sources officielles (winget, pip, npm) ;
la fenêtre bleue montre la progression et le dernier écran fait le bilan (journal :
`<données>\journaux\installation.log`). En cas d'échec : menu Démarrer › « Studio TikTok - compléter
l'installation ». La désinstallation garde les données et demande avant de les supprimer.

**Avertissement Windows SmartScreen** : l'exe n'est pas signé. Windows affiche « Windows a protégé votre ordinateur » :
clique « Informations complémentaires » puis « Exécuter quand même », seulement si le fichier vient de ce dépôt.

Reconstruire l'exe (dans `dist/`) : `winget install -e --id JRSoftware.InnoSetup`, puis `pnpm exe`.
La liste de tout ce qu'il faut : [docs/dependances.md](docs/dependances.md).

**Lancer** : menu Démarrer (ou bureau) › « Studio TikTok ». Pas de console noire : la fenêtre de l'application s'ouvre
(Edge ou Chrome, sinon le navigateur par défaut). Fermer la fenêtre ne coupe pas le studio : « Arrêter Studio TikTok »
le fait. En cas d'échec, un message donne le journal (`<données>\journaux\studio.log`). Sans OpenFilm (installation en
échec), l'accueil s'ouvre quand même ; seul l'éditeur manque.

## Installer sur un PC Windows depuis le dossier (5 étapes)

1. Récupère le dossier du studio : `git clone` (ou le .zip d'une release), où tu veux.
2. Double-clique **Installer.cmd**. Il installe ce qui manque avec winget (Git, Node.js, Python, FFmpeg, Blender), puis
   pnpm, Claude Code, OpenFilm, le moteur 3D (version testée + correctifs du studio), les banques gratuites (Poly Haven,
   CC0) et un `keys.env` vide. Comptez 10 à 30 min la première fois ; il peut être relancé sans risque.
3. Double-clique **Studio TikTok** sur le bureau (ou `Studio TikTok.cmd`) : le studio s'ouvre dans le navigateur.
4. Page **Connexions** : connecte Claude (obligatoire), puis le reste si tu veux ([guide](docs/connexions.md)).
5. En cas de souci : `pnpm doctor` vérifie tout (outils, Blender, carte graphique, Claude, connexions) et dit quoi faire.

Les données qui ne sont pas dans le dépôt (moteur 3D, `keys.env`, banques gratuites) vont dans
`%LOCALAPPDATA%\StudioTikTok` (ou le dossier `STUDIO_DATA`) ; les vidéos dans `projets/` (ou `STUDIO_PROJECTS`).
Un PC installé avant garde ses dossiers dans Documents.

## Lancer (à la main)

Il faut : Node 22.18+, pnpm, Python 3.11+, Blender 4.2+, FFmpeg, et [Claude Code](https://claude.com/claude-code).

```
pnpm setup          # OpenFilm, moteur 3D, banques gratuites, keys.env, puis pnpm doctor
pnpm doctor         # vérifie tout et dit quoi faire
pnpm dev            # ouvre le Studio (http://127.0.0.1:4850)
pnpm video make ma_video --story "Dans cette ville, ..." --mode court
pnpm video scene ma_video 3     # re-rend seulement la scène 3
```

Clés (facultatives) : la page **Connexions** du studio les teste, les enregistre hors du dépôt et ne les réaffiche jamais
([guide](docs/connexions.md)). Rien n'est publié et aucune réponse à un commentaire ne part sans ta confirmation.
Voix : les scripts sont écrits en dialogue (« LÉO : … », le narrateur sans nom). Chaque personnage parle avec la voix
choisie sur la page Personnages : une voix ElevenLabs (recherche par nom, genre, âge, langue, avec extrait) si
une clé ElevenLabs est réglée, sinon une voix française gratuite. Les choix sont dans `projets/voix.json`.
Sans clé ElevenLabs, la voix gratuite Microsoft (française) est utilisée.

## Construit avec

- **[OpenFilm](https://github.com/openfilm/openfilm)** (licence MIT) : éditeur vidéo et format de film.
  Licence et notices dans `openfilm/LICENSE` et `openfilm/THIRD_PARTY_NOTICES.md`. OpenFilm est une marque de
  ses auteurs (`openfilm/TRADEMARK.md`) ; ce projet n'est ni affilié ni approuvé par eux. Dans le dépôt public, l'icône de
  l'application (`studio/app/public/icon.ico`) est un logo original du studio ; le logo d'OpenFilm de la version de
  travail n'y est pas publié.
- **[Town Story Engine](https://github.com/CocajolaOffical/town-story-engine)** (licence MIT) : personnages,
  décors, animation et rendu Blender.
- **[Poly Haven](https://polyhaven.com)** (CC0) : textures, ciels et objets des banques gratuites.
- **[Blender](https://www.blender.org)**, **[FFmpeg](https://ffmpeg.org)**, **Claude Code**.
