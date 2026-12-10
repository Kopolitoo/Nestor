"""Notes et listes : fichiers Markdown, sécurité des chemins, adresses du serveur."""

import http.client
import json
import threading

import pytest

import faux
from nestor.maison import Maison
from nestor.notes import LISTES_DE_DEPART, Carnet, RefusNote
from nestor.serveur import creer_serveur


@pytest.fixture
def carnet(tmp_path):
    return Carnet(tmp_path / "Notes")


def test_listes_de_depart(carnet):
    chemins = [x["chemin"] for x in carnet.listes()]
    assert sorted(chemins) == sorted(LISTES_DE_DEPART)
    # Les listes sans groupe d'abord, puis les groupes.
    assert chemins[-3:] == ["Projets/Nestor", "Projets/Prunel", "Projets/Vocea"]
    assert (carnet.racine / "Courses.md").read_text(encoding="utf-8") == "# Courses\n\n"


def test_dossier_existant_pas_de_listes_de_depart(tmp_path):
    (tmp_path / "Notes").mkdir()
    assert Carnet(tmp_path / "Notes").listes() == []


def test_ajouter_cocher_vider(carnet):
    carnet.ajouter("Courses", "du lait")
    carnet.ajouter("Courses", "  du   pain ")
    l = carnet.lire("Courses")
    assert [(e["texte"], e["fait"]) for e in l["elements"]] == [("du lait", False), ("du pain", False)]
    lait = l["elements"][0]
    carnet.cocher("Courses", lait["ligne"], "du lait", True)
    assert (carnet.racine / "Courses.md").read_text(encoding="utf-8") == \
        "# Courses\n\n- [x] du lait\n- [ ] du pain\n"
    assert next(x for x in carnet.listes() if x["chemin"] == "Courses")["a_faire"] == 1
    assert carnet.vider_faits("Courses") == 1
    assert [e["texte"] for e in carnet.lire("Courses")["elements"]] == ["du pain"]


def test_texte_libre_garde(carnet):
    f = carnet.racine / "Perso.md"
    f.write_bytes("# Perso\r\n\r\nUn paragraphe à moi.\r\n\r\n- [ ] appeler\r\n\r\nFin.\r\n"
                  .encode("utf-8"))
    carnet.ajouter("Perso", "écrire")
    assert f.read_bytes().decode("utf-8") == \
        "# Perso\r\n\r\nUn paragraphe à moi.\r\n\r\n- [ ] appeler\r\n- [ ] écrire\r\n\r\nFin.\r\n"


def test_fichier_modifie_entre_temps(carnet):
    carnet.ajouter("Courses", "du lait")
    e = carnet.lire("Courses")["elements"][0]
    (carnet.racine / "Courses.md").write_text("# Courses\n\n- [ ] des œufs\n- [ ] du lait\n",
                                              encoding="utf-8")
    with pytest.raises(RefusNote):
        carnet.cocher("Courses", e["ligne"], e["texte"], True)
    with pytest.raises(RefusNote):
        carnet.supprimer("Courses", e["ligne"], e["texte"])


@pytest.mark.parametrize("chemin", ["../secret", "..\\..\\x", "C:/Windows/win", "", "Inconnue",
                                    "Projets/../../dehors"])
def test_chemins_refuses(carnet, chemin):
    (carnet.racine.parent / "secret.md").write_text("- [ ] privé\n", encoding="utf-8")
    with pytest.raises(RefusNote):
        carnet.lire(chemin)
    with pytest.raises(RefusNote):
        carnet.ajouter(chemin, "x")


def test_creer_liste(carnet):
    r = carnet.creer_liste("déménagement cartons", "Maison neuve")
    assert r["chemin"] == "Maison neuve/Déménagement cartons"
    assert (carnet.racine / "Maison neuve" / "Déménagement cartons.md").is_file()
    with pytest.raises(RefusNote):
        carnet.creer_liste("Courses")             # existe déjà
    with pytest.raises(RefusNote):
        carnet.creer_liste("   ")
    # Caractères interdits dans un nom de fichier Windows : remplacés.
    assert carnet.creer_liste('a/b:c?')["chemin"] == "A b c"


def test_trouver_liste(carnet):
    assert carnet.trouver_liste("les courses") == "Courses"
    assert carnet.trouver_liste("course") == "Courses"
    assert carnet.trouver_liste("idée") == "Idées"
    assert carnet.trouver_liste("Vocea") == "Projets/Vocea"
    assert carnet.trouver_liste("electronique") == "Électronique"
    assert carnet.trouver_liste("inconnue") is None


# ------------------------------------------------------------------ serveur
@pytest.fixture
def serveur(carnet):
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    s = creer_serveur(m, 0, carnet=carnet)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield carnet, s.server_address[1]
    s.shutdown()
    s.server_close()


def appel(port, methode, chemin, corps=None, entetes=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"X-Nestor": "1", "Content-Type": "application/json"}
    h.update(entetes or {})
    c.request(methode, chemin, body=json.dumps(corps) if corps is not None else None, headers=h)
    r = c.getresponse()
    corps = r.read()
    try:
        return r.status, json.loads(corps.decode("utf-8"))
    except ValueError:
        return r.status, corps


def test_serveur_notes(serveur):
    carnet, port = serveur
    code, page = appel(port, "GET", "/notes")
    assert code == 200 and b"Nestor" in page
    _, r = appel(port, "GET", "/notes/listes")
    assert r["ok"] and len(r["listes"]) == len(LISTES_DE_DEPART)
    _, r = appel(port, "POST", "/notes/ajouter", {"chemin": "Projets/Vocea", "texte": "bug : ça"})
    assert r["ok"] and r["reponse"] == "Ajouté à Vocea."
    _, r = appel(port, "GET", "/notes/liste?chemin=Projets%2FVocea")
    e = r["elements"][0]
    assert e["texte"] == "bug : ça"
    _, r = appel(port, "POST", "/notes/cocher", {"chemin": "Projets/Vocea", **e, "fait": True})
    assert r["ok"] and r["fait"] is True
    _, r = appel(port, "POST", "/notes/vider", {"chemin": "Projets/Vocea"})
    assert r["reponse"] == "1 élément retiré."
    _, r = appel(port, "POST", "/notes/creer", {"nom": "Cartons", "groupe": "Déménagement"})
    assert r["ok"] and r["chemin"] == "Déménagement/Cartons"
    _, r = appel(port, "POST", "/notes/ajouter", {"chemin": "../x", "texte": "a"})
    assert not r["ok"] and r["reponse"] == "Liste inconnue."
    _, r = appel(port, "POST", "/notes/cocher", {"chemin": "Courses", "ligne": "x", "texte": "a"})
    assert not r["ok"]


def test_serveur_notes_sans_entete_refuse(serveur):
    carnet, port = serveur
    code, _ = appel(port, "POST", "/notes/ajouter", {"chemin": "Courses", "texte": "a"},
                    {"X-Nestor": ""})
    assert code == 403
    assert carnet.lire("Courses")["elements"] == []


# ------------------------------------------------------------------ notes longues, tri, noms
def test_note_longue(carnet):
    carnet.ajouter("Idées", "Idée pour Prunel\r\n\r\n  un clic   long\nouvre le menu  ")
    carnet.ajouter("Idées", "courte")
    f = carnet.racine / "Idées.md"
    assert f.read_text(encoding="utf-8") == \
        "# Idées\n\n- [ ] Idée pour Prunel\n  un clic long\n  ouvre le menu\n- [ ] courte\n"
    longue, courte = carnet.lire("Idées")["elements"]
    assert longue["texte"] == "Idée pour Prunel\nun clic long\nouvre le menu"
    carnet.cocher("Idées", longue["ligne"], longue["texte"], True)
    assert f.read_text(encoding="utf-8").startswith("# Idées\n\n- [x] Idée pour Prunel\n  un clic")
    carnet.supprimer("Idées", courte["ligne"], courte["texte"])
    assert carnet.vider_faits("Idées") == 1
    assert f.read_text(encoding="utf-8") == "# Idées\n\n"


def test_trier_faits_en_bas(carnet):
    f = carnet.racine / "Courses.md"
    f.write_text("# Courses\n\n- [x] a\n- [ ] b\n  suite de b\n- [x] c\n- [ ] d\n\n## Autre\n"
                 "- [x] e\n- [ ] f\n", encoding="utf-8")
    assert carnet.trier("Courses") == 4 + 2
    assert f.read_text(encoding="utf-8") == ("# Courses\n\n- [ ] b\n  suite de b\n- [ ] d\n"
                                              "- [x] a\n- [x] c\n\n## Autre\n- [ ] f\n- [x] e\n")
    assert carnet.trier("Courses") == 0
    with pytest.raises(RefusNote):
        carnet.trier("Courses", "alphabet")


def test_renommer_et_deplacer_liste(carnet):
    carnet.ajouter("Projets/Vocea", "bug")
    r = carnet.renommer_liste("Projets/Vocea", "Vocea dictée", "Logiciels")
    assert r["chemin"] == "Logiciels/Vocea dictée"
    f = carnet.racine / "Logiciels" / "Vocea dictée.md"
    assert f.read_text(encoding="utf-8") == "# Vocea dictée\n\n- [ ] bug\n"
    # Sortir de son groupe la dernière liste fait disparaître le dossier vide.
    carnet.renommer_liste("Logiciels/Vocea dictée", "Vocea", "")
    assert not (carnet.racine / "Logiciels").exists()
    assert (carnet.racine / "Vocea.md").is_file()
    with pytest.raises(RefusNote):
        carnet.renommer_liste("Vocea", "courses", "")        # existe déjà
    assert carnet.renommer_liste("Perso", "perso", "")["chemin"] == "Perso"  # casse seule


def test_renommer_groupe(carnet):
    assert carnet.renommer_groupe("Projets", "Logiciels") == {"groupe": "Logiciels"}
    assert carnet.trouver_liste("Prunel") == "Logiciels/Prunel"
    for mauvais in ("", "..", "Inconnu", "Courses.md"):
        with pytest.raises(RefusNote):
            carnet.renommer_groupe(mauvais, "X")
    carnet.creer_liste("a", "Autre")
    with pytest.raises(RefusNote):
        carnet.renommer_groupe("Logiciels", "autre")


def test_serveur_tri_et_noms(serveur):
    carnet, port = serveur
    carnet.ajouter("Courses", "a")
    e = carnet.lire("Courses")["elements"][0]
    carnet.cocher("Courses", e["ligne"], "a", True)
    carnet.ajouter("Courses", "b")
    _, r = appel(port, "POST", "/notes/trier", {"chemin": "Courses"})
    assert r["ok"] and r["reponse"] == "Terminés rangés en bas."
    _, r = appel(port, "POST", "/notes/renommer", {"chemin": "Courses", "nom": "Marché",
                                                   "groupe": "Maison"})
    assert r["ok"] and r["chemin"] == "Maison/Marché"
    _, r = appel(port, "POST", "/notes/renommer-groupe", {"groupe": "Maison", "nom": "Foyer"})
    assert r["ok"] and carnet.trouver_liste("marché") == "Foyer/Marché"


# ---------------------------------------------------------------- modifier / déplacer
def test_modifier_garde_coche_rappel_et_lien(tmp_path):
    from datetime import datetime
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    c.creer_liste("Tâches")
    c.ajouter("Tâches", "Apeler Paul", rappel=datetime(2026, 12, 10, 14, 0))
    c.appliquer_synchro("Tâches", {}, [], [(2, "Apeler Paul", "g1")])
    e = c.lire("Tâches")["elements"][0]
    c.cocher("Tâches", e["ligne"], e["texte"], True)
    c.modifier("Tâches", e["ligne"], e["texte"], "Appeler Paul\npour le devis")
    assert (c.racine / "Tâches.md").read_text(encoding="utf-8").endswith(
        "- [x] Appeler Paul ⏰ 2026-12-10 14:00 <!--gt:g1-->\n  pour le devis\n")
    e = c.lire("Tâches")["elements"][0]
    c.modifier("Tâches", e["ligne"], e["texte"], "Appeler Paul", rappel=None)
    assert c.lire("Tâches")["elements"][0] == {"ligne": 2, "texte": "Appeler Paul", "fait": True}
    with pytest.raises(RefusNote):
        c.modifier("Tâches", 2, "texte périmé", "x")
    with pytest.raises(RefusNote):
        c.modifier("Tâches", 2, "Appeler Paul", "   ")


def test_deplacer(tmp_path):
    from datetime import datetime
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    c.ajouter("Courses", "du pain")
    c.ajouter("Courses", "réparer le vélo", rappel=datetime(2026, 12, 12, 9, 0))
    c.appliquer_synchro("Courses", {}, [], [(3, "réparer le vélo", "g7")])
    e = c.lire("Courses")["elements"][1]
    r = c.deplacer("Courses", e["ligne"], e["texte"], "Perso")
    assert r["vers"] == "Perso"
    assert [x["texte"] for x in c.lire("Courses")["elements"]] == ["du pain"]
    assert c.lire("Perso")["elements"][0] == {"ligne": 2, "texte": "réparer le vélo", "fait": False,
                                               "rappel": "2026-12-12 09:00"}
    assert "gt:" not in (c.racine / "Perso.md").read_text(encoding="utf-8")   # lien Google retiré
    with pytest.raises(RefusNote):
        c.deplacer("Courses", 2, "du pain", "Courses")
    with pytest.raises(RefusNote):
        c.deplacer("Courses", 2, "du pain", "Inconnue")
    assert [x["texte"] for x in c.lire("Courses")["elements"]] == ["du pain"]


# ---------------------------------------------------------------- réordonner
def test_placer(tmp_path):
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    for t in ("A", "B\nsuite de B", "C", "D"):
        c.ajouter("Courses", t)
    textes = lambda: [e["texte"] for e in c.lire("Courses")["elements"]]
    e = c.lire("Courses")["elements"][0]
    r = c.placer("Courses", e["ligne"], e["texte"], 2)            # A descend en 3e place
    assert textes() == ["B\nsuite de B", "C", "A", "D"] and r["index"] == 2
    assert c.lire("Courses")["elements"][2]["ligne"] == r["ligne"]
    e = c.lire("Courses")["elements"][0]
    c.placer("Courses", e["ligne"], e["texte"], 99)                # B (2 lignes) tout en bas
    assert textes() == ["C", "A", "D", "B\nsuite de B"]
    e = c.lire("Courses")["elements"][3]
    c.placer("Courses", e["ligne"], e["texte"], 0)
    assert textes() == ["B\nsuite de B", "C", "A", "D"]


def test_ordre_des_listes_et_groupes(tmp_path):
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    chemins = lambda: [x["chemin"] for x in c.listes()]
    assert chemins()[:3] == ["3D", "Courses", "Déménagement"]      # alphabétique par défaut
    c.ordonner_listes("", ["Courses", "Perso"])                      # les autres suivent
    assert chemins()[:4] == ["Courses", "Perso", "3D", "Déménagement"]
    c.ordonner_listes("Projets", ["Projets/Vocea", "Projets/Nestor", "Projets/Prunel"])
    c.creer_liste("Cartons", "Déménagement")
    c.ordonner_groupes(["Projets", "Déménagement"])
    assert chemins()[-4:] == ["Projets/Vocea", "Projets/Nestor", "Projets/Prunel",
                              "Déménagement/Cartons"]
    # un renommage garde la place
    c.renommer_liste("Projets/Nestor", "Assistant", "Projets")
    assert chemins()[-4:-1] == ["Projets/Vocea", "Projets/Assistant", "Projets/Prunel"]
    c.renommer_groupe("Projets", "Logiciels")
    assert chemins()[-4] == "Logiciels/Vocea"
    with pytest.raises(RefusNote):
        c.ordonner_listes("", ["Inconnue"])
    with pytest.raises(RefusNote):
        c.ordonner_groupes(["Inconnu"])


# ---------------------------------------------------------------- importer
def test_lire_import():
    from nestor.notes import lire_import
    texte = ("*Courses*\n• du pain\n✓ ~café~\n• Idée pour la fête\n   bougies et ballons\n"
             "[10:15, 09/12/2026] Marie: - lait\n1. beurre\n2) oeufs\n- [x] confiture\n"
             "- [ ] miel\n\n   \n")
    assert lire_import(texte) == ("Courses", [
        ("du pain", False), ("café", True), ("Idée pour la fête\nbougies et ballons", False),
        ("lait", False), ("beurre", False), ("oeufs", False), ("confiture", True),
        ("miel", False)])
    assert lire_import("tomates\nsalade") == (None, [("tomates", False), ("salade", False)])
    assert lire_import("") == (None, [])


def test_importer_sans_doublons(tmp_path):
    from nestor.notes import Carnet, lire_import
    c = Carnet(tmp_path / "Notes")
    c.ajouter("Courses", "Du pain")
    r = c.importer("Courses", lire_import("• du pain\n• lait\n✓ ~café~\n• lait")[1])
    assert r == {"chemin": "Courses", "nom": "Courses", "ajoutes": 2, "ignores": 2}
    assert [(e["texte"], e["fait"]) for e in c.lire("Courses")["elements"]] == [
        ("Du pain", False), ("lait", False), ("café", True)]


def test_serveur_importer(tmp_path):
    carnet = Carnet(tmp_path / "Notes")
    s = creer_serveur(Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante), 0,
                      carnet=carnet)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def poster(corps):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", "/notes/importer", body=json.dumps(corps),
                  headers={"X-Nestor": "1", "Content-Type": "application/json"})
        return json.loads(c.getresponse().read())
    try:
        texte = "*Fête*\n• bougies\n• ballons"
        r = poster({"texte": texte, "apercu": True})
        assert r["titre"] == "Fête" and len(r["elements"]) == 2
        assert carnet.trouver_liste("fête") is None                     # aperçu : rien d'écrit
        r = poster({"texte": texte, "nouvelle": {"nom": "Fête", "groupe": ""}})
        assert r["ok"] and r["reponse"] == "2 éléments importés dans Fête."
        r = poster({"texte": texte, "chemin": "Fête"})
        assert r["reponse"] == "0 élément importé dans Fête (2 déjà présents)."
        assert not poster({"texte": "  ", "chemin": "Fête"})["ok"]
    finally:
        s.shutdown()
        s.server_close()


# ---------------------------------------------------------------- priorité et tri
def test_priorite_gardee_partout(tmp_path):
    from datetime import datetime
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    c.creer_liste("Tâches")
    c.ajouter("Tâches", "Payer le loyer", rappel=datetime(2026, 12, 5, 9, 0))
    c.appliquer_synchro("Tâches", {}, [], [(2, "Payer le loyer", "g1")])
    c.definir_priorite("Tâches", 2, "Payer le loyer", "haute")
    brut = lambda: (c.racine / "Tâches.md").read_text(encoding="utf-8")
    assert "- [ ] Payer le loyer ⏫ ⏰ 2026-12-05 09:00 <!--gt:g1-->" in brut()
    e = c.lire("Tâches")["elements"][0]
    assert e["texte"] == "Payer le loyer" and e["priorite"] == "haute"
    c.cocher("Tâches", 2, "Payer le loyer", True)
    c.modifier("Tâches", 2, "Payer le loyer", "Payer le loyer de décembre", rappel=None)
    c.appliquer_synchro("Tâches", {"g1": {"texte": "Payer le loyer de décembre", "fait": False,
                                          "rappel": None}}, [], [])
    assert "- [ ] Payer le loyer de décembre ⏫ <!--gt:g1-->" in brut()
    c.deplacer("Tâches", 2, "Payer le loyer de décembre", "Perso")
    assert c.lire("Perso")["elements"][0]["priorite"] == "haute"
    c.definir_priorite("Perso", 2, "Payer le loyer de décembre", "")
    assert "priorite" not in c.lire("Perso")["elements"][0]
    # notation d'Obsidian lue telle quelle ; un émoji seul reste du texte
    (c.racine / "Idées.md").write_text("- [ ] A 🔽\n- [ ] B 🔺\n- [ ] ⏫\n", encoding="utf-8")
    assert [(e["texte"], e.get("priorite")) for e in c.lire("Idées")["elements"]] == [
        ("A", "basse"), ("B", "haute"), ("⏫", None)]
    with pytest.raises(RefusNote):
        c.definir_priorite("Idées", 0, "A", "urgente")


def test_trier_par_date_et_priorite(tmp_path):
    from datetime import datetime
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    c.ajouter("Perso", "sans date")
    c.ajouter("Perso", "jeudi", rappel=datetime(2026, 12, 10, 9, 0))
    c.ajouter("Perso", "fait", rappel=datetime(2026, 12, 1, 9, 0))
    c.ajouter("Perso", "lundi", rappel=datetime(2026, 12, 7, 9, 0))
    c.ajouter("Perso", "basse")
    textes = lambda: [e["texte"] for e in c.lire("Perso")["elements"]]
    c.cocher("Perso", 4, "fait", True)
    c.definir_priorite("Perso", 6, "basse", "basse")
    c.definir_priorite("Perso", 3, "jeudi", "haute")
    assert c.trier("Perso", "date") > 0
    assert textes() == ["lundi", "jeudi", "sans date", "basse", "fait"]
    c.trier("Perso", "priorite")
    assert textes() == ["jeudi", "lundi", "sans date", "basse", "fait"]
    assert c.trier("Perso", "priorite") == 0


def test_deuxieme_clic_inverse_le_tri(tmp_path):
    from datetime import datetime
    from nestor.notes import Carnet
    c = Carnet(tmp_path / "Notes")
    c.ajouter("Perso", "lundi", rappel=datetime(2026, 12, 7, 9, 0))
    c.ajouter("Perso", "sans date")
    c.ajouter("Perso", "jeudi", rappel=datetime(2026, 12, 10, 9, 0))
    c.ajouter("Perso", "fait")
    c.cocher("Perso", 5, "fait", True)
    textes = lambda: [e["texte"] for e in c.lire("Perso")["elements"]]
    assert c.trier_ou_inverser("Perso", "date") == {"nombre": 2, "inverse": False}
    assert textes() == ["lundi", "jeudi", "sans date", "fait"]
    assert c.trier_ou_inverser("Perso", "date")["inverse"] is True
    assert textes() == ["jeudi", "lundi", "sans date", "fait"]
    assert c.trier_ou_inverser("Perso", "date")["inverse"] is False    # et ainsi de suite
    assert textes() == ["lundi", "jeudi", "sans date", "fait"]
    c.trier_ou_inverser("Perso", "faits_en_bas")                        # déjà en bas : en haut
    assert textes() == ["fait", "lundi", "jeudi", "sans date"]
    c.definir_priorite("Perso", 3, "lundi", "basse")
    c.trier_ou_inverser("Perso", "priorite")
    assert textes() == ["jeudi", "sans date", "lundi", "fait"]
    c.trier_ou_inverser("Perso", "priorite")
    assert textes() == ["lundi", "jeudi", "sans date", "fait"]


def test_supprimer_une_liste(tmp_path):
    from pathlib import Path
    from nestor.notes import Carnet
    (tmp_path / "Notes").mkdir()
    c = Carnet(tmp_path / "Notes")
    c.creer_liste("Courses", "Maison")
    c.creer_liste("Bricolage", "Maison")
    c.ajouter("Maison/Courses", "pain")
    c.ordonner_listes("Maison", ["Maison/Courses", "Maison/Bricolage"])
    r = c.supprimer_liste("Maison/Courses")
    assert r["nombre"] == 1
    assert [x["chemin"] for x in c.listes()] == ["Maison/Bricolage"]
    assert "pain" in Path(r["corbeille"]).read_text(encoding="utf-8")
    assert Path(r["corbeille"]).parent == tmp_path / "Corbeille"
    c.supprimer_liste("Maison/Bricolage")                 # le groupe vidé disparaît
    assert not (tmp_path / "Notes" / "Maison").exists()
    c.creer_liste("Courses", "Maison")                     # même nom, même minute : pas d'écrasement
    c.supprimer_liste("Maison/Courses")
    assert len(list((tmp_path / "Corbeille").iterdir())) == 3


def test_changer_le_rappel_depuis_l_agenda(serveur):
    from datetime import datetime
    carnet, port = serveur
    chemin = "Courses"
    carnet.ajouter(chemin, "pain\ncomplet", rappel=datetime(2026, 12, 21, 9, 0))
    t = carnet.rappels()[0]
    corps = {"chemin": chemin, "ligne": t["ligne"], "texte": "pain\ncomplet", "rappel": "2026-12-23T09:00"}
    code, r = appel(port, "POST", "/notes/rappel", corps)
    assert r["ok"] and r["reponse"] == "« pain » le 23/12 à 09:00.", r
    assert [t["rappel"] for t in carnet.rappels()] == [datetime(2026, 12, 23, 9, 0)]
    code, r = appel(port, "POST", "/notes/rappel", dict(corps, rappel="mardi"))
    assert not r["ok"]


def test_deplacer_puis_remettre(carnet):
    carnet.ajouter("Courses", "du lait")
    carnet.ajouter("Courses", "du pain")
    carnet.ajouter("Perso", "écrire")
    e = carnet.lire("Courses")["elements"][0]
    r = carnet.deplacer("Courses", e["ligne"], e["texte"], "Perso")
    # La page glisse l'élément sur une autre liste, puis « Annuler » le remet avec cette ligne.
    assert carnet.lire("Perso")["elements"][-1]["ligne"] == r["ligne"]
    carnet.deplacer(r["vers"], r["ligne"], r["texte"], "Courses")
    assert [x["texte"] for x in carnet.lire("Courses")["elements"]] == ["du pain", "du lait"]
    assert [x["texte"] for x in carnet.lire("Perso")["elements"]] == ["écrire"]
