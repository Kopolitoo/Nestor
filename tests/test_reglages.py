"""Pages web Maison et réglages : écriture de config/appareils.yaml, rechargement, sécurité."""

import http.client
import json
import threading
import time

import pytest
import yaml

from faux import fabrique_appareil, fabrique_imprimante
from nestor import config
from nestor.historique import Historique
from nestor.maison import Maison
from nestor.reglages import Reglages
from nestor.serveur import creer_serveur

CLE = "CLESECRETE0123456"
ID = "IDSECRETAPPAREIL01"

FICHIER_DEPART = {
    "serveur": {"port": 8765},
    "appareils": [
        {"nom": "lumière", "type": "ampoule", "alias": ["lampe"], "id": ID + "L", "cle": CLE + "L",
         "ip": "192.0.2.10", "version": 3.5, "dps": {"switch_led": {"dp": 20}}},
        {"nom": "3D", "type": "prise", "alias": ["trois d"], "protection": "si_consomme",
         "seuil_w": 4, "id": ID + "3", "cle": CLE + "3", "ip": "192.0.2.16",
         "dps": {"switch_1": {"dp": 1}, "cur_power": {"dp": 19, "echelle": 1}}},
        {"nom": "ordinateur", "type": "prise", "genre": "m", "alias": ["ordi", "pc"],
         "protection": "interdit", "avertissement": "Elle alimente l'ordinateur lui-même.",
         "id": ID + "O", "cle": CLE + "O", "nom_smart_life": "ordi", "ip": "192.0.2.13"},
        {"nom": "radiateur", "type": "prise", "genre": "m", "protection": "interdit",
         "id": ID + "R", "cle": CLE + "R", "ip": "192.0.2.14", "reglage_perso": "gardé"},
        {"nom": "télévision", "type": "prise", "alias": ["télé"], "id": ID + "T",
         "cle": CLE + "T", "ip": "192.0.2.20"},
    ],
    "imprimantes": [
        {"nom": "K1", "type": "creality_ws", "ip": "192.0.2.6", "prise": "3D"},
        {"nom": "Ender", "type": "sans_reseau", "alimente_par": "trois d"},
    ],
}

NUAGE = [
    # Déjà connue : sa clé a changé (appareil réappairé).
    {"id": ID + "T", "cle": "NOUVELLECLETELE00", "nom_app": "télé", "categorie": "cz",
     "produit": "Smart Plug", "dps": {"switch_1": {"dp": 1, "echelle": 0}}},
    # Nouvelle.
    {"id": "IDNOUVEAU000000001", "cle": "CLENOUVELLE000001", "nom_app": "bouilloire",
     "categorie": "cz", "produit": "Smart Plug", "dps": {"switch_1": {"dp": 1, "echelle": 0}}},
]


def faux_nuage(code, montrer_qr, journal, annule):
    assert code == "ab12cd"
    montrer_qr("tuyaSmart--qrLogin?token=xyz")
    journal("Connecté. Lecture des appareils…")
    return [dict(n) for n in NUAGE]


def fausse_recherche(appareils, journal, exclure=()):
    fausse_recherche.exclure = list(exclure)
    for a in appareils:
        if a["id"] == "IDNOUVEAU000000001":
            a["ip"], a["version"] = "192.0.2.30", 3.4
        else:
            a["version"] = 3.5


@pytest.fixture
def maison_reglages(tmp_path):
    fichier = tmp_path / "config" / "appareils.yaml"
    fichier.parent.mkdir()
    fichier.write_text(yaml.safe_dump(FICHIER_DEPART, allow_unicode=True), encoding="utf-8")
    historique = Historique(":memory:")
    m = Maison(config.charger(fichier), fabrique_appareil, fabrique_imprimante,
               historique=historique)
    r = Reglages(m, fichier, lire_nuage=faux_nuage, rechercher=fausse_recherche,
                 image_qr=lambda contenu: "data:image/png;base64,AAAA")
    return m, r, fichier


@pytest.fixture
def serveur(maison_reglages):
    m, r, fichier = maison_reglages
    s = creer_serveur(m, 0, reglages=r)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield m, r, fichier, s.server_address[1]
    s.shutdown()
    s.server_close()


def appel(port, methode, chemin, corps=None, entetes=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"X-Nestor": "1", "Content-Type": "application/json"}
    h.update(entetes or {})
    c.request(methode, chemin, body=json.dumps(corps) if corps is not None else None, headers=h)
    rep = c.getresponse()
    brut = rep.read().decode("utf-8")
    return rep.status, brut, dict(rep.getheaders())


def appel_json(port, methode, chemin, corps=None):
    code, brut, _ = appel(port, methode, chemin, corps)
    return code, json.loads(brut)


def lu(fichier):
    return yaml.safe_load(fichier.read_text(encoding="utf-8"))


def entree(fichier, nom):
    return next(a for a in lu(fichier)["appareils"] if a["nom"] == nom)


# ------------------------------------------------------------------ pages

def test_pages_servies_sans_rien_d_exterieur(serveur):
    *_, port = serveur
    for chemin in ("/", "/maison", "/reglages", "/historique"):
        code, page, entetes = appel(port, "GET", chemin)
        assert code == 200 and page.startswith("<!DOCTYPE html>")
        assert "default-src 'none'" in entetes["Content-Security-Policy"]
        # Rien à charger ailleurs (l'espace de noms SVG n'est pas un chargement).
        assert "https://" not in page
        assert "http://" not in page.replace('"http://www.w3.org/2000/svg"', "")
    assert 'href="/historique"' in appel(port, "GET", "/")[1]
    assert 'href="/reglages"' in appel(port, "GET", "/")[1]
    assert 'href="/"' in appel(port, "GET", "/historique")[1]


def test_aucune_cle_vers_le_navigateur(serveur):
    *_, port = serveur
    for chemin in ("/reglages/donnees", "/etat", "/reglages/tuya"):
        code, brut, _ = appel(port, "GET", chemin)
        assert code == 200
        assert CLE not in brut and ID not in brut, chemin
    _, d = appel_json(port, "GET", "/reglages/donnees")
    assert [a["nom"] for a in d["appareils"]][:2] == ["lumière", "3D"]
    assert "cle" not in d["appareils"][0] and "id" not in d["appareils"][0]
    assert d["appareils"][2]["verrou"] is True              # ordinateur
    assert d["appareils"][3]["verrou"] is False             # radiateur
    assert d["imprimantes"][0]["alimente_par"] == "3D"


def test_securite_des_post(serveur):
    m, r, fichier, port = serveur
    avant = fichier.read_text(encoding="utf-8")
    corps = {"categorie": "appareil", "ref": "television", "nom": "écran"}
    code, _, _ = appel(port, "POST", "/reglages/appareil", corps, {"X-Nestor": "0"})
    assert code == 403
    code, _, _ = appel(port, "POST", "/reglages/appareil", corps,
                       {"Origin": "http://mechant.example"})
    assert code == 403
    code, _, _ = appel(port, "POST", "/reglages/appareil", corps, {"Host": "mechant.example"})
    assert code == 403
    assert fichier.read_text(encoding="utf-8") == avant
    code, r_, _ = appel(port, "POST", "/reglages/appareil", corps,
                        {"Origin": f"http://127.0.0.1:{port}"})
    assert code == 200 and json.loads(r_)["ok"]


# ------------------------------------------------------------------ modifier un appareil

def test_renommer_garde_les_cles_et_recharge(serveur):
    m, r, fichier, port = serveur
    m.appareils["3d"].allume = True
    m.appareils["3d"].etat()
    m.historique.noter({"3d": 50.0}, 1_800_000_000)
    _, rep = appel_json(port, "POST", "/reglages/appareil", {
        "categorie": "appareil", "ref": "3d", "nom": "imprimantes", "alias": "trois d, prise 3D",
        "genre": "f", "protection": "si_consomme", "seuil_w": 10})
    assert rep["ok"] and rep["ref"] == "imprimantes"
    e = entree(fichier, "imprimantes")
    assert e["cle"] == CLE + "3" and e["id"] == ID + "3" and e["dps"]["cur_power"]["dp"] == 19
    assert e["alias"] == ["trois d", "prise 3D"] and e["seuil_w"] == 10
    # Les imprimantes branchées dessus suivent le nouveau nom (« prise » : ancien nom du champ).
    imps = lu(fichier)["imprimantes"]
    assert imps[0]["prise"] == "imprimantes"
    assert imps[1]["alimente_par"] == "imprimantes"
    # Rechargé sans redémarrer : nouveau nom, état gardé, liens refaits, historique suivi.
    assert "3d" not in m.appareils and m.appareils["imprimantes"].dernier_etat["allume"]
    assert m.imprimantes["k1"].parent is m.appareils["imprimantes"]
    assert m.appareils["imprimantes"].cfg.seuil_w == 10
    assert m.historique.prises() == ["imprimantes"]
    assert m.phrase("allume les imprimantes").ok
    assert (fichier.parent / "appareils.precedent.yaml").exists()


def test_champs_personnels_gardes(maison_reglages):
    m, r, fichier = maison_reglages
    r.modifier({"categorie": "appareil", "ref": "radiateur", "alias": ["chauffage"]})
    e = entree(fichier, "radiateur")
    assert e["reglage_perso"] == "gardé" and e["protection"] == "interdit"
    assert e["alias"] == ["chauffage"] and e["cle"] == CLE + "R"
    assert fichier.read_text(encoding="utf-8").startswith("# Appareils de la maison")


def test_nom_deja_pris_refuse(maison_reglages):
    m, r, fichier = maison_reglages
    avant = fichier.read_text(encoding="utf-8")
    for corps in ({"nom": "ordi"}, {"alias": "lampe"}, {"nom": "Lumiere"}, {"nom": "  "}):
        rep = _refus(r, {"categorie": "appareil", "ref": "television", **corps})
        assert rep
    assert fichier.read_text(encoding="utf-8") == avant


def _refus(r, corps):
    from nestor.reglages import RefusReglage
    try:
        r.modifier(corps)
    except RefusReglage as e:
        return str(e)
    return None


def test_prise_mere(maison_reglages):
    m, r, fichier = maison_reglages
    r.modifier({"categorie": "appareil", "ref": "television", "alimente_par": "radiateur"})
    assert entree(fichier, "télévision")["alimente_par"] == "radiateur"
    assert m.appareils["television"].parent is m.appareils["radiateur"]
    assert "boucle" in _refus(r, {"categorie": "appareil", "ref": "radiateur",
                                  "alimente_par": "télévision"})
    assert "lui-même" in _refus(r, {"categorie": "appareil", "ref": "radiateur",
                                    "alimente_par": "radiateur"})
    assert "pas une prise" in _refus(r, {"categorie": "appareil", "ref": "radiateur",
                                         "alimente_par": "lumière"})
    r.modifier({"categorie": "appareil", "ref": "television", "alimente_par": ""})
    assert "alimente_par" not in entree(fichier, "télévision")
    assert m.appareils["television"].parent is None


# ------------------------------------------------------------------ protections

def test_protection_de_l_ordinateur_verrouillee(serveur):
    m, r, fichier, port = serveur
    avant = fichier.read_text(encoding="utf-8")
    for protection in ("aucune", "confirmer", "si_consomme"):
        _, rep = appel_json(port, "POST", "/reglages/appareil", {
            "categorie": "appareil", "ref": "ordinateur", "protection": protection,
            "confirme": True})
        assert not rep["ok"] and "verrouillée" in rep["reponse"]
    assert fichier.read_text(encoding="utf-8") == avant
    assert m.appareils["ordinateur"].cfg.protection == "interdit"
    # Renommée, elle reste verrouillée (le verrou est écrit dans le fichier).
    _, rep = appel_json(port, "POST", "/reglages/appareil",
                        {"categorie": "appareil", "ref": "ordinateur", "nom": "bureau",
                         "alias": []})
    assert rep["ok"]
    e = entree(fichier, "bureau")
    assert e["verrou"] is True and e["protection"] == "interdit"
    _, rep = appel_json(port, "POST", "/reglages/appareil", {
        "categorie": "appareil", "ref": "bureau", "protection": "aucune", "confirme": True})
    assert not rep["ok"] and entree(fichier, "bureau")["protection"] == "interdit"
    assert not m.executer("eteindre", "bureau").ok


def test_retirer_interdit_demande_confirmation(serveur):
    m, r, fichier, port = serveur
    corps = {"categorie": "appareil", "ref": "radiateur", "protection": "confirmer"}
    _, rep = appel_json(port, "POST", "/reglages/appareil", corps)
    assert not rep["ok"] and rep["confirmation"] and rep["forte"]
    assert entree(fichier, "radiateur")["protection"] == "interdit"
    _, rep = appel_json(port, "POST", "/reglages/appareil", {**corps, "confirme": True})
    assert rep["ok"] and entree(fichier, "radiateur")["protection"] == "confirmer"
    assert m.appareils["radiateur"].cfg.protection == "confirmer"
    # Remettre « aucune » retire la ligne du fichier.
    r.modifier({**corps, "protection": "aucune"})
    assert "protection" not in entree(fichier, "radiateur")


def test_valeurs_incorrectes(maison_reglages):
    m, r, fichier = maison_reglages
    assert _refus(r, {"categorie": "appareil", "ref": "3d", "protection": "rien"})
    assert _refus(r, {"categorie": "appareil", "ref": "3d", "seuil_w": -3})
    assert _refus(r, {"categorie": "appareil", "ref": "3d", "seuil_w": "beaucoup"})
    assert _refus(r, {"categorie": "appareil", "ref": "3d", "genre": "x"})
    assert _refus(r, {"categorie": "appareil", "ref": "3d", "piece": "grenier"})
    assert _refus(r, {"categorie": "appareil", "ref": "frigo", "nom": "x"})


# ------------------------------------------------------------------ pièces

def test_pieces(serveur):
    m, r, fichier, port = serveur
    for nom in ("salon", "atelier"):
        _, rep = appel_json(port, "POST", "/reglages/pieces", {"action": "creer", "nom": nom})
        assert rep["ok"]
    _, rep = appel_json(port, "POST", "/reglages/pieces", {"action": "creer", "nom": "Salon"})
    assert not rep["ok"]
    appel_json(port, "POST", "/reglages/appareil",
               {"categorie": "appareil", "ref": "lumiere", "piece": "salon"})
    appel_json(port, "POST", "/reglages/appareil",
               {"categorie": "imprimante", "ref": "k1", "piece": "atelier"})
    _, etat = appel_json(port, "GET", "/etat")
    assert etat["pieces"] == ["salon", "atelier"]
    assert etat["appareils"][0]["piece"] == "salon" and etat["imprimantes"][0]["piece"] == "atelier"

    appel_json(port, "POST", "/reglages/pieces", {"action": "monter", "nom": "atelier"})
    appel_json(port, "POST", "/reglages/pieces",
               {"action": "renommer", "nom": "salon", "nouveau": "séjour"})
    assert lu(fichier)["pieces"] == ["atelier", "séjour"]
    assert entree(fichier, "lumière")["piece"] == "séjour"
    appel_json(port, "POST", "/reglages/pieces", {"action": "supprimer", "nom": "séjour"})
    assert "piece" not in entree(fichier, "lumière")
    assert m.appareils["lumiere"].cfg.piece == ""


# ------------------------------------------------------------------ compte Tuya

def attendre_fin(port):
    for _ in range(100):
        _, d = appel_json(port, "GET", "/reglages/tuya")
        if d["etape"] in ("fini", "erreur"):
            return d
        time.sleep(0.05)
    raise AssertionError("la connexion Tuya ne finit pas")


def test_compte_tuya(serveur):
    m, r, fichier, port = serveur
    _, rep = appel_json(port, "POST", "/reglages/tuya/qr", {"code": ""})
    assert not rep["ok"]
    _, rep = appel_json(port, "POST", "/reglages/tuya/qr", {"code": " ab12 cd "})
    assert rep["ok"]
    d = attendre_fin(port)
    assert d["etape"] == "fini", d["journal"]
    # Appareil déjà connu : sa nouvelle clé est écrite, ses réglages gardés.
    tele = entree(fichier, "télévision")
    assert tele["cle"] == "NOUVELLECLETELE00" and tele["alias"] == ["télé"]
    # Rien de secret dans ce qui part vers la page.
    _, brut, _ = appel(port, "GET", "/reglages/tuya")
    assert "CLENOUVELLE" not in brut and "IDNOUVEAU" not in brut and "NOUVELLECLE" not in brut
    nouveau = next(t for t in d["trouves"] if not t["deja"])
    assert nouveau["nom_application"] == "bouilloire" and nouveau["ip"] == "192.0.2.30"
    _, rep = appel_json(port, "POST", "/reglages/tuya/ajouter", {"ref": nouveau["ref"]})
    assert rep["ok"] and rep["ref"] == "bouilloire"
    e = entree(fichier, "bouilloire")
    assert e["cle"] == "CLENOUVELLE000001" and e["ip"] == "192.0.2.30" and e["version"] == 3.4
    assert e["type"] == "prise" and "bouilloire" in m.appareils
    _, rep = appel_json(port, "POST", "/reglages/tuya/ajouter", {"ref": nouveau["ref"]})
    assert not rep["ok"]                                   # pas deux fois
    _, d = appel_json(port, "GET", "/reglages/tuya")
    assert all(t["deja"] for t in d["trouves"])


def test_reglages_desactives_sans_objet(tmp_path):
    from faux import CONFIG
    m = Maison(CONFIG, fabrique_appareil, fabrique_imprimante)
    s = creer_serveur(m, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        code, _ = appel_json(s.server_address[1], "GET", "/reglages/donnees")
        assert code == 503
    finally:
        s.shutdown()
        s.server_close()


def test_image_du_qr_code():
    from nestor.reglages import _png_qr
    image = _png_qr("tuyaSmart--qrLogin?token=xyz")
    assert image.startswith("data:image/png;base64,") and len(image) > 500


def test_chercher_les_appareils_absents(serveur):
    m, r, fichier, port = serveur
    for a in m.appareils.values():
        a.etat()
    m.appareils["television"].hors_ligne = True
    m.appareils["television"].etat()
    brut = lu(fichier)
    for e in brut["appareils"]:
        if e["nom"] == "télévision":
            e["ip"], e["id"] = "", "IDNOUVEAU000000001"    # la fausse recherche la trouve
    r.ecrire(brut)
    m.appareils["television"].hors_ligne = True
    m.appareils["television"].etat()
    _, rep = appel_json(port, "POST", "/reglages/chercher", {})
    assert rep["ok"]
    d = attendre_fin(port)
    assert d["etape"] == "fini" and "1 retrouvé" in d["journal"][-1]
    e = entree(fichier, "télévision")
    assert e["ip"] == "192.0.2.30" and e["version"] == 3.4 and e["cle"] == CLE + "T"
    assert m.appareils["television"].cfg.ip == "192.0.2.30"
    # Les adresses des appareils qui répondent ne sont pas essayées.
    assert "192.0.2.16" in fausse_recherche.exclure and "192.0.2.20" not in fausse_recherche.exclure


def test_tous_repondent(maison_reglages):
    m, r, fichier = maison_reglages
    for a in m.appareils.values():
        a.etat()
    assert r.chercher_absents()["reponse"] == "Tous les appareils répondent."
