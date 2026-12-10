"""Agenda : fichiers, phrases de Vocea, synchro Google Agenda (faux Google), rappels."""

import itertools
from datetime import date, datetime, timedelta

import pytest

import faux
from nestor.agenda import Agenda, Evenement
from nestor.assistant import Assistant
from nestor.google_agenda import depuis_google, synchroniser_agenda
from nestor.maison import Maison
from nestor.notes import RefusNote
from nestor.rappels import Rappels

DEMAIN = date.today() + timedelta(days=1)


@pytest.fixture
def ag(tmp_path):
    return Agenda(tmp_path / "Agenda")


# ---------------------------------------------------------------- fichiers
def test_fichier_lisible_et_relu(ag):
    ag.ajouter("Principal", "dentiste", datetime(2026, 12, 8, 10, 0), lieu="12 rue des Lilas")
    ag.ajouter("Principal", "Noël", datetime(2026, 12, 25), journee=True)
    ag.ajouter("Principal", "Vacances", datetime(2026, 12, 24), datetime(2026, 12, 27), journee=True)
    ag.ajouter("Principal", "Réveillon", datetime(2026, 12, 31, 22, 0), datetime(2027, 1, 1, 2, 0))
    texte = (ag.racine / "Principal.md").read_text(encoding="utf-8")
    assert texte == ("# Principal\n\n"
                     "- 2026-12-08 10:00-11:00 Dentiste\n  Lieu : 12 rue des Lilas\n"
                     "- 2026-12-24..2026-12-26 Vacances\n"
                     "- 2026-12-25 Noël\n"
                     "- 2026-12-31 22:00..2027-01-01 02:00 Réveillon\n")
    evs = ag.elements("Principal")
    assert [(e.titre, e.journee) for e in evs] == [("Dentiste", False), ("Vacances", True),
                                                   ("Noël", True), ("Réveillon", False)]
    assert evs[0].lieu == "12 rue des Lilas" and evs[1].fin == datetime(2026, 12, 27)
    # du 25 au 26 : Vacances (en cours) et Noël
    assert [e.titre for e in ag.evenements(date(2026, 12, 25), date(2026, 12, 26))] == \
        ["Vacances", "Noël"]


def test_supprimer_et_lecture_seule(ag):
    ag.ajouter("Principal", "A", datetime(2026, 12, 8, 10, 0))
    e = ag.elements("Principal")[0]
    ag.supprimer("Principal", e.ligne, e.titre)
    assert ag.elements("Principal") == []
    ag.creer("Jours fériés")
    ag.lecture_seule = {"Jours fériés"}
    with pytest.raises(Exception):
        ag.ajouter("Jours fériés", "X", datetime(2026, 12, 8, 10, 0))


# ---------------------------------------------------------------- voix
@pytest.fixture
def a(tmp_path, ag):
    ouverts = []
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    assistant = Assistant(m, None, ouvrir=ouverts.append, agenda=ag)
    assistant.ouverts = ouverts
    return assistant


def test_rendez_vous_en_une_phrase(a):
    r = a.phrase("Nestor, ajoute un rendez-vous chez le dentiste demain à 10 h")
    assert r.ok and r.reponse.startswith("Rendez-vous « Chez le dentiste » ajouté demain (")
    assert r.reponse.endswith(" à 10 h.")
    e = a.agenda.elements("Principal")[0]
    assert e.debut == datetime.combine(DEMAIN, datetime.min.time()).replace(hour=10)
    assert e.fin - e.debut == timedelta(hours=1)


def test_rendez_vous_avec_questions(a):
    r = a.phrase("ajoute un rendez-vous")
    assert r.details["question"] == "Quel rendez-vous voulez-vous ajouter ?"
    r = a.repondre("kiné")
    assert r.details["question"] == "« kiné » : quel jour et à quelle heure ?"
    r = a.repondre("demain")
    assert r.details["question"].startswith("« kiné » demain (") and "à quelle heure" in r.details["question"]
    r = a.repondre("à 14 h 30")
    assert r.ok and a.agenda.elements("Principal")[0].debut.time().isoformat() == "14:30:00"
    # toute la journée
    a.phrase("ajoute un rendez-vous déménagement le 20 décembre")
    r = a.repondre("toute la journée")
    assert r.ok and any(e.journee and e.titre == "Déménagement" for e in a.agenda.elements("Principal"))


def test_programme_et_semaine(a):
    a.agenda.ajouter("Principal", "Dentiste", datetime.combine(DEMAIN, datetime.min.time()).replace(hour=10))
    a.agenda.ajouter("Principal", "Kiné", datetime.combine(DEMAIN, datetime.min.time()).replace(hour=14, minute=30))
    r = a.phrase("Nestor, qu'est-ce que j'ai demain ?")
    assert r.ok and r.reponse.startswith("Demain (") and r.reponse.endswith(": 10 h Dentiste ; 14 h 30 Kiné.")
    assert a.ouverts[-1] == f"http://127.0.0.1:8765/agenda#{DEMAIN:%Y-%m-%d}"
    r = a.phrase("quels sont les rendez-vous de la semaine")
    assert r.reponse.startswith("Les 7 prochains jours : ") and "10 h Dentiste, 14 h 30 Kiné" in r.reponse
    r = a.phrase("qu'est-ce que j'ai aujourd'hui")
    assert r.reponse == "Rien de prévu aujourd'hui."


def test_montrer_agenda(a):
    r = a.phrase("montre l'agenda")
    assert r.ok and a.ouverts[-1] == "http://127.0.0.1:8765/agenda"
    a.phrase("affiche l'agenda du mois prochain")
    assert a.ouverts[-1].startswith("http://127.0.0.1:8765/agenda#") and a.ouverts[-1].endswith("-01")


def test_domotique_toujours_comprise(a):
    assert a.phrase("allume la télé").reponse == "Télévision allumée."


# ---------------------------------------------------------------- Google Agenda
class FauxAgenda:
    def __init__(self):
        self.evs: dict[str, dict] = {}
        self._n = itertools.count(1)

    def evenements(self, agenda_id, debut, fin):
        return [dict(e) for e in self.evs.values()]

    def inserer(self, agenda_id, corps):
        e = {"id": f"e{next(self._n)}", **corps}
        self.evs[e["id"]] = e
        return e

    def modifier(self, agenda_id, ev_id, corps):
        e = self.evs[ev_id]
        for k, v in corps.items():              # comme Google : null efface le champ
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        return e

    def supprimer(self, agenda_id, ev_id):
        self.evs.pop(ev_id, None)


MAINTENANT = datetime(2026, 12, 6, 10, 0)


def synchro(ag, g, inst, lecture=False):
    return synchroniser_agenda(ag, "Principal", g, "primary", inst, lecture, MAINTENANT)


def test_google_aller_retour(ag):
    g = FauxAgenda()
    ag.ajouter("Principal", "Dentiste", datetime(2026, 12, 8, 10, 0))
    ag.ajouter("Principal", "Noël", datetime(2026, 12, 25), journee=True)
    inst, c = synchro(ag, g, {})
    assert c == {"vers_google": 2, "depuis_google": 0}
    assert g.evs["e2"]["start"] == {"date": "2026-12-25"} and g.evs["e2"]["end"] == {"date": "2026-12-26"}
    assert "<!--gc:e1-->" in (ag.racine / "Principal.md").read_text(encoding="utf-8")
    assert synchro(ag, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}

    # déplacé dans Google ; nouveau dans Google (avec description HTML) ; supprimé dans Google
    g.evs["e1"]["start"] = {"dateTime": "2026-12-09T15:00:00+01:00"}
    g.evs["e1"]["end"] = {"dateTime": "2026-12-09T16:00:00+01:00"}
    g.evs["x"] = {"id": "x", "summary": "Kiné", "location": "Cabinet",
                  "description": "<b>Apporter</b> l'ordonnance<br>et la carte",
                  "start": {"dateTime": "2026-12-10T09:00:00+01:00"},
                  "end": {"dateTime": "2026-12-10T09:30:00+01:00"}}
    del g.evs["e2"]
    inst, c = synchro(ag, g, inst)
    assert c["depuis_google"] == 3
    evs = ag.elements("Principal")
    assert [(e.titre, e.debut) for e in evs] == [("Dentiste", datetime(2026, 12, 9, 15, 0)),
                                                 ("Kiné", datetime(2026, 12, 10, 9, 0))]
    assert evs[1].lieu == "Cabinet" and evs[1].description == "Apporter l'ordonnance\net la carte"

    # supprimé ici -> supprimé dans Google
    ag.supprimer("Principal", evs[0].ligne, evs[0].titre)
    inst, c = synchro(ag, g, inst)
    assert "e1" not in g.evs and c["vers_google"] == 1


def test_google_lecture_seule(ag):
    g = FauxAgenda()
    g.evs["f"] = {"id": "f", "summary": "Noël", "start": {"date": "2026-12-25"},
                  "end": {"date": "2026-12-26"}}
    inst, _ = synchro(ag, g, {}, lecture=True)
    e = ag.elements("Principal")[0]
    ag.supprimer("Principal", e.ligne, e.titre)          # supprimé ici : Google le redonne
    inst, c = synchro(ag, g, inst, lecture=True)
    assert "f" in g.evs and [e.titre for e in ag.elements("Principal")] == ["Noël"]


def test_google_hors_fenetre_pas_de_doublon(ag):
    """Un rendez-vous de plusieurs jours commencé avant la fenêtre n'est pas recopié."""
    g = FauxAgenda()
    g.evs["long"] = {"id": "long", "summary": "Cure", "start": {"date": "2026-10-01"},
                     "end": {"date": "2026-12-20"}}
    inst, _ = synchro(ag, g, {})
    inst, _ = synchro(ag, g, inst)
    assert [e.titre for e in ag.elements("Principal")] == ["Cure"]


def test_depuis_google_fuseau():
    e = depuis_google({"summary": "X", "start": {"dateTime": "2026-12-08T09:00:00Z"},
                       "end": {"dateTime": "2026-12-08T10:00:00Z"}})
    assert e.debut == datetime(2026, 12, 8, 9, 0) + (datetime(2026, 12, 8, 9).astimezone().utcoffset())


# ---------------------------------------------------------------- rappels
def test_rappel_une_heure_avant(tmp_path, ag):
    from nestor.notes import Carnet
    ag.ajouter("Principal", "Dentiste", datetime(2026, 12, 8, 10, 0), lieu="Cabinet")
    ag.ajouter("Principal", "Noël", datetime(2026, 12, 8), journee=True)
    vus, heure = [], [datetime(2026, 12, 8, 8, 59)]
    r = Rappels(Carnet(tmp_path / "Notes"), agenda=ag, notifier=lambda *x: vus.append(x),
                maintenant=lambda: heure[0])
    r.verifier()
    assert vus == []
    heure[0] = datetime(2026, 12, 8, 9, 0)
    r.verifier()
    r.verifier()
    assert vus == [("📅 Dentiste — dans 1 heure", "10:00-11:00 · Cabinet",
                    "http://127.0.0.1:8765/agenda#2026-12-08")]
    heure[0] = datetime(2026, 12, 8, 10, 5)                 # passé : plus rien
    assert Rappels(Carnet(tmp_path / "Notes"), agenda=ag, notifier=lambda *x: vus.append(x),
                   fichier=tmp_path / "autre.json", maintenant=lambda: heure[0]).verifier() == []


def test_serveur_agenda(tmp_path, ag):
    import http.client, json, threading
    from nestor.serveur import creer_serveur
    s = creer_serveur(Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante), 0,
                      agenda=ag)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def appel(methode, chemin, corps=None):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request(methode, chemin, body=json.dumps(corps or {}) if methode == "POST" else None,
                  headers={"X-Nestor": "1", "Content-Type": "application/json"})
        r = c.getresponse()
        return r.read() if methode == "GET" and chemin == "/agenda" else json.loads(r.read())
    try:
        assert b"Nestor \xe2\x80\x94 Agenda" in appel("GET", "/agenda")
        r = appel("POST", "/agenda/ajouter", {"agenda": "Principal", "titre": "kiné",
                                              "date": "2026-12-10", "heure": "09:30", "duree": 30})
        assert r["ok"] and r["reponse"] == "« Kiné » ajouté le 10/12 à 09:30."
        r = appel("POST", "/agenda/ajouter", {"agenda": "Principal", "titre": "Noël",
                                              "date": "2026-12-25", "journee": True})
        assert r["ok"]
        r = appel("GET", "/agenda/evenements?debut=2026-11-30&fin=2027-01-11")
        assert [(e["titre"], e["debut"], e["fin"]) for e in r["evenements"]] == [
            ("Kiné", "2026-12-10T09:30", "2026-12-10T10:00"),
            ("Noël", "2026-12-25T00:00", "2026-12-26T00:00")]
        e = r["evenements"][0]
        assert appel("POST", "/agenda/supprimer", {"chemin": e["chemin"], "ligne": e["ligne"],
                                                   "titre": e["titre"]})["ok"]
        assert appel("GET", "/agenda/agendas")["agendas"][0]["chemin"] == "Principal"
        assert appel("GET", "/agenda/evenements?debut=x&fin=y")["ok"] is False
    finally:
        s.shutdown()
        s.server_close()


def test_taches_dans_l_agenda(tmp_path, ag):
    """Les tâches avec un rappel apparaissent dans l'agenda (page et « qu'est-ce que j'ai »)."""
    import http.client, json, threading
    from nestor.notes import Carnet
    from nestor.serveur import creer_serveur
    carnet = Carnet(tmp_path / "Notes")
    carnet.creer_liste("Tâches")
    rappel = datetime.combine(DEMAIN, datetime.min.time()).replace(hour=9)
    carnet.ajouter("Tâches", "placer les connecteurs", rappel=rappel)
    carnet.ajouter("Tâches", "sans rappel")
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    a = Assistant(m, carnet, ouvrir=lambda u: None, agenda=ag)
    ag.ajouter("Principal", "Dentiste", rappel.replace(hour=10))
    r = a.phrase("qu'est-ce que j'ai demain")
    assert r.reponse.endswith(": 9 h tâche « placer les connecteurs » ; 10 h Dentiste.")
    s = creer_serveur(m, 0, carnet=carnet, agenda=ag)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("GET", f"/agenda/evenements?debut={DEMAIN:%Y-%m-%d}&fin={DEMAIN + timedelta(days=1):%Y-%m-%d}")
        r = json.loads(c.getresponse().read())
        assert [(t["texte"], t["liste"], t["rappel"]) for t in r["taches"]] == [
            ("placer les connecteurs", "Tâches", f"{DEMAIN:%Y-%m-%d}T09:00")]
    finally:
        s.shutdown()
        s.server_close()


def test_modifier_un_rendez_vous(ag):
    ag.creer("Travail")
    ev = ag.ajouter("Principal", "dentiste", datetime(2026, 12, 8, 10, 0))
    ag.appliquer_synchro("Principal", {}, [], [(ev.ligne, "Dentiste", "G1")])
    ev = ag.elements("Principal")[0]
    m = ag.modifier("Principal", ev.ligne, "Dentiste", "Principal", "Dentiste Dr Martin",
                    datetime(2026, 12, 9, 14, 0), datetime(2026, 12, 9, 15, 30),
                    lieu="Paris", description="apporter la radio")
    e = ag.elements("Principal")[0]
    assert (e.titre, e.debut, e.fin, e.lieu, e.description, e.gid) == (
        "Dentiste Dr Martin", datetime(2026, 12, 9, 14, 0), datetime(2026, 12, 9, 15, 30),
        "Paris", "apporter la radio", "G1")              # même rendez-vous Google
    with pytest.raises(RefusNote):                         # ancien titre : a changé entre-temps
        ag.modifier("Principal", e.ligne, "Dentiste", "Principal", "x", datetime(2026, 12, 9, 9))
    # Vers un autre agenda : retiré d'ici, ajouté là-bas sans identifiant Google.
    ag.modifier("Principal", e.ligne, m.titre, "Travail", m.titre, datetime(2026, 12, 10),
                journee=True)
    assert ag.elements("Principal") == []
    t = ag.elements("Travail")[0]
    assert (t.titre, t.journee, t.gid, t.fin) == (m.titre, True, None, datetime(2026, 12, 11))


def test_page_ajouter_et_modifier(tmp_path, ag):
    import http.client, json, threading
    from nestor.serveur import creer_serveur
    m = Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante)
    s = creer_serveur(m, 0, agenda=ag)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def post(chemin, corps):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", chemin, json.dumps(corps), {"X-Nestor": "1", "Content-Type": "application/json"})
        return json.loads(c.getresponse().read())
    try:
        r = post("/agenda/ajouter", {"agenda": "Principal", "titre": "Soirée", "date": "2026-12-08",
                                     "heure": "23:00", "heure_fin": "01:00"})
        assert r["ok"], r
        e = ag.elements("Principal")[0]
        assert e.fin == datetime(2026, 12, 9, 1, 0)
        # Glissé 3 jours plus loin dans la page : mêmes heures, fin le lendemain ; la page
        # reprend la réponse (« modifié le » -> « déplacé au »).
        r = post("/agenda/modifier", {"chemin": "Principal", "ligne": e.ligne, "ancien_titre": "Soirée",
                                      "agenda": "Principal", "titre": "Soirée", "date": "2026-12-11",
                                      "heure": "23:00", "heure_fin": "01:00", "date_fin": "2026-12-12",
                                      "journee": False, "lieu": "", "description": "", "couleur": ""})
        assert r["reponse"] == "« Soirée » modifié le 11/12 à 23:00.", r
        e = ag.elements("Principal")[0]
        assert (e.debut, e.fin) == (datetime(2026, 12, 11, 23, 0), datetime(2026, 12, 12, 1, 0))
        r = post("/agenda/modifier", {"chemin": "Principal", "ligne": e.ligne, "ancien_titre": "Soirée",
                                      "agenda": "Principal", "titre": "Vacances", "date": "2026-12-20",
                                      "date_fin": "2026-12-27", "journee": True, "description": "mer"})
        assert r["ok"] and r["date"] == "2026-12-20", r
        e = ag.elements("Principal")[0]
        assert (e.titre, e.journee, e.fin, e.description) == ("Vacances", True, datetime(2026, 12, 28), "mer")
        r = post("/agenda/modifier", {"chemin": "Principal", "ligne": e.ligne, "ancien_titre": "Vacances",
                                      "agenda": "Principal", "titre": "x", "date": "2026-12-20",
                                      "date_fin": "2026-12-19", "journee": True})
        assert not r["ok"]
    finally:
        s.shutdown()
        s.server_close()


def test_couleurs_et_agendas_masques(ag):
    from nestor.google_agenda import suivre_agendas
    g = FauxAgenda()
    ag.ajouter("Principal", "Dentiste", datetime(2026, 12, 8, 10, 0))
    inst, _ = synchro(ag, g, {})
    # Un instantané d'avant les couleurs reste égal : rien n'est renvoyé.
    assert synchro(ag, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}
    g.evs["e1"]["colorId"] = "11"                               # Tomate choisie dans Google
    inst, c = synchro(ag, g, inst)
    e = ag.elements("Principal")[0]
    assert c["depuis_google"] == 1 and e.couleur == "11"
    assert "  Couleur : Tomate" in (ag.racine / "Principal.md").read_text(encoding="utf-8")
    ag.modifier("Principal", e.ligne, e.titre, "Principal", e.titre, e.debut, e.fin, couleur="2")
    inst, c = synchro(ag, g, inst)
    assert g.evs["e1"]["colorId"] == "2"
    e = ag.elements("Principal")[0]
    ag.modifier("Principal", e.ligne, e.titre, "Principal", e.titre, e.debut, e.fin)
    synchro(ag, g, inst)
    assert "colorId" not in g.evs["e1"]                          # revenu à celle de l'agenda
    with pytest.raises(RefusNote):
        ag.ajouter("Principal", "x", datetime(2026, 12, 8, 10, 0), couleur="99")

    # Agenda masqué : absent de evenements() (page, voix, rappels), gardé dans le fichier.
    ag.regler("Principal", masque=True)
    assert ag.evenements(date(2026, 12, 1), date(2026, 12, 31)) == []
    assert len(ag.evenements(date(2026, 12, 1), date(2026, 12, 31), masques=True)) == 1
    assert Agenda(ag.racine).masques == {"Principal"}            # gardé au redémarrage
    ag.regler("Principal", masque=False)

    # Couleur d'un agenda choisie ici : envoyée à Google, puis c'est celle de Google.
    envoyees = []
    g.agendas = lambda: [{"id": "primary", "primary": True, "accessRole": "owner",
                          "backgroundColor": "#9fc6e7"}]
    g.regler_couleur = lambda gid, c: envoyees.append((gid, c))
    etat_agendas = {"Principal": {"google": "primary", "instantane": {}}}
    suivre_agendas(ag, g, etat_agendas)
    assert ag.agendas()[0]["couleur"] == "#9fc6e7" and envoyees == []
    ag.regler("Principal", couleur="#33B679")
    assert ag.agendas()[0]["couleur"] == "#33b679"
    suivre_agendas(ag, g, etat_agendas)
    assert envoyees == [("primary", "#33b679")] and ag.couleurs_choisies == {}
    assert ag.agendas()[0]["couleur"] == "#33b679"
    with pytest.raises(RefusNote):
        ag.regler("Principal", couleur="rouge")


def test_couleur_des_taches(ag):
    from nestor.agenda import Agenda, COULEUR_TACHES, TACHES
    from nestor.google_agenda import suivre_agendas
    assert ag.couleur(TACHES) == COULEUR_TACHES                    # rouge vif par défaut
    ag.regler(TACHES, couleur="#039BE5")
    assert ag.couleur(TACHES) == "#039be5"
    assert Agenda(ag.racine).couleur(TACHES) == "#039be5"          # gardée dans les réglages
    envoyees = []
    g = FauxAgenda()
    g.agendas = lambda: [{"id": "primary", "primary": True, "accessRole": "owner",
                          "backgroundColor": "#9fc6e7"}]
    g.regler_couleur = lambda gid, c: envoyees.append((gid, c))
    suivre_agendas(ag, g, {"Principal": {"google": "primary", "instantane": {}}})
    assert envoyees == [] and ag.couleur(TACHES) == "#039be5"      # jamais envoyée à Google
    ag.regler(TACHES, couleur="")
    assert ag.couleur(TACHES) == COULEUR_TACHES
    with pytest.raises(RefusNote):
        ag.regler(TACHES, couleur="rouge")
