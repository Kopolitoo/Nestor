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
    r = a.phrase("Nestor, ajoute une tâche")
    assert r.details["question"] == "Comment voulez-vous appeler la tâche ?"
    r = a.repondre("Appeler le déménageur")
    assert r.details["question"] == "« Appeler le déménageur » : quand voulez-vous un rappel ?"
    r = a.repondre("demain à 10 heures")
    assert r.ok and elements(a, "Tâches") == ["Appeler le déménageur — rappel : demain à 10 heures"]
    r = a.phrase("ajoute une tâche résilier la box")
    r = a.repondre("pas de rappel")
    assert r.reponse == "Tâche « résilier la box » ajoutée."
    assert elements(a, "Tâches")[-1] == "résilier la box"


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
