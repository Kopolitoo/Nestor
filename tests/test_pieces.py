"""Étape 33 : pièces jointes (fichier copié dans « Pièces jointes », noté 📎 [[nom]])."""

import http.client
import json
import threading
from urllib.parse import urlencode

import pytest

import faux
from nestor.google_taches import etat_note
from nestor.maison import Maison
from nestor.notes import Carnet, RefusNote
from nestor.serveur import creer_serveur


@pytest.fixture
def carnet(tmp_path):
    (tmp_path / "Notes").mkdir()
    c = Carnet(tmp_path / "Notes")
    c.creer_liste("Tâches")
    c.creer_liste("Autre")
    return c


def el(carnet, texte, chemin="Tâches"):
    return next(e for e in carnet.lire(chemin)["elements"] if e["texte"] == texte)


def joindre(carnet, texte, nom, donnees=b"%PDF", chemin="Tâches"):
    e = el(carnet, texte, chemin)
    return carnet.joindre(chemin, e["ligne"], e["texte"], nom, donnees)


def test_joindre_garder_retirer(carnet, tmp_path):
    carnet.ajouter("Tâches", "Devis cuisine ⏫")
    assert joindre(carnet, "Devis cuisine", "devis.pdf")["nom"] == "devis.pdf"
    assert joindre(carnet, "Devis cuisine", "devis.pdf", b"autre")["nom"] == "devis (2).pdf"
    dossier = tmp_path / "Pièces jointes"
    assert (dossier / "devis.pdf").read_bytes() == b"%PDF"
    ligne = (tmp_path / "Notes" / "Tâches.md").read_text(encoding="utf-8").splitlines()[-1]
    assert ligne == "- [ ] Devis cuisine 📎 [[devis.pdf]] 📎 [[devis (2).pdf]] ⏫"
    e = el(carnet, "Devis cuisine")
    assert e["pieces"] == ["devis.pdf", "devis (2).pdf"] and e["priorite"] == "haute"

    # Elles suivent les changements : texte, rappel, priorité, coché, déplacement.
    carnet.modifier("Tâches", e["ligne"], e["texte"], "Devis de la cuisine")
    e = el(carnet, "Devis de la cuisine")
    carnet.definir_priorite("Tâches", e["ligne"], e["texte"], "")
    carnet.cocher("Tâches", e["ligne"], e["texte"], True)
    carnet.deplacer("Tâches", e["ligne"], e["texte"], "Autre")
    e = el(carnet, "Devis de la cuisine", "Autre")
    assert e["pieces"] == ["devis.pdf", "devis (2).pdf"] and e["fait"]

    # Retirer : le fichier va dans la corbeille.
    carnet.retirer_piece("Autre", e["ligne"], e["texte"], "devis.pdf")
    assert el(carnet, "Devis de la cuisine", "Autre")["pieces"] == ["devis (2).pdf"]
    assert not (dossier / "devis.pdf").exists()
    assert (tmp_path / "Corbeille" / "Pièces jointes" / "devis.pdf").read_bytes() == b"%PDF"
    with pytest.raises(RefusNote):
        carnet.retirer_piece("Autre", e["ligne"], e["texte"], "devis.pdf")
    # Supprimer l'élément : ses pièces jointes aussi vont dans la corbeille.
    e = el(carnet, "Devis de la cuisine", "Autre")
    carnet.supprimer("Autre", e["ligne"], e["texte"])
    assert not any(dossier.iterdir())
    assert (tmp_path / "Corbeille" / "Pièces jointes" / "devis (2).pdf").exists()


def test_noms_et_securite(carnet, tmp_path):
    carnet.ajouter("Tâches", "Photo")
    assert joindre(carnet, "Photo", r"C:\Users\moi\..\photo [1].jpg")["nom"] == "photo (1).jpg"
    assert el(carnet, "Photo")["pieces"] == ["photo (1).jpg"]
    with pytest.raises(RefusNote):
        joindre(carnet, "Photo", "   ")
    for nom in ("../Notes/Tâches.md", "..", ".secret", "inconnu.pdf", ""):
        with pytest.raises(RefusNote):
            carnet.chemin_piece(nom)
    assert carnet.chemin_piece("photo (1).jpg") == tmp_path / "Pièces jointes" / "photo (1).jpg"


def test_pas_envoyee_a_google(carnet):
    carnet.ajouter("Tâches", "Facture")
    joindre(carnet, "Facture", "facture.pdf")
    e = next(x for x in carnet.elements("Tâches") if x.texte == "Facture")
    assert etat_note(e)["titre"] == "Facture" and e.pieces == ("facture.pdf",)
    # Une modification venue de Google garde la pièce jointe.
    carnet.appliquer_synchro("Tâches", {}, [], [(e.ligne, e.texte, "g1")])
    e = next(x for x in carnet.elements("Tâches") if x.texte == "Facture")
    carnet.appliquer_synchro("Tâches", {"g1": {"texte": "Facture EDF", "fait": False}}, [], [])
    assert el(carnet, "Facture EDF")["pieces"] == ["facture.pdf"]


def test_serveur(carnet, tmp_path):
    ouverts = []
    from nestor.assistant import Assistant
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    s = creer_serveur(m, 0, carnet=carnet, assistant=Assistant(m, carnet, ouvrir=ouverts.append))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    port = s.server_address[1]

    def post(chemin, corps, entetes=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = {"X-Nestor": "1", "Content-Type": "application/json"}
        h.update(entetes or {})
        c.request("POST", chemin, corps if isinstance(corps, bytes) else json.dumps(corps), h)
        return json.loads(c.getresponse().read())
    try:
        carnet.ajouter("Tâches", "Plan de l'appartement")
        e = el(carnet, "Plan de l'appartement")
        q = urlencode({"chemin": "Tâches", "ligne": e["ligne"], "texte": e["texte"], "nom": "plan.png"})
        gros = bytes(range(256)) * 200                       # plus que la limite du JSON
        r = post("/notes/joindre?" + q, gros, {"Content-Type": "application/octet-stream"})
        assert r["ok"] and r["nom"] == "plan.png"
        assert (tmp_path / "Pièces jointes" / "plan.png").read_bytes() == gros
        assert not post("/notes/joindre?" + q, b"x", {"X-Nestor": "0"})["ok"]
        assert post("/notes/ouvrir-piece", {"nom": "plan.png"})["ok"]
        assert ouverts == [str(tmp_path / "Pièces jointes" / "plan.png")]
        # Un programme n'est pas lancé : on ouvre son dossier.
        q = urlencode({"chemin": "Tâches", "ligne": e["ligne"], "texte": e["texte"], "nom": "outil.exe"})
        post("/notes/joindre?" + q, b"MZ", {"Content-Type": "application/octet-stream"})
        r = post("/notes/ouvrir-piece", {"nom": "outil.exe"})
        assert r["ok"] and "programme" in r["reponse"] and ouverts[-1] == str(tmp_path / "Pièces jointes")
        assert not post("/notes/ouvrir-piece", {"nom": "../Notes/Tâches.md"})["ok"]
        r = post("/notes/retirer-piece", {"chemin": "Tâches", "ligne": e["ligne"], "texte": e["texte"],
                                          "nom": "plan.png"})
        assert r["ok"] and el(carnet, "Plan de l'appartement")["pieces"] == ["outil.exe"]
    finally:
        s.shutdown()
        s.server_close()


def test_fenetre_trouvee_par_son_titre():
    """Le fichier ouvert s'affiche derrière le navigateur : on retrouve sa fenêtre (la plus
    en avant) par son nom, sans l'extension, en ignorant la casse."""
    from nestor.fenetres import trouver
    titres = [(1, "Nestor — Notes - Google Chrome"), (2, "IMG19.jpg - IrfanView"),
              (3, "img19.jpg - IrfanView"), (4, "Devis cuisine - Word")]
    assert trouver("img19", titres) == 2
    assert trouver("Devis cuisine", titres) == 4
    assert trouver("absent", titres) is None and trouver("  ", titres) is None
