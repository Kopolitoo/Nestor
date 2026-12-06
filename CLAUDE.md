# Notes pour Claude — Nestor

Nestor (ex-« Maison », renommé le 06/12/2026) : assistant local pour Vocea et Prunel. Aujourd'hui
la domotique (prises et ampoules Tuya, imprimante K1) ; ensuite notes, tâches, agenda. Pour Vocea
(`D:\TRAVAIL\VOCEA`) et Prunel (`D:\TRAVAIL\YEUX\Prunel`). Fonctionnement : `README.md`.

- Le propriétaire a la SLA : Vocea et Prunel sont ses moyens d'utiliser l'ordinateur. Nestor
  tourne dans son propre processus : une erreur ici ne doit jamais toucher la dictée.
- Toute confirmation doit marcher à la voix **et** avec un gros bouton. Ne jamais retirer
  la protection de la prise « ordinateur » sans qu'il le demande.
- Conversations, code, commentaires et textes : **français**. Python 3.12, `.venv`.
- Pas de nouvelle dépendance sans demander (`requirements.txt`).
- `config/appareils.yaml` contient les clés locales : personnel, jamais dans git ni dans un
  message. `logs/` reste aussi hors de git.
- Tests : `.venv\Scripts\python.exe -m pytest tests` (faux appareils, sans réseau).
  Toujours dire ce qui n'a pas été essayé sur les vrais appareils.
- **Local d'abord** : tout doit marcher sans Internet ; Google (Tasks, Agenda) n'est qu'une
  copie facultative. Les données personnelles (notes…) vont dans le dossier de l'utilisateur
  (`Documents\Nestor`), jamais dans le dépôt (il est public).
- Prunel ouvre les pages web de Nestor dans le navigateur : une seule interface, grands
  boutons pour le regard, tout visible sans défiler.
- L'interface WebSocket de la K1 (port 9999) n'est pas documentée : on ne fait que lire.
