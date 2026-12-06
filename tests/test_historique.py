"""Historique de la consommation : moyennes, périodes, énergie, page et adresses web."""

import http.client
import json
import threading

import pytest

import faux
from faux import CONFIG, fabrique_appareil, fabrique_imprimante
from nestor.historique import JOURS_MINUTES, Historique
from nestor.maison import Maison
from nestor.serveur import creer_serveur

T0 = 1_800_000_000 // 3600 * 3600        # un début d'heure


def test_moyenne_et_maximum_par_minute_et_par_heure():
    h = Historique(":memory:")
    h.noter({"tv": 10}, T0)
    h.noter({"tv": 20}, T0 + 15)
    h.noter({"tv": 60}, T0 + 70)                     # minute suivante, même heure
    courte = h.lire(["tv"], T0, T0 + 3600)
    assert courte["pas_s"] == 60
    assert courte["series"]["tv"] == [[T0, 15.0, 20.0], [T0 + 60, 60.0, 60.0]]
    assert courte["maximum_w"]["tv"] == 60.0
    longue = h.lire(["tv"], T0, T0 + 3 * 86400)
    assert longue["pas_s"] == 3600
    [[t, moyenne, maximum]] = longue["series"]["tv"]
    assert (t, maximum) == (T0, 60.0)
    assert moyenne == pytest.approx(30.0)


def test_energie_de_la_periode():
    h = Historique(":memory:")
    for minute in range(60):                         # 100 W pendant une heure = 0,1 kWh
        h.noter({"3d": 100}, T0 + minute * 60)
    assert h.lire(["3d"], T0, T0 + 3600)["energie_kwh"]["3d"] == pytest.approx(0.1)
    assert h.lire(["3d"], T0, T0 + 7 * 86400)["energie_kwh"]["3d"] == pytest.approx(0.1)


def test_prise_sans_mesure_et_periode_vide():
    h = Historique(":memory:")
    h.noter({"tv": 5}, T0)
    r = h.lire(["tv", "inconnue"], T0 + 86400, T0 + 2 * 86400)
    assert r["series"] == {"tv": [], "inconnue": []}
    assert r["energie_kwh"]["tv"] is None
    assert h.prises() == ["tv"]


def test_les_minutes_anciennes_sont_purgees_pas_les_heures():
    h = Historique(":memory:")
    h.noter({"tv": 5}, T0)
    plus_tard = T0 + (JOURS_MINUTES + 2) * 86400
    h.noter({"tv": 7}, plus_tard)
    assert h.lire(["tv"], T0, T0 + 3600)["series"]["tv"] == []          # minutes purgées
    assert h.lire(["tv"], T0, T0 + 3 * 86400)["series"]["tv"]           # heures gardées


def test_fichier_conserve_entre_deux_lancements(tmp_path):
    chemin = tmp_path / "donnees" / "historique.sqlite3"
    h = Historique(chemin)
    h.noter({"tv": 12}, T0)
    h.fermer()
    h = Historique(chemin)
    h.noter({"tv": 18}, T0 + 10)
    assert h.lire(["tv"], T0, T0 + 600)["series"]["tv"] == [[T0, 15.0, 18.0]]
    h.fermer()


def test_releve_enregistre_les_prises_qui_mesurent():
    h = Historique(":memory:")
    m = Maison(CONFIG, fabrique_appareil, fabrique_imprimante, historique=h)
    m.appareils["television"].allume = True
    m.appareils["galaxie"].watts = None               # module sans mesure
    m.appareils["chaine"].hors_ligne = True
    m.relever_tout()
    mesures = m.mesures()
    assert mesures["television"] == 85.0
    assert mesures["table-basse"] == 0.0               # éteinte : 0 W, gardé
    assert "galaxie" not in mesures and "chaine" not in mesures
    assert "lumiere" not in mesures                    # une ampoule n'est pas une prise
    assert "television" in h.prises()
    noms = [p["slug"] for p in m.prises_mesurees()]
    assert noms.index("television") < noms.index("ordinateur")      # ordre de la config


# ------------------------------------------------------------------ serveur

@pytest.fixture
def serveur():
    fabrique_imprimante.etat = dict(faux.ETAT_K1)
    h = Historique(":memory:")
    m = Maison(CONFIG, fabrique_appareil, fabrique_imprimante, historique=h)
    s = creer_serveur(m, 0)
    fil = threading.Thread(target=s.serve_forever, daemon=True)
    fil.start()
    yield m, h, s.server_address[1]
    s.shutdown()
    s.server_close()


def lire(port, chemin, entetes=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", chemin, headers=entetes or {})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def test_page_historique_servie_sans_rien_d_exterieur(serveur):
    _, _, port = serveur
    code, entetes, corps = lire(port, "/historique")
    assert code == 200
    assert entetes["Content-Type"].startswith("text/html")
    assert "default-src 'none'" in entetes["Content-Security-Policy"]
    texte = corps.decode("utf-8")
    assert "Consommation des prises" in texte
    assert "http://" not in texte.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in texte


def test_adresses_historique(serveur):
    m, h, port = serveur
    h.noter({"television": 40, "3d": 12}, T0)
    code, _, corps = lire(port, "/historique/prises")
    prises = json.loads(corps)["prises"]
    assert code == 200 and {"slug": "television", "nom": "télévision"} in prises
    code, _, corps = lire(port, f"/historique/donnees?prises=television,inconnue&debut={T0}&fin={T0 + 3600}")
    d = json.loads(corps)
    assert code == 200 and d["pas_s"] == 60
    assert list(d["series"]) == ["television"]          # prise inconnue ignorée
    assert d["series"]["television"] == [[T0, 40.0, 40.0]]


@pytest.mark.parametrize("requete", ["debut=10&fin=5", "debut=abc&fin=5", "debut=0&fin=99999999999"])
def test_periode_incorrecte_refusee(serveur, requete):
    _, _, port = serveur
    assert lire(port, "/historique/donnees?" + requete)[0] == 400


def test_historique_refuse_un_autre_hote(serveur):
    _, _, port = serveur
    assert lire(port, "/historique", {"Host": "exemple.com"})[0] == 403


@pytest.mark.parametrize("dit, slug", [("télé", "television"), ("K1", "3d"), ("ender", "3d")])
def test_page_d_une_prise_par_son_nom_dit(serveur, dit, slug):
    from urllib.parse import quote
    _, _, port = serveur
    code, entetes, _ = lire(port, "/historique?prise=" + quote(dit))
    assert code == 302 and entetes["Location"] == "/historique?prise=" + slug
    assert lire(port, "/historique?prise=" + slug)[0] == 200
    assert lire(port, "/historique?prise=inconnue")[0] == 200       # la page montre tout
