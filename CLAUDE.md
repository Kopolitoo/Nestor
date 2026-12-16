# Notes pour Claude — Nestor

Nestor (ex-« Maison », renommé le 06/12/2026) : assistant local pour Vocea et Prunel :
domotique (prises et ampoules Tuya, imprimante K1), notes et listes, tâches avec rappels,
agenda, synchro facultative avec Google Tasks et Google Agenda. Pour Vocea
(`D:\TRAVAIL\VOCEA`) et Prunel (`D:\TRAVAIL\YEUX\Prunel`). Fonctionnement et feuille de
route : `README.md`. Décisions, préférences, état et travaux en cours : `docs/DECISIONS.md`
(à lire avant une étape, à mettre à jour après).

- Le propriétaire a la SLA : Vocea et Prunel sont ses moyens d'utiliser l'ordinateur. Nestor
  tourne dans son propre processus : une erreur ici ne doit jamais toucher la dictée.
- Toute confirmation doit marcher à la voix **et** avec un gros bouton. Ne jamais retirer
  la protection de la prise « ordinateur » sans qu'il le demande.
- Conversations, code, commentaires et textes : **français**. Python 3.12, `.venv`.
- Pas de nouvelle dépendance sans demander (`requirements.txt`).
- `config/appareils.yaml` contient les clés locales : personnel, jamais dans git ni dans un
  message. `logs/` reste aussi hors de git.
- Tests : `.venv\Scripts\python.exe -m pytest tests` (faux appareils, sans réseau).
  Toujours dire ce qui n'a pas été essayé sur les vrais appareils (ni sur le vrai Google).
- **Local d'abord** : tout doit marcher sans Internet ; Google (Tasks, Agenda) n'est qu'une
  copie facultative. Les données personnelles (notes…) vont dans le dossier de l'utilisateur
  (`Documents\Nestor` ; chez l'utilisateur, `D:\Docs\Nestor`), jamais dans le dépôt (il est
  public). Dans ce dossier, `google_jeton.json` et `client_secret_….json` sont secrets : ne
  jamais les afficher ni les copier. Avant une migration des données : sauvegarde dans
  `Documents\Nestor\Sauvegardes`, et essai à blanc sur une copie.
- Prunel ouvre les pages web de Nestor dans le navigateur : une seule interface. Écran 4K :
  les listes peuvent être denses (petits boutons acceptés) ; gros boutons pour les écrans à
  peu d'actions et les confirmations ; éviter de faire défiler. Glisser-déposer en événements
  `pointer` (celui de Prunel appuie, déplace, relâche ; la page peut perdre le focus).
- Nestor tourne en `pythonw` (`demarrer_nestor.pyw`) sur http://127.0.0.1:8765, lancé par le
  raccourci « Nestor » du dossier Démarrage de Windows. Pour le relancer après un changement :
  arrêter ce processus, puis ouvrir le raccourci. Les POST demandent l'en-tête `X-Nestor: 1`.
- **Travail sur une branche** (depuis le 16/12/2026) : jamais de commit direct sur `main`.
  Un lot de corrections ou d'améliorations se fait sur une branche (commits en français,
  poussés une fois les tests passés) ; quand le lot est fini, une pull request vers `main`,
  puis une nouvelle petite version (voir « Publier une version »). Tenir à jour la feuille de
  route du README et `docs/DECISIONS.md` sur la branche.
- L'utilisateur n'utilise que la version installée : il essaie un lot avec la nouvelle
  version publiée après la pull request (l'installateur d'une pull request n'est construit
  que si elle touche l'installation). Avant, vérifier avec un Nestor d'essai à part (faux
  appareils, notes dans un dossier temporaire, sans Google), jamais sur ses données.
- L'interface WebSocket de la K1 (port 9999) n'est pas documentée : on ne fait que lire.
- **Publier une version** (mise à jour, release) : numéro dans `nestor/__init__.py`, workflow
  *Installateur* sur GitHub, relire puis publier la release (README).
  **Ensuite, une fois le setup publié, mettre à jour le site kopol.xyz** (`D:\TRAVAIL\KOPOL.XYZ`,
  suivre son `CLAUDE.md`) : pages `nestor/index.html` et `en/nestor/index.html`, liens
  `…/releases/download/vX.Y.Z/Nestor-X.Y.Z-setup.exe`, nom du fichier, « Version … », et textes ou
  captures si des fonctions ont changé. Vérifier que le lien du setup répond avant de fusionner
  la pull request du site : la fusion le met en ligne chez OVH.
