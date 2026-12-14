import http.client
import json
import threading

import pytest

import faux
from faux import CONFIG, fabrique_appareil, fabrique_imprimante
from nestor.maison import Maison
from nestor.serveur import creer_serveur


@pytest.fixture
def serveur():
    fabrique_imprimante.etat = dict(faux.ETAT_K1)
    m = Maison(CONFIG, fabrique_appareil, fabrique_imprimante)
    s = creer_serveur(m, 0)          # port libre choisi par Windows
    fil = threading.Thread(target=s.serve_forever, daemon=True)
    fil.start()
    yield m, s.server_address[1]
    s.shutdown()
    s.server_close()


def appel(port, methode, chemin, corps=None, entetes=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"X-Nestor": "1", "Content-Type": "application/json"}
    h.update(entetes or {})
    c.request(methode, chemin, body=json.dumps(corps) if corps is not None else None, headers=h)
    r = c.getresponse()
    return r.status, json.loads(r.read().decode("utf-8"))


def test_sante_et_etat(serveur):
    _, port = serveur
    assert appel(port, "GET", "/sante")[1]["ok"]
    code, donnees = appel(port, "GET", "/etat")
    assert code == 200
    assert [a["slug"] for a in donnees["appareils"]][:3] == ["lumiere", "lampe-du-salon",
                                                             "television"]
    assert donnees["imprimantes"][0]["slug"] == "k1"


def test_phrase(serveur):
    m, port = serveur
    code, r = appel(port, "POST", "/phrase", {"texte": "allume la télé"})
    assert code == 200 and r["ok"] and r["reponse"] == "Télévision allumée."
    assert r["etat"]["allume"] is True


def test_ordre_bouton_et_confirmation(serveur):
    m, port = serveur
    m.appareils["3d"].allume = True
    _, r = appel(port, "POST", "/appareils/3d/eteindre", {})
    assert r["confirmation"] == "3D consomme 85 watts. L'éteindre (elle alimente K1 et Ender) ?" and m.appareils["3d"].allume
    _, r = appel(port, "POST", "/appareils/3d/eteindre", {"confirme": True})
    assert r["ok"] and not m.appareils["3d"].allume


def test_nom_avec_accents_dans_l_adresse(serveur):
    _, port = serveur
    code, r = appel(port, "POST", "/appareils/table-basse/allumer", {})
    assert code == 200 and r["ok"]
    code, r = appel(port, "GET", "/appareils/t%C3%A9l%C3%A9")       # « télé » (alias)
    assert code == 200 and r["etat"]["slug"] == "television"


def test_en_tete_obligatoire(serveur):
    m, port = serveur
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("POST", "/phrase", body=json.dumps({"texte": "allume la télé"}),
              headers={"Content-Type": "application/json"})
    assert c.getresponse().status == 403
    assert not m.appareils["television"].allume


def test_hote_etranger_refuse(serveur):
    _, port = serveur
    code, _ = appel(port, "GET", "/etat", entetes={"Host": "mechant.example:80"})
    assert code == 403


def test_comprendre_et_listes(serveur):
    m, port = serveur
    _, r = appel(port, "POST", "/comprendre", {"texte": "salon à 20 %"})
    assert r["compris"] and r["intention"] == {"action": "luminosite", "cible": "lampe-du-salon",
                                               "valeur": 20}
    assert not m.appareils["lampe-du-salon"].allume          # rien n'a été exécuté
    _, r = appel(port, "GET", "/listes")
    assert "salon" in r["ampoules"]


def test_inconnus(serveur):
    _, port = serveur
    assert appel(port, "POST", "/appareils/frigo/allumer", {})[0] == 404
    assert appel(port, "GET", "/nulle-part")[0] == 404


def test_ancien_entete_x_maison_accepte(serveur):
    # Vocea et Prunel envoyaient « X-Maison: 1 » avant le renommage en Nestor.
    _, port = serveur
    code, r = appel(port, "POST", "/phrase", {"texte": "allume la télé"},
                    {"X-Nestor": "", "X-Maison": "1"})
    assert code == 200 and r["ok"]


def test_sans_entete_refuse(serveur):
    _, port = serveur
    code, _ = appel(port, "POST", "/phrase", {"texte": "allume la télé"}, {"X-Nestor": ""})
    assert code == 403


def test_mot_cle_nestor_retire(serveur):
    _, port = serveur
    code, r = appel(port, "POST", "/phrase", {"texte": "Nestor, allume la télé"})
    assert code == 200 and r["reponse"] == "Télévision allumée."


def test_icone_de_l_onglet(serveur):
    _, port = serveur
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", "/favicon.ico")
    r = c.getresponse()
    corps = r.read()
    assert r.status == 200
    assert r.getheader("Content-Type") == "image/x-icon"
    assert corps[:4] == b"\x00\x00\x01\x00"      # en-tête d'un fichier .ico
