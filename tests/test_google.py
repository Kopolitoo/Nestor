"""Synchronisation Google Tasks, avec un faux Google en mémoire (sans réseau)."""

import itertools
from datetime import datetime

import pytest

from nestor.google_taches import Google, synchroniser_liste
from nestor.notes import Carnet


class FauxGoogle:
    def __init__(self):
        self.taches_dict: dict[str, dict] = {}
        self._n = itertools.count(1)
        self.appels = []

    autres_listes = []

    def liste(self, liste_id):
        return {"id": "LISTE1"}

    def listes(self):
        return [{"id": "LISTE1", "title": "Liste principale"}] + self.autres_listes

    def taches(self, liste_id):                 # même nom que l'API réelle
        return [dict(t) for t in self.taches_dict.values()]

    def inserer(self, liste_id, corps):
        t = {"id": f"g{next(self._n)}", **{k: v for k, v in corps.items() if v is not None}}
        self.taches_dict[t["id"]] = t
        self.appels.append(("inserer", t["id"]))
        return t

    def modifier(self, liste_id, tache_id, corps):
        t = self.taches_dict[tache_id]
        for k, v in corps.items():
            if v is None:
                t.pop(k, None)
            else:
                t[k] = v
        self.appels.append(("modifier", tache_id))
        return t

    def supprimer(self, liste_id, tache_id):
        self.taches_dict.pop(tache_id, None)
        self.appels.append(("supprimer", tache_id))


@pytest.fixture
def g():
    return FauxGoogle()


@pytest.fixture
def carnet(tmp_path):
    c = Carnet(tmp_path / "Notes")
    c.creer_liste("Tâches")
    return c


def textes(carnet):
    return [(e.texte, e.fait, e.rappel) for e in carnet.elements("Tâches")]


def synchro(carnet, g, inst):
    return synchroniser_liste(carnet, "Tâches", g, "LISTE1", inst)


def test_aller_retour(carnet, g):
    carnet.ajouter("Tâches", "Appeler Paul", rappel=datetime(2026, 12, 10, 14, 30))
    carnet.ajouter("Tâches", "Idée\nsuite de l'idée")
    inst, compte = synchro(carnet, g, {})
    assert compte == {"vers_google": 2, "depuis_google": 0}
    t1, t2 = g.taches_dict["g1"], g.taches_dict["g2"]
    assert t1["title"] == "Appeler Paul" and t1["due"] == "2026-12-10T00:00:00.000Z"
    assert t2["title"] == "Idée" and t2["notes"] == "suite de l'idée"
    # l'identifiant est noté dans le fichier, invisible dans la page
    brut = (carnet.racine / "Tâches.md").read_text(encoding="utf-8")
    assert "- [ ] Appeler Paul ⏰ 2026-12-10 14:30 <!--gt:g1-->" in brut
    assert carnet.lire("Tâches")["elements"][0]["texte"] == "Appeler Paul"

    # rien n'a changé : aucun appel
    g.appels.clear()
    inst, compte = synchro(carnet, g, inst)
    assert compte == {"vers_google": 0, "depuis_google": 0} and g.appels == []

    # cochée dans Google -> cochée ici ; l'heure du rappel est gardée
    g.taches_dict["g1"]["status"] = "completed"
    inst, compte = synchro(carnet, g, inst)
    assert compte["depuis_google"] == 1
    assert textes(carnet)[0] == ("Appeler Paul", True, datetime(2026, 12, 10, 14, 30))

    # échéance changée dans Google -> jour changé, heure gardée
    g.taches_dict["g1"]["due"] = "2026-12-12T00:00:00.000Z"
    inst, _ = synchro(carnet, g, inst)
    assert textes(carnet)[0][2] == datetime(2026, 12, 12, 14, 30)

    # décochée ici -> décochée dans Google
    e = carnet.lire("Tâches")["elements"][0]
    carnet.cocher("Tâches", e["ligne"], e["texte"], False)
    inst, compte = synchro(carnet, g, inst)
    assert compte["vers_google"] == 1 and g.taches_dict["g1"]["status"] == "needsAction"
    assert "completed" not in g.taches_dict["g1"]


def test_ajouts_et_suppressions(carnet, g):
    carnet.ajouter("Tâches", "A")
    carnet.ajouter("Tâches", "B")
    inst, _ = synchro(carnet, g, {})
    # nouvelle dans Google (avec échéance), ancienne terminée ignorée, B supprimée dans Google
    g.taches_dict["x9"] = {"id": "x9", "title": "Acheter des cartons", "status": "needsAction",
                           "due": "2026-12-08T00:00:00.000Z"}
    g.taches_dict["x8"] = {"id": "x8", "title": "Vieille tâche", "status": "completed"}
    del g.taches_dict["g2"]
    inst, compte = synchro(carnet, g, inst)
    assert compte["depuis_google"] == 2
    assert textes(carnet) == [("A", False, None),
                              ("Acheter des cartons", False, datetime(2026, 12, 8, 9, 0))]
    # supprimée ici -> supprimée dans Google
    e = carnet.lire("Tâches")["elements"][0]
    carnet.supprimer("Tâches", e["ligne"], e["texte"])
    inst, compte = synchro(carnet, g, inst)
    assert "g1" not in g.taches_dict and compte["vers_google"] == 1
    assert set(inst) == {"x9"}


def test_changee_des_deux_cotes_ici_gagne(carnet, g):
    carnet.ajouter("Tâches", "A")
    inst, _ = synchro(carnet, g, {})
    g.taches_dict["g1"]["title"] = "A (Google)"
    e = carnet.lire("Tâches")["elements"][0]
    carnet.cocher("Tâches", e["ligne"], e["texte"], True)
    synchro(carnet, g, inst)
    assert g.taches_dict["g1"]["title"] == "A" and g.taches_dict["g1"]["status"] == "completed"
    assert textes(carnet) == [("A", True, None)]


def test_modif_pendant_la_synchro_gardee(carnet, g):
    """Une note ajoutée pendant la synchro n'est pas écrasée."""
    carnet.ajouter("Tâches", "A")
    vraie = g.inserer

    def inserer_et_dicter(liste_id, corps):
        carnet.ajouter("Tâches", "dictée pendant la synchro")
        return vraie(liste_id, corps)
    g.inserer = inserer_et_dicter
    inst, _ = synchro(carnet, g, {})
    g.inserer = vraie
    assert [t for t, *_ in textes(carnet)] == ["A", "dictée pendant la synchro"]
    assert carnet.elements("Tâches")[0].gid == "g1"
    synchro(carnet, g, inst)                       # la nouvelle part à la synchro suivante
    assert carnet.elements("Tâches")[1].gid == "g2"


def test_service(tmp_path, carnet, g):
    carnet.ajouter("Tâches", "A")
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    assert service.resume()["connecte"] is False and service.resume()["client"] is False
    (tmp_path / "google_jeton.json").write_text("{}", encoding="utf-8")
    assert service.synchroniser() == {"vers_google": 1, "depuis_google": 0}
    assert service.etat["listes"]["Tâches"]["google"] == "LISTE1"     # @default résolu
    # l'état est gardé entre deux démarrages
    service2 = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    assert set(service2.etat["listes"]["Tâches"]["instantane"]) == {"g1"}
    service2.deconnecter()
    assert not (tmp_path / "google_jeton.json").exists()


def test_serveur(tmp_path, carnet, g):
    import http.client, json, threading
    import faux
    from nestor.maison import Maison
    from nestor.serveur import creer_serveur
    carnet.ajouter("Tâches", "A")
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    s = creer_serveur(Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante), 0,
                      carnet=carnet, google=service)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def appel(methode, chemin):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request(methode, chemin, body="{}", headers={"X-Nestor": "1"})
        return json.loads(c.getresponse().read())
    try:
        assert appel("GET", "/google/etat")["connecte"] is False
        r = appel("POST", "/google/connecter")
        assert not r["ok"] and "client_secret" in r["reponse"]
        (tmp_path / "google_jeton.json").write_text("{}", encoding="utf-8")
        r = appel("POST", "/google/synchroniser")
        assert r["ok"] and r["reponse"] == "Synchronisé : 1 vers Google, 0 depuis Google."
        assert appel("GET", "/google/etat")["derniere"]
    finally:
        s.shutdown()
        s.server_close()


def test_toutes_les_listes(tmp_path, carnet, g):
    """Chaque liste Google a sa liste dans le groupe « Google » ; une liste supprimée dans
    Google n'est plus suivie mais reste dans Nestor."""
    taches_par_liste = {"LISTE1": {}, "H": {"h1": {"id": "h1", "title": "Dossier MDPH",
                                                  "status": "needsAction"}}}
    g.autres_listes = [{"id": "H", "title": "handicap"}]
    g.taches = lambda lid: [dict(t) for t in taches_par_liste[lid].values()]
    (tmp_path / "google_jeton.json").write_text("{}", encoding="utf-8")
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    assert service.synchroniser()["depuis_google"] == 1
    assert sorted(service.etat["listes"]) == ["Google/Handicap", "Tâches"]
    assert [e.texte for e in carnet.elements("Google/Handicap")] == ["Dossier MDPH"]
    g.autres_listes = []
    service.synchroniser()
    assert sorted(service.etat["listes"]) == ["Tâches"]
    assert carnet.elements("Google/Handicap")                      # gardée dans Nestor


def test_supprimer_une_liste_reliee(tmp_path, carnet, g):
    """Supprimée ici : supprimée dans Google, et pas recréée ; la principale est refusée."""
    from nestor.notes import RefusNote
    taches_par_liste = {"LISTE1": {}, "H": {}}
    g.autres_listes = [{"id": "H", "title": "handicap"}]
    g.taches = lambda lid: [dict(t) for t in taches_par_liste[lid].values()]
    g.supprimer_liste = lambda lid: (g.appels.append(("supprimer_liste", lid)),
                                     g.autres_listes.clear())
    (tmp_path / "google_jeton.json").write_text("{}", encoding="utf-8")
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    service.synchroniser()
    assert service.lien_liste("Google/Handicap") == "liee"
    assert service.lien_liste("Tâches") == "principale"
    with pytest.raises(RefusNote):
        service.verifier_suppression("Tâches")
    service.verifier_suppression("Google/Handicap")
    r = carnet.supprimer_liste("Google/Handicap")
    assert r["nombre"] == 0 and (tmp_path / "Corbeille").is_dir()
    service.liste_supprimee("Google/Handicap")
    service.synchroniser()
    assert ("supprimer_liste", "H") in g.appels
    assert sorted(service.etat["listes"]) == ["Tâches"]
    assert service.etat["listes_a_supprimer"] == []
    assert not any(x["chemin"].startswith("Google/") for x in carnet.listes())


def test_renommer_une_liste_reliee(tmp_path, carnet, g):
    import http.client, json, threading
    import faux
    from nestor.assistant import Assistant
    from nestor.maison import Maison
    from nestor.serveur import creer_serveur
    renommees = []
    g.renommer_liste = lambda liste_id, titre: renommees.append((liste_id, titre))
    g.autres_listes = [{"id": "LISTE2", "title": "handicap"}]
    carnet.ajouter("Tâches", "A")
    (tmp_path / "google_jeton.json").write_text("{}", encoding="utf-8")
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    service.synchroniser()
    assert service.lien_liste("Google/Handicap") == "liee"
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    s = creer_serveur(m, 0, carnet=carnet, google=service)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def post(chemin, corps):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", chemin, json.dumps(corps), {"X-Nestor": "1", "Content-Type": "application/json"})
        return json.loads(c.getresponse().read())
    try:
        # La liste principale renommée : toujours la principale, le nom part vers Google.
        assert post("/notes/renommer", {"chemin": "Tâches", "nom": "Liste de kopolito", "groupe": ""})["ok"]
        assert service.lien_liste("Liste de kopolito") == "principale"
        assert carnet.liste_taches() == "Liste de kopolito"
        service.synchroniser()
        assert renommees == [("LISTE1", "Liste de kopolito")]
        assert "Tâches" not in {x["chemin"] for x in carnet.listes()}       # pas recréée
        # Le groupe renommé : les listes reliées le suivent.
        assert post("/notes/renommer-groupe", {"groupe": "Google", "nom": "Mes listes Google"})["ok"]
        assert service.lien_liste("Mes listes Google/Handicap") == "liee"
        service.synchroniser()
        chemins = {x["chemin"] for x in carnet.listes()}
        assert "Mes listes Google/Handicap" in chemins and not {"Tâches", "Google/Handicap"} & chemins
        # La voix range les tâches dans la liste renommée.
        a = Assistant(m, carnet)
        a.phrase("ajoute une tâche appeler Paul")
        assert a.repondre("pas de rappel").ok
        assert [e["texte"] for e in carnet.lire("Liste de kopolito")["elements"]][-1] == "appeler Paul"
        # (l'état est gardé entre deux démarrages)
        assert Google(carnet, dossier=tmp_path, fabrique_api=lambda: g).lien_liste("Liste de kopolito") == "principale"
    finally:
        s.shutdown()
        s.server_close()
        g.autres_listes = []


def test_liste_creee_dans_le_groupe_google(tmp_path, carnet, g):
    """Une liste créée (ou déplacée) dans le groupe « Google » est créée dans Google Tasks,
    avec ses éléments ; une liste supprimée dans Google n'y revient pas."""
    taches_par_liste = {"LISTE1": {}}
    creees = []

    def creer_liste(titre):
        gid = f"N{len(creees) + 1}"
        creees.append((gid, titre))
        taches_par_liste[gid] = {}
        g.autres_listes = g.autres_listes + [{"id": gid, "title": titre}]
        return {"id": gid, "title": titre}

    def inserer(liste_id, corps):
        t = {"id": f"t{sum(map(len, taches_par_liste.values())) + 1}", **corps}
        taches_par_liste[liste_id][t["id"]] = t
        return t

    g.autres_listes = []
    g.creer_liste = creer_liste
    g.inserer = inserer
    g.taches = lambda lid: [dict(t) for t in taches_par_liste[lid].values()]
    (tmp_path / "google_jeton.json").write_text("{}", encoding="utf-8")
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    carnet.creer_liste("Cartons", "Google")
    carnet.ajouter("Google/Cartons", "Cuisine")
    carnet.creer_liste("Bricolage")                    # hors du groupe : reste locale
    assert service._listes_a_envoyer() == ["Google/Cartons"]
    assert service.synchroniser() == {"vers_google": 1, "depuis_google": 0}
    assert creees == [("N1", "Cartons")]
    assert service.lien_liste("Google/Cartons") == "liee"
    assert [t["title"] for t in taches_par_liste["N1"].values()] == ["Cuisine"]
    service.synchroniser()
    assert creees == [("N1", "Cartons")]                # pas deux fois
    assert "Bricolage" not in service.etat["listes"]

    # Déplacée dans le groupe : envoyée elle aussi.
    carnet.renommer_liste("Bricolage", "Bricolage", "Google")
    service.liste_renommee("Bricolage", "Google/Bricolage", "Bricolage")
    service.synchroniser()
    assert creees[-1] == ("N2", "Bricolage") and service.lien_liste("Google/Bricolage") == "liee"

    # Supprimée dans Google : gardée ici, pas renvoyée, même renommée dans le groupe.
    g.autres_listes = [l for l in g.autres_listes if l["id"] != "N1"]
    service.synchroniser()
    assert "Google/Cartons" not in service.etat["listes"] and len(creees) == 2
    assert carnet.elements("Google/Cartons")
    carnet.renommer_liste("Google/Cartons", "Vieux cartons", "Google")
    service.liste_renommee("Google/Cartons", "Google/Vieux cartons", "Vieux cartons")
    service.synchroniser()
    assert len(creees) == 2 and service.etat["detachees"] == ["Google/Vieux cartons"]
    # (l'état est gardé entre deux démarrages)
    assert Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)._listes_a_envoyer() == []
    # Supprimée ici : elle est oubliée.
    carnet.supprimer_liste("Google/Vieux cartons")
    service.liste_supprimee("Google/Vieux cartons")
    assert service.etat["detachees"] == []


def test_creer_une_liste_par_la_page_reveille_la_synchro(tmp_path, carnet, g):
    import http.client, json, threading
    import faux
    from nestor.maison import Maison
    from nestor.serveur import creer_serveur
    service = Google(carnet, dossier=tmp_path, fabrique_api=lambda: g)
    s = creer_serveur(Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante), 0,
                      carnet=carnet, google=service)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", "/notes/creer", json.dumps({"nom": "Films", "groupe": "Google"}),
                  {"X-Nestor": "1", "Content-Type": "application/json"})
        assert json.loads(c.getresponse().read())["ok"]
        assert service._reveil.is_set()
        assert service._listes_a_envoyer() == ["Google/Films"]
    finally:
        s.shutdown()
        s.server_close()
