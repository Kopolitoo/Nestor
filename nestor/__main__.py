"""Lancer le service : python -m nestor [--console] [--port N] [--ouvrir]"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser
from logging.handlers import RotatingFileHandler

from . import __version__, config
from .historique import Historique
from .maison import Maison
from .notes import Carnet
from .agenda import Agenda
from .google_taches import Google
from .rappels import Rappels
from .reglages import Reglages
from .serveur import creer_serveur


def preparer_journal(console: bool) -> None:
    dossier = config.RACINE / "logs"
    dossier.mkdir(exist_ok=True)
    gestionnaires = [RotatingFileHandler(dossier / "nestor.log", maxBytes=1_000_000,
                                         backupCount=3, encoding="utf-8")]
    if console:
        gestionnaires.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, handlers=gestionnaires,
                        format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    # tinytuya est très bavard en niveau INFO.
    logging.getLogger("tinytuya").setLevel(logging.WARNING)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="nestor", description="Nestor, l'assistant local (domotique, notes…)")
    parser.add_argument("--console", action="store_true", help="journal visible à l'écran")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--ouvrir", action="store_true",
                        help="ouvre la page de Nestor dans le navigateur (lance Nestor s'il ne tourne pas)")
    args = parser.parse_args(argv)

    preparer_journal(args.console)
    log = logging.getLogger("nestor")
    cfg = config.charger()
    port = args.port or cfg.port
    if not cfg.appareils and not cfg.imprimantes:
        log.warning("Aucun appareil : lancez d'abord outils\\recuperer_cles.bat "
                    "(fichier attendu : %s)", config.FICHIER)

    try:
        carnet = Carnet()            # Documents\Nestor\Notes (créé la première fois)
    except OSError:
        log.exception("Dossier des notes inaccessible : notes désactivées")
        carnet = None
    try:
        agenda = Agenda()            # Documents\Nestor\Agenda
    except OSError:
        log.exception("Dossier de l'agenda inaccessible : agenda désactivé")
        agenda = None
    google = Google(carnet, agenda=agenda) if carnet is not None else None
    historique = Historique(config.RACINE / "donnees" / "historique.sqlite3")
    maison = Maison(cfg, historique=historique)
    try:
        serveur = creer_serveur(maison, port, reglages=Reglages(maison, config.FICHIER),
                                carnet=carnet, google=google, agenda=agenda)
    except OSError:
        # Port déjà pris : Nestor tourne sans doute déjà (une seule instance).
        log.warning("Le port %s est déjà utilisé : Nestor tourne sans doute déjà.", port)
        if args.ouvrir:
            webbrowser.open(f"http://127.0.0.1:{port}/")
            return 0
        return 1

    log.info("Nestor %s démarre sur http://127.0.0.1:%s (%d appareils, %d imprimantes)",
             __version__, port, len(maison.appareils), len(maison.imprimantes))
    maison.demarrer_releves()
    rappels = Rappels(carnet, port, agenda=agenda) if carnet is not None else None
    if rappels:
        rappels.demarrer()          # notifications Windows à l'heure des tâches
    if google:
        google.demarrer()           # synchro Google Tasks (seulement une fois connecté)
    if args.ouvrir:
        # Après le démarrage du serveur : la page répond aussitôt.
        threading.Timer(0.5, webbrowser.open, (f"http://127.0.0.1:{port}/",)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        maison.arreter()
        if rappels:
            rappels.arreter()
        if google:
            google.arreter()
        serveur.server_close()
        historique.fermer()
        log.info("Nestor arrêté")
    return 0


if __name__ == "__main__":
    sys.exit(main())
