"""Prises et ampoules Tuya, pilotées sur le réseau local (tinytuya, sans passer par Internet).

Chaque appareil a un verrou : beaucoup d'appareils Tuya n'acceptent qu'une connexion à la fois.
La connexion est ouverte puis refermée à chaque ordre (pas de connexion permanente), pour
laisser l'application Smart Life fonctionner normalement à côté.
"""

from __future__ import annotations

import colorsys
import logging
import threading
import time

from .config import ConfigAppareil
from .texte import slug

log = logging.getLogger("nestor.appareils")

DELAI_CONNEXION = 3      # secondes
ESSAIS_CONNEXION = 2

# Points de données habituels d'une prise Tuya avec mesure (si le nuage ne les a pas donnés).
DPS_PRISE_DEFAUT = {
    "switch_1": {"dp": 1},
    "add_ele": {"dp": 17, "echelle": 3},      # kWh
    "cur_current": {"dp": 18, "echelle": 0},  # mA
    "cur_power": {"dp": 19, "echelle": 1},    # W
    "cur_voltage": {"dp": 20, "echelle": 1},  # V
}


class ErreurAppareil(Exception):
    """L'appareil ne répond pas ou refuse l'ordre."""


class Appareil:
    """Base commune : nom, protection, dernier état connu."""

    type = "appareil"

    def __init__(self, cfg: ConfigAppareil):
        self.cfg = cfg
        self.nom = cfg.nom
        self.slug = slug(cfg.nom)
        self.verrou = threading.Lock()
        self.dernier_etat: dict = {"en_ligne": None}
        self.date_etat = 0.0

    # --- à fournir par chaque type
    def _lire(self) -> dict:
        raise NotImplementedError

    def _allumer(self, allume: bool) -> None:
        raise NotImplementedError

    # --- commun
    def etat(self) -> dict:
        """Lit l'état sur l'appareil (et le garde en mémoire)."""
        with self.verrou:
            try:
                etat = self._lire()
                etat["en_ligne"] = True
            except ErreurAppareil as e:
                log.info("%s ne répond pas : %s", self.nom, e)
                etat = {"en_ligne": False}
            except Exception:
                # Une erreur imprévue de la bibliothèque ne doit pas arrêter les relevés.
                log.exception("%s : erreur en lisant l'état", self.nom)
                etat = {"en_ligne": False}
        self.dernier_etat = etat
        self.date_etat = time.time()
        return self.description()

    def allumer(self, allume: bool = True) -> dict:
        with self.verrou:
            try:
                self._allumer(allume)
            except ErreurAppareil:
                raise
            except Exception as e:
                log.exception("%s : erreur en envoyant l'ordre", self.nom)
                raise ErreurAppareil(str(e)) from e
        # On relit l'état réel : la réponse dit ce qui s'est vraiment passé.
        return self.etat()

    def description(self) -> dict:
        return {
            "nom": self.nom,
            "slug": self.slug,
            "type": self.type,
            "genre": self.cfg.genre,
            "protection": self.cfg.protection,
            "date_etat": self.date_etat,
            **self.dernier_etat,
        }


# ------------------------------------------------------------------ Tuya

def _reponse_valide(reponse) -> dict:
    if not isinstance(reponse, dict) or "dps" not in reponse:
        message = reponse.get("Error") if isinstance(reponse, dict) else repr(reponse)
        raise ErreurAppareil(str(message))
    return reponse["dps"]


class PriseTuya(Appareil):
    type = "prise"

    def __init__(self, cfg: ConfigAppareil):
        super().__init__(cfg)
        propres = cfg.dps or {}
        # Les points donnés par le nuage font foi : un module sans mesure (la galaxie) n'a pas
        # de « cur_power », et son point 19 peut être tout autre chose. Les valeurs habituelles
        # ne servent que si le nuage n'a rien donné.
        self.dps = dict(propres) if propres else dict(DPS_PRISE_DEFAUT)
        # Certaines prises appellent leur interrupteur « switch » au lieu de « switch_1 ».
        code_switch = "switch" if ("switch" in propres and "switch_1" not in propres) else "switch_1"
        self.dp_switch = str(self.dps[code_switch]["dp"])
        self._appareil = None

    def _tinytuya(self):
        if not self.cfg.ip:
            # Sans adresse, tinytuya chercherait l'appareil par diffusion (et lèverait une
            # erreur) : on dit simplement qu'il ne répond pas.
            raise ErreurAppareil("adresse inconnue (appareil absent lors de la recherche)")
        if self._appareil is None:
            import tinytuya
            self._appareil = tinytuya.OutletDevice(
                self.cfg.id, self.cfg.ip, self.cfg.cle, version=self.cfg.version,
                connection_timeout=DELAI_CONNEXION, connection_retry_limit=ESSAIS_CONNEXION,
                connection_retry_delay=0.5,
            )
        return self._appareil

    def _mesure(self, dps: dict, code: str):
        info = self.dps.get(code)
        if not info or str(info["dp"]) not in dps:
            return None
        valeur = dps[str(info["dp"])]
        if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
            return None
        return valeur / (10 ** int(info.get("echelle", 0)))

    def _lire(self) -> dict:
        dps = _reponse_valide(self._tinytuya().status())
        return {
            "allume": bool(dps.get(self.dp_switch)),
            "puissance_w": self._mesure(dps, "cur_power"),
            "tension_v": self._mesure(dps, "cur_voltage"),
            "courant_ma": self._mesure(dps, "cur_current"),
            "energie_kwh": self._mesure(dps, "add_ele"),
        }

    def _allumer(self, allume: bool) -> None:
        reponse = self._tinytuya().set_value(int(self.dp_switch), bool(allume))
        if isinstance(reponse, dict) and "Error" in reponse:
            raise ErreurAppareil(reponse["Error"])


class AmpouleTuya(Appareil):
    type = "ampoule"

    def __init__(self, cfg: ConfigAppareil):
        super().__init__(cfg)
        self._appareil = None

    def _tinytuya(self):
        if not self.cfg.ip:
            raise ErreurAppareil("adresse inconnue (appareil absent lors de la recherche)")
        if self._appareil is None:
            import tinytuya
            self._appareil = tinytuya.BulbDevice(
                self.cfg.id, self.cfg.ip, self.cfg.cle, version=self.cfg.version,
                connection_timeout=DELAI_CONNEXION, connection_retry_limit=ESSAIS_CONNEXION,
                connection_retry_delay=0.5,
            )
        return self._appareil

    @staticmethod
    def _verifier(reponse):
        if isinstance(reponse, dict) and "Error" in reponse:
            raise ErreurAppareil(reponse["Error"])
        return reponse

    def _lire(self) -> dict:
        a = self._tinytuya()
        _reponse_valide(a.status())
        etat = self._verifier(a.state())
        maxi = a.dpset.get("value_max") or 1000
        lum = etat.get("brightness")
        temp = etat.get("colourtemp")
        couleur = None
        luminosite = round(lum * 100 / maxi) if isinstance(lum, int) else None
        if etat.get("mode") == "colour" and etat.get("colour"):
            try:
                couleur = "#%02x%02x%02x" % tuple(int(c) for c in a.colour_rgb())
                # En couleur, la puissance est la « valeur » de la couleur, pas la luminosité
                # du blanc.
                luminosite = round(a.colour_hsv()[2] * 100)
            except Exception:
                couleur = None
        return {
            "allume": bool(etat.get("switch")),
            "mode": {"white": "blanc", "colour": "couleur"}.get(etat.get("mode"), etat.get("mode")),
            "luminosite": luminosite,
            "temperature": round(temp * 100 / maxi) if isinstance(temp, int) else None,
            "couleur": couleur,
        }

    def _allumer(self, allume: bool) -> None:
        a = self._tinytuya()
        self._verifier(a.turn_on() if allume else a.turn_off())

    def regler_luminosite(self, pourcent: int) -> dict:
        pourcent = max(0, min(100, int(pourcent)))
        with self.verrou:
            a = self._tinytuya()
            if pourcent == 0:
                self._verifier(a.turn_off())
            else:
                self._verifier(a.turn_on())
                # en dessous de 1 % l'ampoule refuse la valeur : on garde au moins 1 %.
                self._verifier(a.set_brightness_percentage(max(1, pourcent)))
        return self.etat()

    def puissance_connue(self) -> int:
        """Dernière puissance connue en % (lue maintenant si on ne la connaît pas encore).
        Une ampoule éteinte donne encore sa puissance d'avant : c'est celle que l'on garde."""
        if self.dernier_etat.get("luminosite") is None:
            self.etat()
        return int(self.dernier_etat.get("luminosite") or 100)

    def regler_couleur(self, rgb: tuple[int, int, int]) -> dict:
        """Allume dans cette couleur, à la dernière puissance connue (« lumière en jaune »)."""
        h, s, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        v = max(1, self.puissance_connue()) / 100
        with self.verrou:
            self._verifier(self._tinytuya().set_hsv(h, s, v))
        return self.etat()

    def regler_blanc(self, temperature: int, luminosite: int | None = None) -> dict:
        """temperature : 0 = blanc chaud, 100 = blanc froid (en %). Puissance : la dernière."""
        if luminosite is None:
            luminosite = self.puissance_connue()
        with self.verrou:
            a = self._tinytuya()
            self._verifier(a.set_white_percentage(max(1, int(luminosite)), int(temperature)))
        return self.etat()


def creer(cfg: ConfigAppareil) -> Appareil:
    if cfg.type == "ampoule":
        return AmpouleTuya(cfg)
    return PriseTuya(cfg)
