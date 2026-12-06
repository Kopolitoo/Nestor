"""Faux appareils pour les tests : aucun réseau, aucune clé."""

from nestor.appareils import AmpouleTuya, ErreurAppareil, PriseTuya
from nestor.config import ConfigAppareil, ConfigImprimante, depuis_dict
from nestor.imprimantes import ImprimanteCreality, ImprimanteSansReseau


class FaussePrise(PriseTuya):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.allume = False
        self.watts = 85.0
        self.hors_ligne = False
        self.ordres = []

    def _lire(self):
        if self.hors_ligne:
            raise ErreurAppareil("hors ligne")
        watts = self.watts if (self.allume or self.watts is None) else 0.0
        return {"allume": self.allume, "puissance_w": watts,
                "tension_v": 230.0, "courant_ma": 370, "energie_kwh": 1.2}

    def _allumer(self, allume):
        if self.hors_ligne:
            raise ErreurAppareil("hors ligne")
        self.ordres.append(allume)
        self.allume = allume


class FausseAmpoule(AmpouleTuya):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.allume, self.lum, self.mode, self.rgb, self.temp = False, 50, "blanc", None, 50

    def _lire(self):
        return {"allume": self.allume, "mode": self.mode, "luminosite": self.lum,
                "temperature": self.temp,
                "couleur": "#%02x%02x%02x" % self.rgb if self.rgb else None}

    def _allumer(self, allume):
        self.allume = allume

    def regler_luminosite(self, pourcent):
        self.allume, self.lum = pourcent > 0, max(1, pourcent) if pourcent else self.lum
        return self.etat()

    def regler_couleur(self, rgb):
        self.allume, self.mode, self.rgb = True, "couleur", tuple(rgb)
        return self.etat()

    def regler_blanc(self, temperature, luminosite=None):
        self.allume, self.mode, self.temp = True, "blanc", temperature
        return self.etat()


def fabrique_appareil(cfg: ConfigAppareil):
    return FausseAmpoule(cfg) if cfg.type == "ampoule" else FaussePrise(cfg)


ETAT_K1 = {"state": 0, "printProgress": 0, "nozzleTemp": "19.03", "bedTemp0": "18.7",
           "printFileName": "", "printLeftTime": 0, "lightSw": 1, "model": "K1"}


def fabrique_imprimante(cfg: ConfigImprimante):
    if cfg.type == "sans_reseau":
        return ImprimanteSansReseau(cfg)
    def lecteur(ip):
        if fabrique_imprimante.etat is None:          # imprimante éteinte : ne répond pas
            raise OSError("pas de réponse")
        return dict(fabrique_imprimante.etat)
    return ImprimanteCreality(cfg, lecteur=lecteur)


fabrique_imprimante.etat = dict(ETAT_K1)


CONFIG = depuis_dict({
    "appareils": [
        {"nom": "lumière", "type": "ampoule", "alias": ["lampe", "ampoule"]},
        {"nom": "lampe du salon", "type": "ampoule", "alias": ["salon"]},
        {"nom": "télévision", "alias": ["télé", "tv"]},
        {"nom": "table basse"},
        {"nom": "galaxie", "alias": ["galaxy"]},
        {"nom": "chaîne", "alias": ["chaîne hifi", "hifi"]},
        {"nom": "3D", "alias": ["trois d", "prise 3d"], "protection": "si_consomme"},
        {"nom": "radiateur", "genre": "m", "protection": "confirmer"},
        {"nom": "ordinateur", "genre": "m", "alias": ["pc"], "protection": "interdit",
         "avertissement": "Elle alimente peut-être l'ordinateur lui-même."},
    ],
    "imprimantes": [
        {"nom": "K1", "ip": "192.0.2.1", "alias": ["imprimante"], "prise": "3D"},
        {"nom": "Ender", "type": "sans_reseau", "alias": ["ender 3"], "alimente_par": "3D"},
    ],
})
