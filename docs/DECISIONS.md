# Nestor — décisions, état et travaux en cours

Ce fichier garde ce que le README ne dit pas : pourquoi les choses sont ainsi, ce que
l'utilisateur a décidé, et où en sont les travaux. À tenir à jour à chaque étape.
Le dépôt est public : aucune donnée personnelle ici (noms d'agendas, identifiants Google,
contenu des notes, clés des appareils).

## Pour qui, et comment il s'en sert

- Le propriétaire a la SLA. Il utilise l'ordinateur à la voix avec **Vocea**
  (`D:\TRAVAIL\VOCEA`) et au regard avec **Prunel** (`D:\TRAVAIL\YEUX\Prunel`, suivi oculaire).
- Le glisser-déposer de Prunel : bouton de la souris appuyé, déplacement, puis relâché ; Prunel
  montre une loupe pendant le geste (la page peut perdre le focus : ne pas abandonner un
  glissement pour autant). Le glisser-déposer des pages utilise donc les événements `pointer`,
  pas le glisser-déposer HTML.
- Il teste chaque étape lui-même et dit « testé et approuvé » : on ne passe à la suivante
  qu'après. Toujours dire ce qui n'a pas été essayé sur les vrais appareils ou le vrai Google.

## Décisions (06/12/2026 et après)

- **Branches et versions** (16/12/2026) : on travaille sur une branche par lot de
  corrections ou d'améliorations ; une pull request vers `main` quand le lot est fini, puis
  une nouvelle petite version. L'étape 35 avait encore été poussée directement sur `main`
  (790dc9c) ; le premier lot est la branche `ameliorations`.
- **Nom** : « Maison » est devenu **Nestor** le 06/12/2026. Nestor est l'assistant ; la
  domotique n'en est qu'une partie.
- **Mot-clé « Nestor »** devant toutes les commandes de l'assistant dans Vocea, domotique
  comprise : la phrase entière part à Nestor (Vocea PR #30). Le choix du mot-clé (Edgar,
  « OK Nabou »…) est l'étape 25, reportée.
- **Une seule interface** : des pages web dans le navigateur. Prunel n'a qu'un bouton qui
  les ouvre (sa page native « Maison » a été retirée).
- **Local d'abord** : tout marche sans Internet. Les données vivent sur le PC, dans
  `Documents\Nestor` (chez l'utilisateur, Documents est redirigé vers `D:\Docs`). Google
  (Tasks, Agenda) n'est qu'une copie facultative, qu'on peut couper. La bibliothèque Google
  a été acceptée ; en cas de conflit, la version locale gagne.
- **Fichiers lisibles** : notes en Markdown (un fichier par liste, un sous-dossier par
  groupe), notation des cases et des priorités d'Obsidian Tasks (⏫ / 🔽), rappel
  `⏰ AAAA-MM-JJ HH:MM`, sous-tâches `  - [ ] …`. Agenda : un fichier par agenda.
- **Pages** : l'écran est en 4K et Prunel est précis. Les listes peuvent être **denses**
  (petits boutons et textes acceptés, A− / A+ pour la taille) ; les gros boutons sont pour les
  écrans à peu d'actions et pour les confirmations. Éviter de faire défiler sur grand écran.
  Éléments d'une liste sur **deux colonnes indépendantes** (chaque élément garde sa hauteur).
- **Confirmations** : à la voix et par un gros bouton ; elles montrent ce qui sera supprimé.
  Après un déplacement ou une modification, un bouton « ↩ Annuler ».
- **Partage** : WhatsApp Desktop (Nestor ouvre le lien `whatsapp://`, l'utilisateur envoie
  lui-même), e-mail, copier.
- **Google Tasks** : toutes les listes de Google sont synchronisées. La liste principale de
  Google va avec « Tâches » (l'utilisateur a choisi de garder ce nom) ; les autres sont dans
  le groupe « Google », avec l'icône Google. La priorité et l'heure du rappel restent dans
  Nestor (Google ne garde que le jour).
- **Google Agenda** : tous les agendas, dans les deux sens (lecture seule respectée), rappel
  1 h avant. Les séries arrivent entières (`singleEvents=false`).
- **Google Keep** (étape 27) : l'API officielle est réservée aux comptes Google Workspace.
  Piste retenue : un import ponctuel depuis Google Takeout. Attention : les listes nommées
  du panneau « Tasks » de Google sont des listes Google Tasks (déjà synchronisées), pas Keep.
- **Démarrage** : un raccourci « Nestor » dans le dossier Démarrage de Windows (une entrée
  `pythonw` sans nom s'affichait « Program » et avait été désactivée par erreur).

- **Installateur** (14/12/2026) : `Nestor-<version>-setup.exe`, Inno Setup, sur le modèle de
  Vocea (lui-même calqué sur Prunel) : installé pour l'utilisateur seul
  (`%LOCALAPPDATA%\Programs\Nestor`), Python et modules téléchargés par uv, lanceur
  `Nestor.exe` (nom et icône dans Windows ; `--ouvrir` ouvre la page). Démarrage avec Windows
  coché par défaut, contrairement à Vocea : sans Nestor en marche, pas de rappels. Fabriqué et
  essayé par GitHub ; une release se prépare en brouillon depuis l'onglet Actions. Lien de
  téléchargement sur la page Nestor de kopol.xyz. Première version publique : 0.1.0.
  0.1.1 (15/12/2026) : sur certains Windows 11, uv voit refuser le lien `cpython-3.12-…`
  (erreur 448) à la première installation ; `installer.ps1` continue si Python est là (même
  correctif dans Vocea 0.1.1). Depuis le 15/12/2026, le propriétaire n'utilise plus que les
  versions installées (`%LOCALAPPDATA%\Programs\Nestor`) : `D:\TRAVAIL\NESTOR` sert au
  développement, et une modification s'essaie avec l'installateur (artefact de la PR).
  Bascule testée et approuvée.

## Reports et travaux en cours

- **22 (dictée sans clic)** et **25 (mot-clé au choix)** : reportées par l'utilisateur le
  09/12/2026.
- **26 (commandes Vocea fournies par Nestor)** : commencée puis mise en pause, rien modifié.
  Plan : Nestor publie `GET /commandes` ; Vocea les écrit dans `config/commandes_nestor.yaml`
  et les montre avec l'origine « Nestor » dans son éditeur (comme les commandes « vocea » :
  modifier crée une copie personnelle, avec une alerte). Vocea a une PR #31 ouverte (branche
  `remarques-decembre`, qui touche `editor.py` et `config.py`) : travailler dans un worktree
  empilé sur cette branche.
- Ancienne idée : dicter une note libre avec Vocea (il faudrait une partie « texte libre »
  dans les commandes de Vocea).
- La page web n'a pas le délai doublé des boutons d'action qu'avait la page native de
  Prunel : à surveiller.

- **Point du 16/12/2026** : la feuille de route du README est rangée en « Fait », « À faire »
  (ordre approuvé : 35, 34, 37, 33, 38, 26), « Reportées », « Plus tard » et domotique.
  Toutes les remarques cochées de la liste `Projets/Nestor` sont faites ; les non cochées
  correspondent aux étapes 22, 25, 26, 33, 34, 35, 37, 38 et 39. L'étape 36 (grand écran sans
  défiler) visait le site kopol.xyz et y est faite. Keep (27) passe en « Plus tard ».
  L'étape 39 (dates dictées) a été corrigée dans Vocea le 16/12/2026.

## Faits notables par étape (récent)

- 28 : une liste supprimée va dans `Documents\Nestor\Corbeille` ; la liste principale de
  Google ne peut pas être supprimée.
- 29 : la couleur des tâches dans l'agenda (rouge vif par défaut) reste dans Nestor.
- 31 : migration des séries faite le 10/12/2026 (sauvegarde préalable dans
  `Documents\Nestor\Sauvegardes`). « ↩ Annuler » de l'agenda : 20 retours, gardés en mémoire
  (perdus au redémarrage), refusé si l'agenda a changé depuis.
- 32 : aucune sous-tâche n'existait avant ; un seul niveau, comme Google Tasks. Dans l'écran
  ⋯ d'une tâche, ses sous-tâches sont à droite.
- Renommer une liste reliée à Google garde le lien (le nouveau nom part vers Google) ; la
  principale est marquée dans `google_synchro.json`, la liste des tâches de la voix dans
  `Notes\.ordre.json`. Pas encore géré : un renommage fait dans Google.
- **Lot du 16/12/2026** (branche `ameliorations`, version 0.1.2) : étapes 35, 34, 37 et 33,
  plus le curseur après la création d'une liste. Rien d'essayé par l'utilisateur avant la
  version : à essayer avec l'installateur 0.1.2. Version 0.1.3 (branche `corrections`) : la
  pièce jointe ouverte passe devant le navigateur.
- 35 (16/12/2026) : après « ➕ Ajouter », le champ d'ajout reprend le focus, même si l'ajout
  échoue ou si le champ était vide. Ajouté à la demande de l'utilisateur : après la création
  d'une liste (➕ Nouvelle liste), le curseur est aussi dans son champ d'ajout. À essayer avec
  la prochaine version.
- 34 (16/12/2026) : une liste du groupe « Google » sans liste Google (créée ici ou déplacée
  dans le groupe) est créée dans Google Tasks à la synchro suivante. Une liste dont la liste
  Google a été supprimée dans Google est gardée ici et notée « détachée » dans
  `google_synchro.json` : elle n'est pas renvoyée tant qu'elle reste dans le groupe. Chez
  l'utilisateur, `Google/Cartons` (non reliée) partira vers Google à la première synchro.
  À essayer avec la prochaine version.
- 37 (16/12/2026) : glisser sur le « ↳ » (le « ⋯ » d'une tâche pendant le glissement) = devenir
  sa dernière sous-tâche ; sur la ligne d'un élément d'un autre niveau = prendre sa place à ce
  niveau (POST /notes/rattacher). Toujours un seul niveau : une tâche qui a des sous-tâches ne
  peut pas entrer dans une autre. Pas essayé avec Prunel ni sur le vrai Google (la synchro
  utilise le même « déplacer » que l'étape 32). À essayer avec la prochaine version.
- 33 (16/12/2026) : pièces jointes dans un seul dossier `Documents\Nestor\Pièces jointes`
  (noms uniques, « (2) » si déjà pris), notées `📎 [[nom]]` entre le texte et la priorité ;
  locales seulement (Google ne les voit pas, une modification venue de Google les garde).
  Retirer ou supprimer l'élément : fichier dans `Corbeille\Pièces jointes`, jamais effacé.
  Un programme ou script joint (.exe, .bat, .ps1…) n'est jamais lancé par un clic. Envoi
  en octets bruts (POST /notes/joindre, 100 Mo au plus). Pas essayé avec Prunel (bouton
  « Joindre » = fenêtre de choix de fichier de Windows ; glisser depuis l'Explorateur).
  Correction (16/12/2026, branche `corrections`) : en 0.1.2, le fichier s'ouvrait derrière le
  navigateur (Nestor tourne en fond, Windows lui interdit le premier plan) : l'utilisateur
  croyait que rien ne se passait. `nestor/fenetres.py` cherche ensuite la fenêtre dont le
  titre contient le nom du fichier et la met devant (essayé chez l'utilisateur : OK).

## Non essayé sur le vrai Google (à surveiller)

Envoi d'une série, d'une série coupée ou d'exceptions ; synchro des sous-tâches (création
sous une tâche, déplacement) ; « ↩ Annuler » d'un changement déjà envoyé ; envoi du nouveau nom
d'une liste renommée ; création d'une liste dans Google (étape 34).
