import faux
from faux import CONFIG, fabrique_appareil, fabrique_imprimante
from nestor.maison import Maison


def nouvelle_maison():
    fabrique_imprimante.etat = dict(faux.ETAT_K1)
    return Maison(CONFIG, fabrique_appareil, fabrique_imprimante)


def test_allumer_par_phrase():
    m = nouvelle_maison()
    r = m.phrase("allume la lumière")
    assert r.ok and r.reponse == "Lumière allumée."
    assert m.appareils["lumiere"].allume


def test_accord_masculin():
    m = nouvelle_maison()
    r = m.executer("allumer", "ordinateur")
    assert r.reponse == "Ordinateur allumé."


def test_eteindre_interdit():
    m = nouvelle_maison()
    m.appareils["ordinateur"].allume = True
    r = m.phrase("éteins l'ordinateur", confirme=True)
    assert not r.ok and "protection" in r.reponse
    assert m.appareils["ordinateur"].allume          # rien n'a été coupé


def test_eteindre_demande_confirmation():
    m = nouvelle_maison()
    prise = m.appareils["radiateur"]
    prise.allume = True
    r = m.executer("eteindre", "radiateur")
    assert not r.ok and r.confirmation == "Éteindre le radiateur ?"
    assert prise.allume and prise.ordres == []
    r = m.executer("eteindre", "radiateur", confirme=True)
    assert r.ok and not prise.allume


def test_si_consomme_plus_de_4_watts():
    m = nouvelle_maison()
    prise = m.appareils["3d"]
    prise.allume, prise.watts = True, 85.0
    r = m.phrase("éteins la prise 3D")
    assert r.confirmation == "3D consomme 85 watts. L'éteindre (elle alimente K1 et Ender) ?" and prise.allume
    assert m.phrase("éteins la prise 3D", confirme=True).ok and not prise.allume


def test_si_consomme_au_repos_pas_de_question():
    m = nouvelle_maison()
    prise = m.appareils["3d"]
    prise.allume, prise.watts = True, 2.5
    r = m.phrase("éteins la prise 3D")
    assert r.ok and r.confirmation is None and not prise.allume


def test_si_consomme_inconnu_demande():
    m = nouvelle_maison()
    prise = m.appareils["3d"]
    prise.allume, prise.watts = True, None
    assert m.phrase("éteins la prise 3D").confirmation == "Éteindre la 3D (elle alimente K1 et Ender) ?"


def test_impression_en_cours_demande_confirmation():
    m = nouvelle_maison()
    fabrique_imprimante.etat = {**faux.ETAT_K1, "state": 1, "printProgress": 45}
    avant = m.appareils["3d"].cfg.protection
    m.appareils["3d"].cfg.protection = "aucune"
    try:
        m.appareils["3d"].allume = True
        r = m.executer("eteindre", "3d")
        assert r.confirmation and "K1 est en train d'imprimer (45 %)" in r.confirmation
        assert m.appareils["3d"].allume
    finally:
        m.appareils["3d"].cfg.protection = avant


def test_allumer_sans_confirmation():
    m = nouvelle_maison()
    r = m.executer("allumer", "3d")
    assert r.ok and r.confirmation is None


def test_hors_ligne():
    m = nouvelle_maison()
    m.appareils["television"].hors_ligne = True
    r = m.phrase("allume la télé")
    assert not r.ok and r.reponse == "L'appareil ne répond pas."


def test_consommation():
    m = nouvelle_maison()
    m.appareils["television"].allume = True
    assert m.phrase("combien consomme la télé").reponse == "Télévision : 85 watts."


def test_etat_question():
    m = nouvelle_maison()
    m.appareils["television"].allume = True
    assert m.phrase("est-ce que la télé est allumée").reponse == "Télévision est allumée. 85 watts."


def test_luminosite_et_couleur():
    m = nouvelle_maison()
    assert m.phrase("lumière à 30 %").reponse == "Lumière à 30 %."
    assert m.appareils["lumiere"].lum == 30
    assert m.phrase("baisse la lumière").reponse == "Lumière à 10 %."
    assert m.phrase("lumière en bleu").ok
    assert m.appareils["lumiere"].rgb == (0, 60, 255)
    # Depuis un bouton de Prunel : nom de couleur
    assert m.executer("couleur", "lumiere", "rouge").ok
    assert m.appareils["lumiere"].rgb == (255, 0, 0)
    assert m.executer("couleur", "lumiere", "blanc chaud").reponse == "Lumière en blanc chaud."
    assert m.appareils["lumiere"].temp == 0
    assert m.phrase("lumière en jaune").reponse == "Lumière en jaune."
    assert m.phrase("lumière blanche").reponse == "Lumière en blanc."
    assert m.phrase("lumière bleue").reponse == "Lumière en bleu."


def test_deux_ampoules():
    m = nouvelle_maison()
    assert m.phrase("salon à 20 %").reponse == "Lampe du salon à 20 %."
    assert m.appareils["lampe-du-salon"].lum == 20 and m.appareils["lampe-du-salon"].allume
    assert m.phrase("allume la lampe du salon").reponse == "Lampe du salon allumée."
    assert m.phrase("salon en jaune").ok
    assert m.appareils["lampe-du-salon"].rgb == (255, 210, 0)
    assert m.appareils["lumiere"].rgb is None             # l'autre ampoule n'a pas bougé
    assert m.phrase("lumière à 50 %").reponse == "Lumière à 50 %."


def test_comprendre_n_execute_rien():
    m = nouvelle_maison()
    assert m.comprendre("allume la télé") == {
        "compris": True, "intention": {"action": "allumer", "cible": "television", "valeur": None}}
    assert not m.appareils["television"].allume
    assert m.comprendre("bonjour à tous") == {"compris": False}


def test_listes():
    m = nouvelle_maison()
    l = m.listes()
    assert "lampe du salon" in l["ampoules"] and "salon" in l["ampoules"]
    assert "télévision" in l["appareils"] and "télé" in l["appareils"]
    assert "jaune" in l["couleurs"] and "K1" in l["imprimantes"]


def test_couleur_inconnue_ou_valeur_fausse():
    m = nouvelle_maison()
    assert not m.executer("couleur", "lumiere", "chartreuse").ok
    assert m.executer("luminosite", "lumiere", "beaucoup").reponse == "Valeur incorrecte."


def test_impression():
    m = nouvelle_maison()
    assert m.phrase("où en est l'impression").reponse == "K1 : libre. Buse 19 degrés, plateau 19."
    fabrique_imprimante.etat = {**faux.ETAT_K1, "state": 1, "printProgress": 45,
                                "printLeftTime": 4800, "nozzleTemp": "210.2", "bedTemp0": "60"}
    assert m.phrase("où en est l'impression").reponse == (
        "K1 : impression, 45 %, encore 1 h 20. Buse 210 degrés, plateau 60.")


def test_pas_compris():
    m = nouvelle_maison()
    r = m.phrase("quelle heure est-il")
    assert not r.ok and r.details["compris"] is False
