"""Appareils imbriqués : la prise 3D alimente la K1 et l'Ender."""

import faux
from faux import fabrique_appareil, fabrique_imprimante
from nestor.config import depuis_dict
from nestor.maison import Maison

CONFIG = depuis_dict({
    "appareils": [
        {"nom": "3D", "alias": ["prise 3D"], "protection": "si_consomme"},
        {"nom": "multiprise"},
        {"nom": "lampe bureau", "type": "ampoule", "alimente_par": "multiprise"},
    ],
    "imprimantes": [
        {"nom": "K1", "ip": "192.0.2.1", "alias": ["imprimante"], "alimente_par": "3D"},
        {"nom": "Ender", "type": "sans_reseau", "alias": ["ender 3"], "alimente_par": "3D"},
    ],
})


def maison(impression=False):
    fabrique_imprimante.etat = {**faux.ETAT_K1, "state": 1 if impression else 0,
                                "printProgress": 45 if impression else 0}
    m = Maison(CONFIG, fabrique_appareil, fabrique_imprimante)
    m.appareils["3d"].allume = True
    m.appareils["3d"].watts = 2.0          # au repos : sous le seuil de 4 W
    return m


def test_liens():
    m = maison()
    etat = m.etat_general()
    prise = next(a for a in etat["appareils"] if a["slug"] == "3d")
    assert prise["alimente"] == ["K1", "Ender"]
    assert all(p["alimente_par"] == "3D" for p in etat["imprimantes"])


def test_allumer_une_imprimante_allume_sa_prise():
    m = maison()
    m.appareils["3d"].allume = False
    r = m.phrase("allume l'Ender")
    assert r.ok and m.appareils["3d"].allume
    assert r.reponse == "3D allumée. Ender est alimentée."


def test_eteindre_une_imprimante_previent_pour_l_autre():
    m = maison()
    r = m.phrase("éteins la K1")
    assert r.confirmation == "Éteindre K1 coupe la 3D, qui alimente aussi Ender. Continuer ?"
    assert m.appareils["3d"].allume
    assert m.phrase("éteins la K1", confirme=True).ok and not m.appareils["3d"].allume


def test_eteindre_la_prise_pendant_une_impression():
    m = maison(impression=True)
    r = m.phrase("éteins la prise 3D")
    assert r.confirmation == "K1 est en train d'imprimer (45 %). Éteindre la 3D quand même ?"
    assert m.appareils["3d"].allume


def test_question_conso_cite_les_imprimantes():
    m = maison()
    m.appareils["3d"].watts = 18.0
    r = m.phrase("éteins la prise 3D")
    assert r.confirmation == "3D consomme 18 watts. L'éteindre (elle alimente K1 et Ender) ?"


def test_etat_imprimante_prise_coupee():
    m = maison()
    m.appareils["3d"].allume = False
    fabrique_imprimante.etat = None                 # sans courant, la K1 ne répond plus
    assert m.phrase("où en est l'impression").reponse == "K1 est éteinte : la 3D est coupée."


def test_imprimante_sans_reseau():
    m = maison()
    r = m.phrase("état de l'Ender")
    assert r.reponse == "Je ne peux pas interroger l'Ender. La 3D est allumée."


def test_consommation_d_une_imprimante():
    m = maison()
    m.appareils["3d"].watts = 18.0
    assert m.phrase("combien consomme la K1").reponse == "K1, par la 3D : 18 watts."


def test_appareil_sur_prise_eteinte():
    m = maison()
    m.appareils["multiprise"].allume = False
    r = m.phrase("allume la lampe bureau")
    assert r.ok and m.appareils["multiprise"].allume and m.appareils["lampe-bureau"].allume
