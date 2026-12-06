"""Historique de la consommation des prises qui la mesurent.

Chaque relevé automatique (toutes les 15 s) ajoute la puissance de chaque prise qui répond
et donne une mesure. On ne garde pas chaque relevé, mais des moyennes :
  - par minute, pendant JOURS_MINUTES jours (graphiques précis sur les courtes périodes) ;
  - par heure, sans limite de durée (une année = 8 760 lignes par prise).
La base est un fichier SQLite (module standard, aucune dépendance) dans donnees/, hors de
git : c'est la vie de la maison, personnelle.

La moyenne est mise à jour à chaque relevé (« moyenne courante ») : rien n'est gardé en
mémoire, un redémarrage de Nestor ne perd rien. L'énergie d'une période est la somme des
moyennes × la durée de chaque tranche (une tranche sans relevé, Nestor arrêté, ne compte pas).
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

JOURS_MINUTES = 31                 # durée de conservation des moyennes par minute
SEUIL_MINUTES_S = 36 * 3600        # au-delà de 36 h affichées : moyennes par heure
PURGE_TOUTES_LES_S = 3600

TABLES = {"minute": 60, "heure": 3600}


class Historique:
    def __init__(self, chemin: Path | str):
        self.chemin = Path(chemin)
        if str(chemin) != ":memory:":
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self._verrou = threading.Lock()
        self._db = sqlite3.connect(str(chemin), check_same_thread=False)
        with self._verrou, self._db:
            for table in TABLES:
                self._db.execute(
                    f"CREATE TABLE IF NOT EXISTS {table} ("
                    " prise TEXT NOT NULL, t INTEGER NOT NULL,"
                    " moyenne REAL NOT NULL, maximum REAL NOT NULL, n INTEGER NOT NULL,"
                    " PRIMARY KEY (prise, t))")
        self._derniere_purge = 0.0

    def fermer(self) -> None:
        with self._verrou:
            self._db.close()

    # ------------------------------------------------------------ écriture
    def noter(self, mesures: dict[str, float], instant: float | None = None) -> None:
        """mesures : {slug de la prise: watts}. Un seul enregistrement pour tout le relevé."""
        if not mesures:
            return
        instant = time.time() if instant is None else instant
        with self._verrou, self._db:
            for table, pas in TABLES.items():
                debut = int(instant // pas * pas)
                for prise, watts in mesures.items():
                    w = float(watts)
                    self._db.execute(
                        f"INSERT INTO {table} (prise, t, moyenne, maximum, n) VALUES (?, ?, ?, ?, 1)"
                        " ON CONFLICT (prise, t) DO UPDATE SET"
                        " moyenne = (moyenne * n + excluded.moyenne) / (n + 1),"
                        " maximum = MAX(maximum, excluded.maximum),"
                        " n = n + 1",
                        (prise, debut, w, w))
            if instant - self._derniere_purge >= PURGE_TOUTES_LES_S:
                self._derniere_purge = instant
                limite = instant - JOURS_MINUTES * 86400
                self._db.execute("DELETE FROM minute WHERE t < ?", (int(limite),))

    def renommer(self, ancien: str, nouveau: str) -> None:
        """Une prise renommée (donc un autre slug) garde ses mesures."""
        if ancien == nouveau:
            return
        with self._verrou, self._db:
            for table in TABLES:
                # Tranches déjà présentes sous le nouveau nom : on garde celles-là.
                self._db.execute(f"UPDATE OR IGNORE {table} SET prise = ? WHERE prise = ?",
                                 (nouveau, ancien))
                self._db.execute(f"DELETE FROM {table} WHERE prise = ?", (ancien,))

    # ------------------------------------------------------------ lecture
    def prises(self) -> list[str]:
        """Les prises qui ont au moins une mesure enregistrée."""
        with self._verrou:
            lignes = self._db.execute("SELECT DISTINCT prise FROM heure ORDER BY prise").fetchall()
        return [l[0] for l in lignes]

    def lire(self, prises: list[str], debut: float, fin: float) -> dict:
        """Les mesures de [debut, fin[ : par minute si la période est courte, sinon par heure.

        Renvoie {"pas_s": 60|3600, "series": {slug: [[t, moyenne, maximum], ...]},
        "energie_kwh": {slug: kWh}, "moyenne_w": {...}, "maximum_w": {...}}.
        """
        duree = max(0.0, fin - debut)
        table = "minute" if duree <= SEUIL_MINUTES_S else "heure"
        pas = TABLES[table]
        debut_tranche = int(debut // pas * pas)
        resultat = {"pas_s": pas, "series": {}, "energie_kwh": {}, "moyenne_w": {},
                    "maximum_w": {}}
        with self._verrou:
            for prise in prises:
                lignes = self._db.execute(
                    f"SELECT t, moyenne, maximum FROM {table}"
                    " WHERE prise = ? AND t >= ? AND t < ? ORDER BY t",
                    (prise, debut_tranche, int(fin))).fetchall()
                points = [[t, round(m, 2), round(x, 2)] for t, m, x in lignes]
                resultat["series"][prise] = points
                if points:
                    wh = sum(p[1] for p in points) * pas / 3600
                    resultat["energie_kwh"][prise] = round(wh / 1000, 4)
                    resultat["moyenne_w"][prise] = round(sum(p[1] for p in points) / len(points), 2)
                    resultat["maximum_w"][prise] = max(p[2] for p in points)
                else:
                    resultat["energie_kwh"][prise] = None
                    resultat["moyenne_w"][prise] = None
                    resultat["maximum_w"][prise] = None
        return resultat
