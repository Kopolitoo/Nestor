"""Dates dites en français."""

from datetime import datetime

import pytest

from nestor.dates import comprendre, dire, extraire

# Dimanche 6 décembre 2026, 10 h 00
MAINTENANT = datetime(2026, 12, 6, 10, 0)


@pytest.mark.parametrize("phrase,attendu", [
    ("demain à 10 heures", datetime(2026, 12, 7, 10, 0)),
    ("demain à 10h30", datetime(2026, 12, 7, 10, 30)),
    ("Demain, à dix heures et demie.", datetime(2026, 12, 7, 10, 30)),
    ("demain matin", datetime(2026, 12, 7, 9, 0)),
    ("demain", datetime(2026, 12, 7, 9, 0)),
    ("après-demain à 14 h", datetime(2026, 12, 8, 14, 0)),
    ("ce soir", datetime(2026, 12, 6, 19, 0)),
    ("cet après-midi", datetime(2026, 12, 6, 14, 0)),
    ("aujourd'hui à 15:45", datetime(2026, 12, 6, 15, 45)),
    ("à 14 heures", datetime(2026, 12, 6, 14, 0)),
    ("à 8 heures", datetime(2026, 12, 7, 8, 0)),            # déjà passé : demain
    ("à 8 heures du soir", datetime(2026, 12, 6, 20, 0)),
    ("à midi", datetime(2026, 12, 6, 12, 0)),
    ("lundi", datetime(2026, 12, 7, 9, 0)),
    ("lundi prochain à 9 h", datetime(2026, 12, 7, 9, 0)),
    ("dimanche", datetime(2026, 12, 13, 9, 0)),             # aujourd'hui dimanche : le suivant
    ("mardi soir", datetime(2026, 12, 8, 19, 0)),
    ("le 15 décembre à 14 h 30", datetime(2026, 12, 15, 14, 30)),
    ("le 15", datetime(2026, 12, 15, 9, 0)),
    ("le 3", datetime(2027, 1, 3, 9, 0)),                    # déjà passé : le mois prochain
    ("le 3 janvier", datetime(2027, 1, 3, 9, 0)),
    ("le 1er mars 2027 à 11h", datetime(2027, 3, 1, 11, 0)),
    ("le 20/12 à 18h", datetime(2026, 12, 20, 18, 0)),
    ("jeudi 10 décembre", datetime(2026, 12, 10, 9, 0)),
    ("dans 2 heures", datetime(2026, 12, 6, 12, 0)),
    ("dans une heure", datetime(2026, 12, 6, 11, 0)),
    ("dans un quart d'heure", datetime(2026, 12, 6, 10, 15)),
    ("dans une demi-heure", datetime(2026, 12, 6, 10, 30)),
    ("dans 20 minutes", datetime(2026, 12, 6, 10, 20)),
    ("dans 3 jours", datetime(2026, 12, 9, 10, 0)),
    ("dans une semaine", datetime(2026, 12, 13, 10, 0)),
    ("à 9 heures moins le quart", datetime(2026, 12, 7, 8, 45)),
])
def test_comprendre(phrase, attendu):
    assert comprendre(phrase, MAINTENANT) == attendu


@pytest.mark.parametrize("phrase", ["", "appeler le déménageur", "le 32 décembre", "bientôt",
                                    "demain ou après", "à 25 heures"])
def test_pas_une_date(phrase):
    assert comprendre(phrase, MAINTENANT) is None


def test_extraire():
    assert extraire("appeler le déménageur demain à 10 heures", MAINTENANT) == \
        ("appeler le déménageur", datetime(2026, 12, 7, 10, 0))
    assert extraire("résilier la box", MAINTENANT) == ("résilier la box", None)
    assert extraire("passer à la poste lundi", MAINTENANT) == \
        ("passer à la poste", datetime(2026, 12, 7, 9, 0))


def test_dire():
    assert dire(datetime(2026, 12, 7, 10, 0), MAINTENANT) == "demain (lundi 7 décembre) à 10 h"
    assert dire(datetime(2026, 12, 6, 14, 30), MAINTENANT) == "aujourd'hui à 14 h 30"
    assert dire(datetime(2027, 1, 3, 9, 0), MAINTENANT) == "dimanche 3 janvier 2027 à 9 h"
