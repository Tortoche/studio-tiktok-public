# Connexions

Tout se règle sur la page **Connexions** du studio. Chaque entrée a **Tester**, **Enregistrer** et **Effacer**. Un champ
laissé vide garde la valeur enregistrée. Rien n'est réaffiché, et rien n'est écrit dans le dépôt : les clés vont dans
`keys.env` (dossier town-story-engine), la sauvegarde et le dossier de données dans `reglages.env` (dossier de données
habituel : `%LOCALAPPDATA%\StudioTikTok` sous Windows, `~/.local/share/studio-tiktok` ailleurs).

| Entrée | Où obtenir ce qu'il faut |
|---|---|
| Claude (obligatoire) | Bouton **Se connecter**, avec un compte Claude. Installation : https://claude.com/claude-code |
| ElevenLabs | Developers › API Keys : https://elevenlabs.io/app/settings/api-keys |
| Postiz | Adresse de l'API (`https://<ton serveur>/api/public/v1`, ou `https://api.postiz.com/public/v1` pour l'offre hébergée) et clé dans Réglages › API publique : https://docs.postiz.com/public-api |
| YouTube | ID client et code secret d'une application OAuth « Web » : https://console.cloud.google.com (les étapes sont sur la page), puis **Se connecter avec Google** |
| Instagram | Identifiant du compte Business et jeton longue durée : https://developers.facebook.com/apps (étapes sur la page) |
| Freesound | Clé d'API gratuite : https://freesound.org/apiv2/apply |
| Sauvegarde | Voir ci-dessous |
| Dossier de données | Chemin complet d'un dossier existant. Pris en compte au redémarrage ; rien n'est déplacé. |

## Sauvegarde

Désactivée tant que le serveur et le dossier distant ne sont pas réglés. Il faut un serveur Linux joignable en SSH.

1. Crée une clé sans phrase de passe : `ssh-keygen -t ed25519 -f ~/.ssh/studio_sauvegarde -N ""`.
2. Ajoute la clé publique (`.pub`) au fichier `~/.ssh/authorized_keys` du serveur.
3. Connecte-toi une première fois à la main pour accepter l'empreinte du serveur.
4. Sur la page : serveur, utilisateur, chemin de la clé privée, dossier distant. Le chemin doit être absolu, sans
   espace, et contenir un dossier dont le nom commence par `studio-tiktok` (le studio n'écrit et n'efface que là).
5. Pour la sauvegarde de chaque nuit sous Windows : `pnpm backup:install`.
