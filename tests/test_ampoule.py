"""La vraie logique d'AmpouleTuya, avec une fausse ampoule tinytuya qui note les ordres reçus."""

import pytest

from nestor.appareils import AmpouleTuya
from nestor.config import ConfigAppareil


class FausseTinytuya:
    def __init__(self, allume=False, mode="white", lum=400, hsv=(0.0, 0.0, 0.4)):
        self.dpset = {"value_max": 1000}
        self.allume, self.mode, self.lum, self.hsv = allume, mode, lum, hsv
        self.ordres = []

    def status(self):
        return {"dps": {"20": self.allume}}

    def state(self):
        return {"switch": self.allume, "mode": self.mode, "brightness": self.lum,
                "colourtemp": 500, "colour": "x" if self.mode == "colour" else None}

    def colour_rgb(self):
        return (255, 210, 0)

    def colour_hsv(self):
        return self.hsv

    def turn_on(self):
        self.ordres.append("allumer")
        self.allume = True

    def turn_off(self):
        self.ordres.append("eteindre")
        self.allume = False

    def set_brightness_percentage(self, p):
        self.ordres.append(("luminosite", p))
        self.lum = p * 10

    def set_hsv(self, h, s, v):
        self.ordres.append(("hsv", round(h, 3), round(s, 3), round(v, 3)))
        self.allume, self.mode, self.hsv = True, "colour", (h, s, v)

    def set_white_percentage(self, lum, temp):
        self.ordres.append(("blanc", lum, temp))
        self.allume, self.mode, self.lum = True, "white", lum * 10


def ampoule(**kw):
    a = AmpouleTuya(ConfigAppareil(nom="lumière", type="ampoule", ip="192.0.2.1"))
    a._appareil = FausseTinytuya(**kw)
    return a


def test_luminosite_ampoule_eteinte_l_allume():
    a = ampoule(allume=False)
    etat = a.regler_luminosite(50)
    assert a._appareil.ordres == ["allumer", ("luminosite", 50)]
    assert etat["allume"] and etat["luminosite"] == 50


def test_couleur_ampoule_eteinte_garde_la_derniere_puissance():
    a = ampoule(allume=False, mode="white", lum=400)     # éteinte, dernière puissance 40 %
    etat = a.regler_couleur((255, 210, 0))               # jaune
    ordre = a._appareil.ordres[-1]
    assert ordre[0] == "hsv" and ordre[3] == 0.4          # à 40 %, pas à pleine puissance
    assert etat["allume"] and etat["mode"] == "couleur" and etat["luminosite"] == 40


def test_couleur_depuis_une_couleur_garde_sa_puissance():
    a = ampoule(allume=True, mode="colour", hsv=(0.6, 1.0, 0.2))   # bleu à 20 %
    a.etat()
    assert a.dernier_etat["luminosite"] == 20
    a.regler_couleur((255, 0, 0))
    assert a._appareil.ordres[-1] == ("hsv", 0.0, 1.0, 0.2)


def test_blanc_garde_la_derniere_puissance():
    a = ampoule(allume=False, mode="colour", hsv=(0.6, 1.0, 0.3))
    a.regler_blanc(0)
    assert a._appareil.ordres[-1] == ("blanc", 30, 0)


@pytest.mark.parametrize("pourcent, attendu", [(0, ["eteindre"]), (100, ["allumer", ("luminosite", 100)])])
def test_luminosite_bornes(pourcent, attendu):
    a = ampoule(allume=True)
    a.regler_luminosite(pourcent)
    assert a._appareil.ordres == attendu
