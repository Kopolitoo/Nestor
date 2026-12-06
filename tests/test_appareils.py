import pytest

from nestor.appareils import AmpouleTuya, ErreurAppareil, PriseTuya
from nestor.config import ConfigAppareil


@pytest.mark.parametrize("classe", [PriseTuya, AmpouleTuya])
def test_sans_adresse_ne_repond_pas(classe):
    """Un appareil absent lors de la recherche (adresse vide) ne doit rien faire planter."""
    a = classe(ConfigAppareil(nom="laser", type="prise", id="x", cle="y", ip=""))
    assert a.etat()["en_ligne"] is False
    with pytest.raises(ErreurAppareil):
        a.allumer(True)


def test_module_sans_mesure():
    """La galaxie (module USB) : le nuage ne donne pas cur_power -> pas de consommation."""
    p = PriseTuya(ConfigAppareil(nom="galaxie", type="prise",
                                 dps={"switch_1": {"dp": 1}, "countdown_1": {"dp": 9}}))
    assert p._mesure({"1": True, "19": "texte"}, "cur_power") is None
    assert p.dp_switch == "1"


def test_mesure_avec_echelle():
    p = PriseTuya(ConfigAppareil(nom="télé", type="prise",
                                 dps={"switch_1": {"dp": 1}, "cur_power": {"dp": 19, "echelle": 1}}))
    assert p._mesure({"19": 76}, "cur_power") == 7.6


def test_erreur_imprevue_devient_hors_ligne():
    a = PriseTuya(ConfigAppareil(nom="télé", type="prise", ip="192.0.2.9"))

    def plante():
        raise RuntimeError("imprévu")
    a._lire = plante
    assert a.etat()["en_ligne"] is False
