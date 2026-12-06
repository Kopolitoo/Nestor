"""L'assistant : phrases des notes, questions de suivi, et la domotique qui passe toujours."""

import pytest

import faux
from nestor.assistant import Assistant
from nestor.maison import Maison
from nestor.notes import Carnet


@pytest.fixture
def a(tmp_path):
    ouverts = []
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    assistant = Assistant(m, Carnet(tmp_path / "Notes"), ouvrir=ouverts.append)
    assistant.ouverts = ouverts
    return assistant


def elements(a, chemin):
    return [e["texte"] for e in a.carnet.lire(chemin)["elements"]]


@pytest.mark.parametrize("phrase,note,liste", [
    ("ajoute du pain à la liste des courses", "du pain", "Courses"),
    ("Nestor, ajoute du pain à la liste des courses.", "du pain", "Courses"),
    ("Ajoute bananes aux courses", "bananes", "Courses"),
    ("ajoute passer à la boulangerie à la liste des courses", "passer à la boulangerie", "Courses"),
    ("ajoute Le micro coupe la fin des phrases dans la liste Vocea",
     "Le micro coupe la fin des phrases", "Projets/Vocea"),
    ("note pour Vocea : le micro coupe trop tôt", "le micro coupe trop tôt", "Projets/Vocea"),
    ("ajoute un support de tablette à mes idées", "un support de tablette", "Idées"),
    ("rajoute du café dans les courses", "du café", "Courses"),
])
def test_ajouter(a, phrase, note, liste):
    r = a.phrase(phrase)
    assert r.ok, r.reponse
    assert elements(a, liste) == [note]
    assert r.reponse == f"« {note} » ajouté à {liste.rpartition('/')[2]}."


def test_ajouter_sans_liste_puis_question(a):
    r = a.phrase("ajoute du lait")
    assert r.details == {"question": "« du lait » : dans quelle liste ?", "attente": "texte"}
    r = a.repondre("les nouilles")                     # liste inconnue : on redemande
    assert not r.ok and r.details["question"] == "Dans quelle liste ?"
    r = a.repondre("les courses")
    assert r.ok and elements(a, "Courses") == ["du lait"]
    assert not a.repondre("encore").ok                 # plus de question en attente


def test_creer_liste(a):
    r = a.phrase("Nestor, crée une liste appelée Cartons")
    assert r.ok and r.reponse == "Liste « Cartons » créée."
    r = a.phrase("crée une nouvelle liste qui s'appelle pièces détachées dans le groupe Déménagement")
    assert r.reponse == "Liste « Pièces détachées » créée dans Déménagement."
    assert a.carnet.trouver_liste("pièces détachées") == "Déménagement/Pièces détachées"


def test_creer_liste_avec_question(a):
    r = a.phrase("crée une liste")
    assert r.details["question"] == "Comment voulez-vous appeler la nouvelle liste ?"
    r = a.repondre("Bricolage.")
    assert r.ok and a.carnet.trouver_liste("bricolage") == "Bricolage"


def test_annuler(a):
    a.phrase("crée une liste")
    assert a.repondre("annule").reponse == "Annulé."
    assert a.carnet.trouver_liste("annule") is None


def test_montrer(a):
    r = a.phrase("montre la liste des courses")
    assert r.ok and a.ouverts == ["http://127.0.0.1:8765/notes#Courses"]
    a.phrase("affiche la liste Vocea")
    assert a.ouverts[-1] == "http://127.0.0.1:8765/notes#Projets%2FVocea"
    a.phrase("ouvre les notes")
    assert a.ouverts[-1] == "http://127.0.0.1:8765/notes"


def test_tache(a):
    from datetime import datetime, timedelta
    demain10 = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0,
                                                            microsecond=0)
    r = a.phrase("Nestor, ajoute une tâche")
    assert r.details["question"] == "Comment voulez-vous appeler la tâche ?"
    r = a.repondre("Appeler le déménageur")
    assert r.details["question"] == "« Appeler le déménageur » : quand voulez-vous un rappel ?"
    r = a.repondre("demain à 10 heures")
    assert r.ok and r.reponse.startswith("Tâche « Appeler le déménageur » ajoutée, rappel demain (")
    e = a.carnet.lire("Tâches")["elements"][0]
    assert e["texte"] == "Appeler le déménageur" and e["rappel"] == demain10.strftime("%Y-%m-%d %H:%M")
    assert (a.carnet.racine / "Tâches.md").read_text(encoding="utf-8").endswith(
        f"- [ ] Appeler le déménageur ⏰ {demain10:%Y-%m-%d %H:%M}\n")
    r = a.phrase("ajoute une tâche résilier la box")
    r = a.repondre("pas de rappel")
    assert r.reponse == "Tâche « résilier la box » ajoutée."
    assert elements(a, "Tâches")[-1] == "résilier la box"


def test_tache_en_une_phrase(a):
    r = a.phrase("Nestor, ajoute une tâche passer à la poste demain à 14 h")
    assert r.ok and "rappel demain" in r.reponse
    assert a.carnet.rappels()[0]["texte"] == "passer à la poste"


def test_tache_date_incomprise(a):
    a.phrase("ajoute une tâche arroser")
    r = a.repondre("quand il pleuvra")
    assert r.details["question"].startswith("Je n'ai pas compris la date.")
    r = a.repondre("un de ces jours")
    assert r.ok and r.reponse == "Date non comprise : Tâche « arroser » ajoutée, sans rappel."
    assert a.carnet.rappels() == []


@pytest.mark.parametrize("phrase,reponse", [
    ("allume la télé", "Télévision allumée."),
    ("Nestor, allume la télé", "Télévision allumée."),
    ("mets en marche la télé", "Télévision allumée."),
])
def test_domotique_toujours_comprise(a, phrase, reponse):
    r = a.phrase(phrase)
    assert r.ok and r.reponse == reponse
    assert all(not x["total"] for x in a.carnet.listes())       # aucune note ajoutée


def test_sans_carnet(tmp_path):
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    a = Assistant(m, None, ouvrir=lambda u: None)
    assert a.phrase("allume la télé").ok
    assert not a.phrase("ajoute du pain à la liste des courses").ok


# ------------------------------------------------------------------ partage
def test_texte_partage(a):
    for t in ("du pain", "café", "Idée\nsuite de l'idée"):
        a.carnet.ajouter("Courses", t)
    e = a.carnet.lire("Courses")["elements"][1]
    a.carnet.cocher("Courses", e["ligne"], e["texte"], True)
    assert a.carnet.texte_partage("Courses")["texte"] == \
        "*Courses*\n• du pain\n• Idée\n   suite de l'idée"
    assert a.carnet.texte_partage("Courses", avec_faits=True)["texte"] == \
        "*Courses*\n• du pain\n✓ ~café~\n• Idée\n   suite de l'idée"


def test_partage_liste_vide_refuse(a):
    r = a.phrase("partage la liste des courses")
    assert not r.ok and r.reponse == "La liste « Courses » est vide."
    assert a.ouverts == []


@pytest.mark.parametrize("phrase,debut", [
    ("partage la liste des courses", "whatsapp://send?text=%2ACourses%2A%0A%E2%80%A2%20du%20pain"),
    ("Nestor, envoie les courses à Marie par WhatsApp", "whatsapp://send?text=%2ACourses%2A"),
    ("envoie la liste des courses par mail", "mailto:?subject=Courses&body=%2ACourses%2A%0D%0A"),
])
def test_partager_a_la_voix(a, phrase, debut):
    a.carnet.ajouter("Courses", "du pain")
    r = a.phrase(phrase)
    assert r.ok, r.reponse
    assert a.ouverts[-1].startswith(debut)


def test_partager_liste_inconnue_va_a_la_domotique(a):
    r = a.phrase("partage la liste des vacances")
    assert not r.ok and a.ouverts == []


def test_serveur_partage(tmp_path):
    import http.client, json, threading
    ouverts = []
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    carnet = Carnet(tmp_path / "Notes")
    carnet.ajouter("Courses", "du pain")
    from nestor.serveur import creer_serveur
    s = creer_serveur(m, 0, carnet=carnet, assistant=Assistant(m, carnet, ouvrir=ouverts.append))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("GET", "/notes/partage?chemin=Courses")
        r = json.loads(c.getresponse().read())
        assert r["texte"] == "*Courses*\n• du pain"
        c.request("POST", "/notes/partager", body=json.dumps({"chemin": "Courses", "canal": "email"}),
                  headers={"X-Nestor": "1", "Content-Type": "application/json"})
        r = json.loads(c.getresponse().read())
        assert r["ok"] and ouverts[-1].startswith("mailto:?subject=Courses")
        c.request("POST", "/notes/partager", body=json.dumps({"chemin": "Courses", "canal": "pigeon"}),
                  headers={"X-Nestor": "1", "Content-Type": "application/json"})
        assert json.loads(c.getresponse().read())["ok"] is False
    finally:
        s.shutdown()
        s.server_close()
