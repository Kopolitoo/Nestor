"""Rappels : montrés une seule fois, à l'heure, même après un redémarrage."""

from datetime import datetime, timedelta

from nestor.notes import Carnet
from nestor.rappels import Rappels, xml_notification

T0 = datetime(2026, 12, 6, 10, 0)


def preparer(tmp_path):
    carnet = Carnet(tmp_path / "Notes")
    carnet.creer_liste("Tâches")
    carnet.ajouter("Tâches", "Appeler le déménageur", rappel=T0 + timedelta(minutes=30))
    carnet.ajouter("Tâches", "Résilier la box", rappel=T0 + timedelta(days=1))
    carnet.ajouter("Tâches", "Vieux rappel", rappel=T0 - timedelta(days=2))
    carnet.ajouter("Tâches", "Sans rappel")
    return carnet


def test_montre_a_l_heure_et_une_seule_fois(tmp_path):
    carnet = preparer(tmp_path)
    vus, heure = [], [T0]
    r = Rappels(carnet, notifier=lambda *a: vus.append(a), maintenant=lambda: heure[0])
    assert r.verifier() == [] and vus == []               # trop tôt ; le vieux est ignoré
    heure[0] = T0 + timedelta(minutes=30)
    assert [x["texte"] for x in r.verifier()] == ["Appeler le déménageur"]
    titre, texte, lien = vus[0]
    assert titre == "⏰ Rappel — Tâches" and texte == "Appeler le déménageur"
    assert lien == "http://127.0.0.1:8765/notes#T%C3%A2ches"
    assert r.verifier() == []                              # pas deux fois

    # Après redémarrage, la mémoire est relue : toujours pas deux fois.
    r2 = Rappels(carnet, notifier=lambda *a: vus.append(a), maintenant=lambda: heure[0])
    assert r2.verifier() == [] and len(vus) == 1
    assert (tmp_path / "rappels_montres.json").exists()


def test_rappel_manque_montre_en_retard(tmp_path):
    carnet = preparer(tmp_path)
    vus = []
    r = Rappels(carnet, notifier=lambda *a: vus.append(a),
                maintenant=lambda: T0 + timedelta(hours=3))
    r.verifier()
    assert vus[0][1].startswith("Appeler le déménageur\n(prévu aujourd'hui à 10 h 30)")


def test_tache_faite_pas_de_rappel(tmp_path):
    carnet = preparer(tmp_path)
    e = carnet.lire("Tâches")["elements"][0]
    carnet.cocher("Tâches", e["ligne"], e["texte"], True)
    vus = []
    Rappels(carnet, notifier=lambda *a: vus.append(a),
            maintenant=lambda: T0 + timedelta(hours=1)).verifier()
    assert vus == []


def test_notification_ratee_reessayee(tmp_path):
    carnet = preparer(tmp_path)

    def panne(*a):
        raise OSError("pas de PowerShell")
    r = Rappels(carnet, notifier=panne, maintenant=lambda: T0 + timedelta(hours=1))
    assert r.verifier() == []
    vus = []
    r.notifier = lambda *a: vus.append(a)
    assert len(r.verifier()) == 1


def test_xml_echappe():
    x = xml_notification("A & B", "<pain>", 'http://x/notes#a"b')
    assert "A &amp; B" in x and "&lt;pain&gt;" in x and "a&quot;b" in x


def test_serveur_ajouter_avec_rappel(tmp_path):
    import http.client, json, threading
    import faux
    from nestor.maison import Maison
    from nestor.serveur import creer_serveur
    carnet = Carnet(tmp_path / "Notes")
    carnet.creer_liste("Tâches")
    s = creer_serveur(Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante), 0,
                      carnet=carnet)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def poster(corps):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", "/notes/ajouter", body=json.dumps(corps),
                  headers={"X-Nestor": "1", "Content-Type": "application/json"})
        return json.loads(c.getresponse().read())
    try:
        r = poster({"chemin": "Tâches", "texte": "appeler Paul demain à 10 h", "avec_date": True})
        assert r["ok"] and "rappel demain" in r["reponse"]
        r = poster({"chemin": "Tâches", "texte": "arroser", "rappel": "dans 2 heures"})
        assert r["ok"]
        assert not poster({"chemin": "Tâches", "texte": "x", "rappel": "un jour"})["ok"]
        r = poster({"chemin": "Tâches", "texte": "lire demain"})       # sans avec_date : tel quel
        textes = {e["texte"]: e.get("rappel") for e in carnet.lire("Tâches")["elements"]}
        assert textes["appeler Paul"].endswith("10:00") and textes["arroser"]
        assert textes["lire demain"] is None and "x" not in textes
    finally:
        s.shutdown()
        s.server_close()
