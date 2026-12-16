# Nestor — l'assistant local piloté par Vocea et Prunel

Nestor est un petit service local sur Windows, piloté à la voix (Vocea) et au regard (Prunel,
qui ouvre ses pages dans le navigateur). Il s'occupe aujourd'hui de la **domotique** (un « mini
Home Assistant » : prises, ampoules, imprimantes 3D). Viendront ensuite les **notes et
listes**, les **tâches**, l'**agenda**, et d'autres idées.

**Local d'abord** : les données restent sur ce PC et tout marche sans Internet. Les services
en ligne (Google Tasks, Google Agenda) ne seront que des copies facultatives.

(Nestor s'appelait « Maison » jusqu'au 06/12/2026.)

```
Vocea (voix)     ─┐
Prunel (regard)  ─┼─►  Nestor (http://127.0.0.1:8765)  ─►  prises et ampoule Tuya (réseau local)
                  ┘                                    └─►  imprimante K1 (état, lecture seule)
```

- **Tout reste local.** Une seule fois, pour récupérer les clés des appareils, l'outil
  `recuperer_cles` passe par le nuage Tuya. Ensuite, tout se fait sur le réseau de la maison.
- **Service séparé de Vocea** : s'il plante, la dictée continue.
- **Personne d'autre ne peut l'utiliser** : il n'écoute que sur 127.0.0.1, c'est-à-dire sur
  ce PC seulement.

## Installer et lancer

**Avec l'installateur** (Windows 10 ou 11, 64 bits) : télécharger
`Nestor-<version>-setup.exe` sur la page
[Releases](https://github.com/Kopolitoo/Nestor/releases) (ou sur https://kopol.xyz), le lancer
et cliquer sur « Installer ». Pas besoin de droits administrateur : Nestor va dans
`%LOCALAPPDATA%\Programs\Nestor`, et l'installateur télécharge Python 3.12 et les modules
(environ 100 Mo). Il ajoute Nestor au menu Démarrer, au Bureau et au démarrage de Windows
(les rappels ne sonnent que si Nestor tourne). Le raccourci « Nestor » démarre Nestor s'il ne
tourne pas et ouvre sa page dans le navigateur. Outils dans le menu Démarrer, dossier
« Nestor - outils » : Nestor avec le journal, Récupérer les clés des appareils Tuya, Réparer
l'installation. Une nouvelle version s'installe par-dessus ; la désinstallation (Paramètres >
Applications) garde les notes, l'agenda, les clés des appareils et l'historique.

L'installateur est fabriqué et essayé par GitHub (`.github/workflows/installateur.yml`,
`installation/Nestor.iss`). Publier une version : mettre le numéro dans `nestor/__init__.py`,
puis onglet « Actions » > « Installateur » > « Run workflow » : une release en brouillon est
préparée, à relire puis publier. Ensuite, mettre à jour la page Nestor de
[kopol.xyz](https://kopol.xyz) (lien de téléchargement et numéro de version).

**Depuis le code** :

1. `installer.ps1` (Python 3.12 dans `.python`, modules dans `.venv`).
2. Clés des appareils : page http://127.0.0.1:8765/reglages, rubrique « Compte Tuya » (ou
   `outils\recuperer_cles.bat`, la même chose dans une fenêtre à part). Il faut le « code
   utilisateur » de l'application Tuya ou Smart Life (Moi → ⚙ Paramètres → Compte et
   sécurité → Code utilisateur), puis scanner le QR code avec l'application. Cela écrit
   `config\appareils.yaml`. À refaire si un appareil est réappairé (sa clé change alors).
3. `lancer.bat` (en arrière-plan) ou `lancer_console.bat` (avec le journal à l'écran).
   Journal : `logs\nestor.log`. `python -m nestor --ouvrir` ouvre aussi la page.
4. Démarrage avec Windows : `demarrage_windows.ps1` (`-Retirer` pour l'enlever). Il met un
   raccourci « Nestor » dans le dossier Démarrage de Windows, qui lance
   `demarrer_nestor.pyw`, sans fenêtre. Une seule instance : une seconde
   s'arrête d'elle-même. Attention : l'installateur utilise le même raccourci « Nestor » ;
   sur un PC qui fait tourner Nestor depuis le code, décocher « Démarrer Nestor avec
   Windows » si on l'installe aussi.

## Ce qu'il comprend (phrases de Vocea)

| Exemple | Effet |
|---|---|
| « allume la lumière », « éteins la télé » | allume ou éteint un appareil |
| « lumière à 30 % », « baisse la lumière », « lumière au maximum » | luminosité de l'ampoule |
| « lumière en bleu », « lumière blanche », « blanc chaud » | couleur de l'ampoule |
| « combien consomme la télé » | consommation en watts |
| « est-ce que la télé est allumée » | état |
| « où en est l'impression » | état de la K1 |
| « ajoute du pain à la liste des courses », « note pour Vocea : … » | ajoute une note |
| « crée une liste appelée Cartons (dans le groupe Déménagement) » | crée une liste |
| « crée une liste » | demande « Comment voulez-vous appeler la nouvelle liste ? » |
| « montre la liste des courses », « ouvre les notes » | ouvre la page des notes |
| « partage la liste des courses », « envoie les courses par mail » | ouvre WhatsApp (ou un courrier) avec la liste écrite |
| « ajoute une tâche » | demande son nom, puis « quand voulez-vous un rappel ? » (« demain à 10 heures », « lundi prochain », « dans 2 heures », « pas de rappel ») |
| « ajoute une tâche appeler Paul jeudi à 14 h » | tout en une phrase |
| « ajoute un rendez-vous chez le dentiste mardi à 10 h » | ajoute à l'agenda (sinon demande le nom, le jour, l'heure ou « toute la journée ») |
| « qu'est-ce que j'ai demain ? », « quel est mon programme lundi ? » | les rendez-vous du jour (réponse écrite) et la page de l'agenda |
| « quels sont les rendez-vous de la semaine ? » | les 7 prochains jours (« de la semaine prochaine » : lundi à dimanche prochains) |
| « montre l'agenda (du mois prochain) » | ouvre la page de l'agenda |

Rappels : la date est rangée dans la note (`- [ ] Appeler Paul ⏰ 2026-12-10 14:00`) et
s'affiche sur la page (en orange une fois passée). À l'heure dite, Nestor montre une
notification Windows avec un son (bouton « Voir » : ouvre la liste). Un rappel manqué
(PC éteint) est montré au démarrage s'il a moins de 24 heures. Les rappels déjà montrés sont
notés dans `Documents\Nestor\rappels_montres.json`. Sur la page, dans la liste Tâches, une
date écrite à la fin (« appeler Paul demain à 10 h ») devient le rappel.

Questions de suivi : la réponse contient `question` et `attente: "texte"` ; la phrase suivante
est envoyée à `POST /reponse {"texte"}` (« annule » abandonne ; oubliée au bout de 60 s).
Avec Vocea, toute phrase qui commence par « Nestor » arrive ici entière (`nestor/assistant.py`).

Le mot-clé « Nestor » au début de la phrase est accepté et retiré (dans Vocea, les commandes
de l'assistant commencent toutes par « Nestor » : « Nestor, allume la lumière »). Un nom mal entendu est
comparé de façon approchée (« télévisions » → télévision).

## Pages web

Dans le navigateur, sur ce PC seulement. Rien n'est chargé d'ailleurs ; grands boutons pour
le regard ; thème sombre.

- http://127.0.0.1:8765/ : la page **Maison** (la domotique ; Prunel l'ouvre
  dans le navigateur). Les appareils, regroupés par pièce. Une prise est un interrupteur (bord vert =
  allumée, watts dessous). Une ampoule ouvre sa page : Allumer / Éteindre, 5 luminosités,
  12 couleurs. Une imprimante donne son état (bord vert pendant une impression). Un appareil
  qui ne répond pas, ou protégé (`interdit`), est grisé. Les questions de Nestor s'affichent
  avec « Oui » à gauche et « Non » à droite. Boutons vers la consommation et les réglages.
- http://127.0.0.1:8765/notes : la page des **notes et listes** (bouton « Notes » de la page
  Maison). Page **dense** (beaucoup de contenu sur un écran 4K, Prunel est précis) ; taille du
  texte réglable avec **A− / A+** (gardée sur ce PC). À gauche les listes, regroupées ; à
  droite la liste ouverte. Regarder un élément le coche ou le décoche (il reste à sa place :
  rien ne bouge sous le regard). Ajouter : écrire ou dicter dans le champ, puis « Ajouter » ;
  **« ¶ Note longue »** passe à une note sur plusieurs lignes (la première ligne sert de titre,
  en gras). **« ⇅ Terminés en bas »** range les éléments cochés en bas. « Effacer les cochés »
  demande Oui / Non. **« ✎ Renommer / déplacer »** change le nom de la liste et/ou son groupe ;
  le **✎** à côté d'un groupe le renomme. « Nouvelle liste » : un nom, puis un groupe (aucun,
  existant, ou nouveau). **« ↗ Partager »** montre le message, avec ou sans les éléments
  cochés, puis : **WhatsApp** (WhatsApp Desktop s'ouvre avec la liste écrite : on choisit le
  contact et on envoie), **E-mail** (nouveau courrier) ou **Copier** (presse-papiers, pour une
  autre messagerie). Une longue liste défile (molette, ou gros boutons ▲ Remonter /
  ▼ Descendre). La page relit les listes toutes les 5 s (une note ajoutée à la voix, ou un
  fichier modifié à la main, apparaît seule). `/notes#Courses` ouvre une liste.
- http://127.0.0.1:8765/reglages : la page des **réglages**, pour ne plus modifier le
  fichier à la main.
  - **Appareils** : nom, autres noms (alias), genre, pièce, prise mère (`alimente_par`),
    protection (et seuil en watts pour « si elle consomme »), phrase d'avertissement. En
    direct : réglage de l'ampoule, consommation de la prise et lien vers son historique.
  - **Pièces** : créer, renommer, ordonner, supprimer.
  - **Compte Tuya** : code utilisateur, QR code, puis « Ajouter » pour chaque nouvel
    appareil trouvé. Les appareils déjà connus reçoivent leur nouvelle clé et adresse.
    Le bouton « Chercher les appareils qui ne répondent pas » retrouve, sans le nuage, un
    appareil rebranché dont l'adresse a changé (ou qui était débranché lors des clés).

  Nestor recharge la configuration aussitôt, sans redémarrer. Seuls les champs réglés sont
  changés : clés, points de données et vos ajouts sont gardés ; l'ancien fichier est copié
  dans `config\appareils.precedent.yaml`. Les clés ne sont jamais envoyées au navigateur.
  La protection de la prise « ordinateur » est **verrouillée** (`verrou: true`) : la page ne
  peut pas la changer, seulement le fichier, à la main. Retirer « interdit » d'un autre
  appareil demande une confirmation (« Oui » actif après 2 secondes et demie).
  Renommer une prise garde son historique de consommation.

## Protections (`config\appareils.yaml`)

- `protection: interdit` : refuse « éteindre ». C'est le réglage par défaut de la prise
  « ordinateur », qui alimente peut-être le PC lui-même.
- `protection: si_consomme` : pose une question Oui / Non avant d'éteindre, seulement si la
  prise consomme plus de `seuil_w` watts (4 par défaut) ou si sa consommation est inconnue.
  C'est le réglage par défaut de la prise « 3D ».
- `protection: confirmer` : pose toujours la question avant d'éteindre.
- `verrou: true` : la protection ne se change pas depuis la page de réglages.
- Une imprimante liée à une prise (`prise: 3D`) qui est en train d'imprimer : on demande
  toujours confirmation avant de couper cette prise.

### Appareils imbriqués

`alimente_par: 3D` indique la prise qui alimente un appareil ou une imprimante. Ici, la
prise 3D alimente la K1 et l'Ender. L'Ender a `type: sans_reseau` : on ne peut pas
l'interroger, son boîtier Wi-Fi ne marche qu'avec Creality Cloud.
- « allume l'Ender » allume la prise 3D.
- « éteins la K1 » coupe la prise 3D, après une question, car l'Ender est coupée aussi.
- Couper la 3D pendant une impression de la K1 demande toujours confirmation.
- « combien consomme la K1 » donne la consommation de la prise 3D.
- Un appareil branché sur une prise éteinte : on allume d'abord la prise.

Le nom, les `alias`, le `genre` (f/m, pour accorder « allumée » / « allumé ») et la `piece`
se règlent dans la page de réglages (ou à la main). Ils sont gardés quand on relit le compte
Tuya.

## Adresses (pour Vocea et Prunel)

Voir l'en-tête de `nestor/serveur.py`. En bref :
- `GET /etat` donne l'état de tous les appareils (relevé toutes les 15 s) ;
- `POST /phrase` avec `{"texte": "…"}` exécute une phrase dite ;
- `POST /comprendre` dit si une phrase est un ordre pour la maison, sans rien exécuter ;
- `GET /listes` donne les noms des appareils, des ampoules, des imprimantes et des couleurs ;
- `POST /appareils/<nom>/<ordre>` exécute un ordre venant d'un bouton ;
- `GET /historique` : la page de l'historique de consommation (voir plus bas) ;
- `GET /` et `GET /reglages` : les pages web (voir plus haut).

Chaque `POST` doit avoir l'en-tête `X-Nestor: 1` (l'ancien `X-Maison: 1` reste accepté ; les
pages de Nestor l'ajoutent elles-mêmes ;
un en-tête `Origin` d'un autre site est refusé). Quand la réponse contient `confirmation`,
il faut poser la question, puis renvoyer le même ordre avec `"confirme": true`.

## Notes et listes

Les notes sont de simples fichiers Markdown dans `Documents\Nestor\Notes` (le dossier
Documents de Windows, même déplacé ; la variable d'environnement `NESTOR_NOTES` en choisit un
autre). Rien dans le dépôt : ce sont des données personnelles.

```
Documents\Nestor\Notes\Courses.md
Documents\Nestor\Notes\Projets\Vocea.md      un sous-dossier = un groupe de listes
```

Un élément est une ligne `- [ ] texte` (à faire) ou `- [x] texte` (fait). Une note longue
continue sur les lignes suivantes, décalées de deux espaces. Le reste du fichier
(titre, paragraphes) est gardé tel quel : on peut ouvrir les fichiers avec n'importe quel
éditeur, et Claude peut les lire. Rien n'est gardé en mémoire : chaque demande relit le
fichier. Un ordre désigne un élément par sa ligne ET son texte : si le fichier a changé
entre-temps, l'ordre est refusé (« La liste a changé entre-temps ») au lieu de toucher la
mauvaise ligne. Écriture sûre : fichier provisoire, puis remplacement.

La première fois, Nestor crée les listes de départ : Courses, Déménagement, Perso, Idées, 3D,
Électronique, et le groupe Projets (Vocea, Prunel, Nestor).

Adresses : `GET /notes/listes`, `GET /notes/liste?chemin=Projets/Vocea`,
`POST /notes/ajouter {chemin, texte}`, `/notes/cocher {chemin, ligne, texte, fait}`,
`/notes/supprimer {chemin, ligne, texte}`, `/notes/vider {chemin}`, `/notes/creer {nom, groupe}`,
`/notes/trier {chemin, ordre: "faits_en_bas"}`, `/notes/renommer {chemin, nom, groupe}`,
`/notes/renommer-groupe {groupe, nom}`, `GET /notes/partage?chemin=…&faits=1` (texte du message),
`POST /notes/importer {texte, chemin | nouvelle: {nom, groupe}, apercu, sans_doublons}`,
`POST /notes/placer {chemin, ligne, texte, index}`, `POST /notes/ordre-listes {groupe,
chemins}`, `POST /notes/ordre-groupes {groupes}` (ordre gardé dans `Notes\.ordre.json`),
`POST /notes/priorite {chemin, ligne, texte, priorite: "haute"|"basse"|""}`,
`POST /notes/trier {chemin, ordre: "faits_en_bas"|"date"|"priorite"}`,
`POST /notes/modifier {chemin, ligne, texte, nouveau, rappel?}` (rappel : date dite, vide =
retiré ; absent = gardé), `POST /notes/deplacer {chemin, ligne, texte, vers}`,
`POST /notes/partager {chemin, canal: "whatsapp"|"email", faits}` (Nestor ouvre le lien
`whatsapp://send?text=…` ou `mailto:` lui-même : pas de question « Ouvrir l'application ? »
du navigateur).

### Google Tasks (facultatif)

La liste « Tâches » peut être copiée dans Google Tasks (liste principale, visible aussi dans
Google Agenda et sur le téléphone), dans les deux sens. Chaque autre liste de Google a sa
liste dans Nestor, dans le groupe « Google » (une liste ajoutée dans Google arrive toute seule ;
supprimée dans Google, elle n'est plus synchronisée mais reste dans Nestor). Dans l'autre sens,
une liste créée dans le groupe « Google » de Nestor, ou déplacée dedans, est créée aussi dans
Google Tasks avec ses éléments (ainsi, pour envoyer une liste de Nestor vers Google, il suffit de
la déplacer dans ce groupe). Les notes restent la référence :
sans Internet, ou une fois déconnecté, tout continue de marcher.

1. Dans console.cloud.google.com : un projet, l'API **Google Tasks** activée, l'écran de
   consentement (audience « Externe », publié « En production », sans validation : l'avertissement
   « application non validée » ne s'affiche qu'à la connexion), un client OAuth
   **« Application de bureau »**.
2. Son fichier `client_secret_….json` dans `Documents\Nestor`.
3. Page des notes : **☁ Connecter Google**, puis choisir son compte et autoriser Nestor.
   L'accès est gardé dans `Documents\Nestor\google_jeton.json` (secret).

Ensuite Nestor synchronise toutes les 5 minutes, et dès qu'une note change ici ; le bouton
**☁ Google ✓ 21:40** synchronise tout de suite. Une tâche changée d'un seul côté est
recopiée ; changée des deux côtés, Nestor gagne ; supprimée d'un côté, supprimée de l'autre.
Les tâches déjà terminées dans Google ne sont pas rapatriées. Google ne garde que le jour de
l'échéance : l'heure du rappel reste dans Nestor (une échéance posée dans Google donne un
rappel à 9 h). Chaque note garde l'identifiant de sa tâche Google en commentaire
(`<!--gt:…-->`), invisible sur la page. Code : `nestor/google_taches.py` ; adresses
`GET /google/etat`, `POST /google/connecter`, `/google/synchroniser`, `/google/deconnecter`.

## Agenda

Page `/agenda` : le mois entier ; un clic sur un jour montre ses rendez-vous à droite
(lieu, description, 🗑 Supprimer avec confirmation) ; ➕ Rendez-vous (jour, heure, durée ou
toute la journée, lieu, agenda). Les tâches à faire qui ont un rappel (toutes listes) apparaissent aussi, avec une case ☐,
au jour de leur rappel ; dans le détail du jour : ✔ Fait et 📝 Voir la liste. Elles sont
aussi citées par « qu'est-ce que j'ai demain ? ». Une notification Windows avec son prévient **1 heure avant**
chaque rendez-vous (pas pour ceux « toute la journée »).

Fichiers : `Documents\Nestor\Agenda\<agenda>.md`, un rendez-vous par ligne, rangés par date :

    - 2026-12-08 10:00-11:00 Dentiste
      Lieu : 12 rue des Lilas
    - 2026-12-25 Noël
    - 2026-12-24..2026-12-26 Vacances
    - 2026-01-13 08:00-09:00 Kiné
      Répétition : FREQ=WEEKLY;BYDAY=TU
      Sauf : 2026-12-22 08:00

Un rendez-vous répété est une seule ligne : sa règle (`Répétition :`, comme dans Google
Agenda : chaque jour / semaine / mois / année, tous les N, certains jours, une fin) et les
jours retirés (`Sauf :`). À la modification ou à la suppression d'un jour de la série, la
page demande : seulement celui-ci, celui-ci et les suivants, ou tous. Code :
`nestor/repetition.py`.

Avec Google (même connexion que pour les tâches, il faut avoir activé « Google Calendar API »
dans la console et cliqué une fois **☁ Autoriser l'agenda Google**) : chaque agenda Google a
son fichier (l'agenda principal va avec `Principal`), dans les deux sens. Les agendas que Google
interdit de modifier (jours fériés, agendas partagés en lecture) sont seulement recopiés. Seuls
les rendez-vous des 30 derniers jours et des ~13 mois à venir sont synchronisés (et les séries
qui y ont encore un jour) ; une occurrence modifiée dans Google est une ligne à part
(`Remplace :` son jour prévu dans la série). Code : `nestor/agenda.py`, `nestor/google_agenda.py` ;
adresses `GET /agenda/agendas`, `GET /agenda/evenements?debut=…&fin=…`,
`POST /agenda/ajouter {agenda, titre, date, heure, duree, journee, lieu}`,
`POST /agenda/supprimer {chemin, ligne, titre}`.

## Historique de consommation

À chaque relevé (toutes les 15 s), Nestor enregistre la puissance des prises qui la mesurent,
dans `donnees\historique.sqlite3` (personnel, hors de git) : moyenne et maximum par minute
(gardés 31 jours) et par heure (gardés toujours, environ 1 Mo par prise et par an).

La page http://127.0.0.1:8765/historique (navigateur, rien d'extérieur) montre un graphique
par prise, chacun à sa propre échelle, et un tableau : énergie de la période, moyenne,
maximum. Grands boutons : Heure, Jour, Semaine, Mois, Année ; Avant / Après pour reculer ou
avancer d'autant ; Maintenant ; ou deux dates. Un bouton par prise pour la montrer ou la
cacher. La page se met à jour seule toutes les 30 s quand elle montre « jusqu'à maintenant ».
`/historique?prise=télé` ne montre au départ que cette prise (un nom dit suffit ; une
imprimante donne sa prise).

On l'ouvre depuis la page Maison (bouton de la consommation) ou avec Vocea (commandes
personnelles « Nestor, historique de la consommation », « Nestor, historique de la télé »,
action « lancer » vers cette adresse).

## Tests

```
.venv\Scripts\python.exe -m pytest tests
```

Ces tests utilisent de faux appareils : ils n'ont besoin ni du réseau ni des clés.

## Feuille de route

Point du 16/12/2026, d'après la liste `Projets/Nestor` des notes de l'utilisateur.

### Fait

- **1.** ~~Service, phrases, protections, état de la K1.~~
- **2.** ~~Clés des appareils (QR code) et essai réel des prises et des ampoules.~~
- **3.** ~~Vocea : commandes à partie variable et action « domotique » (son + vignette).~~
- **4.** ~~Prunel : bouton « Maison » (colonne de raccourcis), page de grands boutons.~~
- **5.** ~~Démarrage avec Windows~~ (raccourci « Nestor » dans le dossier Démarrage depuis le
   06/12/2026 : l'ancienne entrée s'affichait « Program » et avait été désactivée).
- **6.** ~~Historique graphique de la consommation (page web, Prunel, Vocea).~~
- **7.** ~~Page web « Maison » (mêmes fonctions que la page Maison de Prunel).~~
- **8.** ~~Page web de réglages : compte Tuya, ajout des appareils, pièces, prise mère,
   protections, édition des appareils.~~ D'autres marques et protocoles un jour.
- **12.** ~~Renommage : Maison devient Nestor ; mot-clé « Nestor » dans Vocea ; Prunel ouvre les
    pages dans le navigateur.~~
- **13.** ~~Notes et listes : fichiers Markdown dans `Documents\Nestor\Notes`, groupes, page web.~~
    ~~Page dense (A− / A+), terminés en bas, renommer / déplacer une liste, renommer un
    groupe, notes sur plusieurs lignes.~~
- **14.** ~~Vocea : mot-clé « Nestor » (la phrase entière va à Nestor), créer / montrer une liste,
    ajouter une note, ajouter une tâche ; questions de suivi (Vocea PR #30).~~
- **15.** ~~Partage d'une liste : WhatsApp, e-mail, copier (page et voix).~~
- **16.** a. ~~Rappels des tâches sur le PC : dates dites en français, notification Windows et son,
    sans Internet.~~
    b. ~~Listes de Google Tasks synchronisées dans les deux sens (Tâches et groupe
    « Google »), facultatif.~~
- **17.** ~~Agenda local (page du mois, voix, rappel 1 h avant), synchronisé dans les deux sens
    avec tous les agendas Google, facultatif.~~ Page : ~~clic dans un jour pour ajouter,
    clic sur un rendez-vous pour le voir, le modifier (fenêtre, « Plus d'options ») ou le
    supprimer~~.
- **18.** ~~**Modifier un élément** (texte, rappel) et le **déplacer vers une autre liste** :
    bouton ⋯ au bout de chaque élément (Enregistrer, Déplacer vers…, Supprimer).~~
- **19.** ~~**Confirmation qui montre ce qui sera supprimé** (« Effacer les cochés » liste les
    éléments ; suppression d'un élément : son texte).~~
- **20.** ~~**Réordonner** les éléments d'une liste (▲ ▼ dans l'écran ⋯), et les listes / groupes
    de la colonne (bouton ⇅ Ranger) ; glisser-déposer à la souris. Ordre des listes gardé
    dans `Notes\.ordre.json` (alphabétique par défaut).~~ Éléments sur deux colonnes
    indépendantes. Un élément glissé sur une autre liste de la colonne y est déplacé (à la
    fin), avec « ↩ Annuler ».
- **21.** ~~**Importer une liste** reçue par message (bouton 📥 Importer) : coller le texte, une
    ligne = un élément ; puces, numéros, cases, « ✓ ~fait~ », préfixes des messages WhatsApp
    et format de partage de Nestor reconnus ; aperçu, nouvelle liste ou liste ouverte,
    doublons ignorés.~~
- **23.** ~~**Agenda : bandes** pour les rendez-vous « toute la journée » et de 24 h ou plus, qui
    traversent les cases de la semaine (comme Google Agenda) ; rendez-vous à l'heure avec
    pastille de couleur, jours passés grisés.~~
- **24.** ~~Tri **par date** ou **par priorité** (⇅ Trier : Terminés en bas / Date / Priorité ; un 2e clic inverse le tri) ;
    priorité ⏫ haute / normale / 🔽 basse dans l'écran ⋯ (notation du module Tasks
    d'Obsidian, gardée hors de Google).~~
- **28.** ~~**Supprimer une liste**~~ (✎ Renommer / déplacer → 🗑 Supprimer la liste) : la
    confirmation montre ce qu'elle contient ; le fichier va dans `Documents\Nestor\Corbeille` ;
    une liste reliée à Google y est aussi supprimée (la liste principale est refusée).
- **29.** ~~**Agendas : affichage et couleurs**~~ (📅 Agendas) : montrer / cacher chaque agenda et
    les tâches ; un agenda caché est aussi ignoré à la voix et par les rappels. Couleur de
    chaque agenda (envoyée à Google) et d'un rendez-vous (« Plus d'options », les 11 couleurs
    de Google, par défaut celle de l'agenda ; ligne `Couleur : Tomate` dans le fichier).
    Couleur des tâches dans l'agenda : rouge vif par défaut, ou l'une des 11 (gardée dans
    Nestor seulement : Google Tasks n'a pas de couleur).
- **30.** ~~**Déplacer un rendez-vous par glisser-déposer**~~ (Prunel) dans la page du mois : un
    rendez-vous (ou une bande) relâché sur un autre jour y est décalé, mêmes heures et même
    durée ; « ↩ Annuler » le remet. Une tâche glissée change de jour de rappel (même heure).
    Pas les agendas en lecture seule.
- **31.** ~~**Rendez-vous répétés**~~ : en créer (« Plus d'options » → 🔁 Répétition), et à la
    modification ou à la suppression choisir « seulement celui-ci », « celui-ci et les
    suivants » ou « tous » (aussi en glissant un jour : la série du mardi glissée d'un jour
    devient celle du mercredi). Après une modification, un déplacement ou une suppression,
    « ↩ Annuler » remet l'agenda comme avant (s'il n'a pas changé depuis). Les séries de
    Google arrivent entières (les anciennes copies d'occurrences sont remplacées).
- **32.** ~~**Sous-tâches**~~ : dans l'écran ⋯ d'une tâche, à droite, la liste de ses sous-tâches (cocher,
    ouvrir), « ➕ Ajouter », « → Sous-tâche
    de … » (celle au-dessus) et « ← Redevenir une tâche ». Elles sont décalées sous leur tâche,
    qui montre une jauge (1/3). Un seul niveau, comme Google Tasks (synchronisées dans les deux
    sens). Une tâche cochée coche ses sous-tâches ; elle se range, se trie, se déplace et se
    supprime avec elles. Dans le fichier : `  - [ ] …` sous la tâche.
- ~~**Icône** de Nestor (style kopol) et **installateur** `Nestor-<version>-setup.exe`
  (0.1.0 le 14/12/2026, 0.1.1 le 15/12/2026, 0.1.2 : étapes 33, 34, 35 et 37, 0.1.3 : pièce jointe ouverte devant le navigateur), téléchargeable depuis kopol.xyz.~~
- **39.** ~~**Dates dictées** : « 0 4 0 4 1973 » s'écrit 04/04/1973.~~ Corrigé dans Vocea
  (16/12/2026).
- ~~Étape 36 (**grand écran sans défiler**, « les 5 cartes de logiciels ») : la remarque
  concernait le site kopol.xyz, où elle est faite.~~
- **35.** ~~**Curseur après « Ajouter »** : après un ajout au bouton, le champ d'ajout (une ligne
    ou note longue) reprend le focus, prêt pour la saisie suivante ; de même juste après la
    création d'une liste (16/12/2026).~~
- **34.** ~~**Liste créée dans le groupe « Google »** : créée aussi dans Google Tasks et
    synchronisée, avec l'icône ; de même pour une liste déplacée dans ce groupe (c'est
    l'« envoyer une liste de Nestor vers Google » de l'étape 16). Une liste supprimée dans
    Google reste dans Nestor et n'y est pas renvoyée (16/12/2026).~~
- **37.** ~~**Glisser une tâche sur une autre** : pendant qu'on glisse un élément, le « ⋯ » de
    chaque tâche devient « ↳ » ; y déposer l'élément en fait une sous-tâche. Posé sur la ligne
    d'un élément d'un autre niveau, il prend sa place à ce niveau : une sous-tâche posée sur
    une tâche en sort (16/12/2026).~~
- **33.** ~~**Pièces jointes** : dans l'écran ⋯, « 📎 Joindre un fichier… » (ou glisser un fichier
    depuis l'Explorateur sur l'élément ou sur l'écran ⋯). Le fichier est copié dans
    `Documents\Nestor\Pièces jointes` (100 Mo au plus) et noté `📎 [[nom]]` dans la note, comme un
    lien d'Obsidian ; il reste dans Nestor (pas envoyé à Google). Un clic sur 📎 l'ouvre avec son
    logiciel habituel (un programme n'est pas lancé : son dossier s'ouvre). ✖ le retire : le
    fichier va dans `Corbeille\Pièces jointes`, comme ceux d'un élément supprimé (16/12/2026).
    Corrigé après la 0.1.2 : le fichier ouvert passe devant le navigateur.~~

### À faire (assistant), dans l'ordre proposé

Des plus petites aux plus grandes ; l'ordre reste à confirmer par l'utilisateur.

- **38.** **Contacts** synchronisés avec Google Contacts (nouvelle autorisation Google), et un
    rendez-vous relié à un contact.
- **26.** **Commandes Vocea fournies par Nestor** : Nestor publie ses commandes, Vocea les montre
    « venant de Nestor » et alerte avant toute modification (travail aussi dans Vocea).
    Commencée puis mise en pause : plan dans `docs/DECISIONS.md`.

À vérifier sur le vrai Google (voir `docs/DECISIONS.md`) : envoi d'une série, d'une série
coupée ou d'exceptions ; synchro des sous-tâches ; « ↩ Annuler » d'un changement déjà envoyé ;
nouveau nom d'une liste renommée.

### Reportées par l'utilisateur (09/12/2026)

- **22.** **Dictée sans clic** : une note dictée dans le champ est ajoutée seule après un silence
    (quelques secondes, réglable), avec un décompte visible pour annuler ou continuer.
- **25.** **Mot-clé au choix** (Nestor, Edgar, « OK Nabou »…) : un réglage commun à Vocea et Nestor
    (un mot inconnu de Vosk passe par la vérification de Whisper).

### Plus tard

- Déplacer ou annuler un rendez-vous à la voix.
- Réponse de Nestor dite à voix haute, avec la synthèse vocale de Vocea.
- Un renommage de liste fait dans Google repris par Nestor.
- Dicter une note libre avec Vocea (il faudrait une partie « texte libre » dans ses commandes).
- **Google Keep** : synchroniser les listes, si possible. L'API officielle de Keep semble
  réservée aux comptes Google Workspace (entreprise, école), pas aux comptes Gmail
  personnels : à vérifier avant de commencer. Piste retenue : un import ponctuel depuis
  Google Takeout.

### À faire (domotique)

- **9.** **Mode musique des ampoules** (couleur et intensité qui suivent la musique). Les ampoules
   n'ont pas de micro : c'est l'application qui écoute et leur envoie les couleurs. Nestor le
   ferait à partir du son joué par l'ordinateur (capture « loopback » de Windows) ; il faut
   une bibliothèque de capture audio (nouvelle dépendance, à décider).
- **10.** Caméra de la K1. Automatismes (couper la prise 3D quand l'impression est finie et la buse
    refroidie). Sonnette lumineuse.
- **11.** Ender-3 V3 (boîtier Creality Wi-Fi) : trouver ce que le boîtier permet en local.

## Licence

MIT : voir `LICENSE`.
