"""Rendez-vous répétés : règle, déroulement, modification d'une série, synchro Google."""

from datetime import date, datetime
from itertools import islice

import pytest

from nestor.agenda import Agenda
from nestor.google_agenda import synchroniser_agenda
from nestor.notes import RefusNote
from nestor.repetition import Regle, RegleInconnue, decrire, normaliser
from test_agenda import FauxAgenda

MAINTENANT = datetime(2026, 12, 6, 10, 0)


@pytest.fixture
def ag(tmp_path):
    return Agenda(tmp_path / "Agenda")


def debuts(r, d, n=5):
    return list(islice(Regle.lire(r).occurrences(d), n))


# ---------------------------------------------------------------- la règle
def test_regles_comme_google():
    mardi = datetime(2026, 12, 8, 8, 0)
    assert debuts("FREQ=WEEKLY;BYDAY=TU", mardi, 3) == [
        datetime(2026, 12, 8, 8), datetime(2026, 12, 15, 8), datetime(2026, 12, 22, 8)]
    assert debuts("FREQ=WEEKLY;WKST=MO;INTERVAL=2;BYDAY=SU", datetime(2026, 1, 11, 8), 2) == [
        datetime(2026, 1, 11, 8), datetime(2026, 1, 25, 8)]
    assert debuts("FREQ=WEEKLY;BYDAY=MO,TH;COUNT=3", datetime(2026, 12, 7, 9), 9) == [
        datetime(2026, 12, 7, 9), datetime(2026, 12, 10, 9), datetime(2026, 12, 14, 9)]
    assert debuts("FREQ=MONTHLY;BYDAY=-1FR", datetime(2026, 12, 25, 9), 2) == [
        datetime(2026, 12, 25, 9), datetime(2027, 1, 29, 9)]
    assert debuts("FREQ=MONTHLY;BYDAY=2TU", datetime(2026, 12, 8, 9), 2)[1] == datetime(2027, 1, 12, 9)
    # Le 31 : seulement les mois qui en ont un ; le 29 février : les années bissextiles.
    assert [d.month for d in debuts("FREQ=MONTHLY", datetime(2026, 1, 31, 9), 3)] == [1, 3, 5]
    assert [d.year for d in debuts("FREQ=YEARLY", datetime(2024, 2, 29), 2)] == [2024, 2028]
    # UNTIL en UTC (comme Google) : le 10 à 9 h (heure de Paris) est après 8 h 59 59.
    assert debuts("FREQ=DAILY;INTERVAL=2;UNTIL=20261210T075959Z", datetime(2026, 12, 4, 9), 9)[-1] == \
        datetime(2026, 12, 8, 9)


def test_regle_ecrite_toujours_pareil():
    assert normaliser("RRULE:FREQ=WEEKLY;WKST=MO;INTERVAL=2;BYDAY=SU") == "FREQ=WEEKLY;INTERVAL=2;BYDAY=SU"
    assert normaliser("FREQ=DAILY;UNTIL=20270301T225959Z") == "FREQ=DAILY;UNTIL=20270301"
    assert normaliser("FREQ=WEEKLY;BYSETPOS=1") == "FREQ=WEEKLY;BYSETPOS=1"     # gardée telle quelle
    with pytest.raises(RegleInconnue):
        Regle.lire("FREQ=HOURLY")
    r = Regle.lire("FREQ=DAILY;UNTIL=20270301")
    assert r.pour_google(True) == "RRULE:FREQ=DAILY;UNTIL=20270301"
    assert r.pour_google(False) == "RRULE:FREQ=DAILY;UNTIL=20270301T225959Z"
    assert normaliser(r.pour_google(False)) == str(r)


def test_en_francais():
    assert decrire("FREQ=WEEKLY;INTERVAL=2;BYDAY=SU", datetime(2026, 1, 11)) == "Toutes les 2 semaines le dimanche"
    assert decrire("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", datetime(2026, 1, 12)) == "Chaque semaine du lundi au vendredi"
    assert decrire("FREQ=MONTHLY;BYDAY=2TU;COUNT=5", datetime(2026, 1, 13)) == "Chaque mois le 2e mardi, 5 fois"
    assert decrire("FREQ=YEARLY", datetime(1940, 11, 2)) == "Chaque année le 2 novembre"
    assert decrire("FREQ=MONTHLY;UNTIL=20270301", datetime(2026, 1, 1)) == \
        "Chaque mois le 1er, jusqu'au 1er mars 2027"


# ---------------------------------------------------------------- l'agenda
def test_serie_dans_le_fichier_et_deroulee(ag):
    ag.ajouter("Principal", "Kiné", datetime(2026, 12, 8, 8, 0), repetition="RRULE:FREQ=WEEKLY;BYDAY=TU")
    texte = (ag.racine / "Principal.md").read_text(encoding="utf-8")
    assert "- 2026-12-08 08:00-09:00 Kiné\n  Répétition : FREQ=WEEKLY;BYDAY=TU\n" in texte
    evs = ag.evenements(date(2026, 12, 1), date(2027, 1, 1))
    assert [e.debut.day for e in evs] == [8, 15, 22, 29]
    assert evs[1].occurrence == datetime(2026, 12, 15, 8) and evs[1].fin == datetime(2026, 12, 15, 9)
    d = evs[1].en_dict()
    assert d["repetition_texte"] == "Chaque semaine le mardi" and d["occurrence"] == "2026-12-15T08:00"
    assert Agenda(ag.racine).elements("Principal")[0].repetition == "FREQ=WEEKLY;BYDAY=TU"
    with pytest.raises(RefusNote):
        ag.ajouter("Principal", "x", datetime(2026, 12, 8, 8, 0), repetition="FREQ=HOURLY")


def kine(ag):
    ag.ajouter("Principal", "Kiné", datetime(2026, 12, 8, 8, 0), repetition="FREQ=WEEKLY;BYDAY=TU")
    return ag.elements("Principal")[0]


def jours(ag):
    return [(e.titre, e.debut.strftime("%d %H:%M")) for e in ag.evenements(date(2026, 12, 1), date(2027, 1, 1))]


def test_modifier_seulement_celui_ci(ag):
    e = kine(ag)
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné (décalé)", datetime(2026, 12, 16, 10, 0),
                datetime(2026, 12, 16, 11, 0), occurrence=datetime(2026, 12, 15, 8, 0), portee="une")
    assert jours(ag) == [("Kiné", "08 08:00"), ("Kiné (décalé)", "16 10:00"), ("Kiné", "22 08:00"),
                         ("Kiné", "29 08:00")]
    assert "  Sauf : 2026-12-15 08:00" in (ag.racine / "Principal.md").read_text(encoding="utf-8")


def test_modifier_celui_ci_et_les_suivants(ag):
    e = kine(ag)
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 22, 9, 0),
                datetime(2026, 12, 22, 10, 0), occurrence=datetime(2026, 12, 22, 8, 0), portee="suivantes")
    assert jours(ag) == [("Kiné", "08 08:00"), ("Kiné", "15 08:00"), ("Kiné", "22 09:00"), ("Kiné", "29 09:00")]
    series = ag.elements("Principal")
    assert series[0].repetition == "FREQ=WEEKLY;BYDAY=TU;UNTIL=20261222T075959"
    assert series[1].repetition == "FREQ=WEEKLY;BYDAY=TU" and series[1].debut == datetime(2026, 12, 22, 9)


def test_modifier_toute_la_serie(ag):
    e = kine(ag)
    ag.supprimer("Principal", e.ligne, "Kiné", datetime(2026, 12, 22, 8, 0), "une")
    # Ouverte au 15 et passée à 9 h : toute la série passe à 9 h (le 22 reste retiré).
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 15, 9, 0),
                datetime(2026, 12, 15, 10, 0), occurrence=datetime(2026, 12, 15, 8, 0), portee="toutes")
    assert jours(ag) == [("Kiné", "08 09:00"), ("Kiné", "15 09:00"), ("Kiné", "29 09:00")]
    # Plus répété : il ne reste que le rendez-vous du jour ouvert.
    e = ag.elements("Principal")[0]
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 15, 9, 0),
                datetime(2026, 12, 15, 10, 0), repetition="", occurrence=datetime(2026, 12, 15, 9, 0))
    assert jours(ag) == [("Kiné", "15 09:00")]


def test_supprimer_dans_une_serie(ag):
    e = kine(ag)
    ag.supprimer("Principal", e.ligne, "Kiné", datetime(2026, 12, 15, 8, 0), "une")
    assert [j for _, j in jours(ag)] == ["08 08:00", "22 08:00", "29 08:00"]
    ag.supprimer("Principal", e.ligne, "Kiné", datetime(2026, 12, 22, 8, 0), "suivantes")
    assert [j for _, j in jours(ag)] == ["08 08:00"]
    ag.supprimer("Principal", e.ligne, "Kiné", datetime(2026, 12, 8, 8, 0), "toutes")
    assert jours(ag) == []


# ---------------------------------------------------------------- Google
def serie_google(g, gid="s1", **kw):
    g.evs[gid] = {"id": gid, "summary": "Kiné", "recurrence": ["RRULE:FREQ=WEEKLY;WKST=MO;BYDAY=TU"],
                  "start": {"dateTime": "2026-12-08T08:00:00+01:00", "timeZone": "Europe/Paris"},
                  "end": {"dateTime": "2026-12-08T09:00:00+01:00", "timeZone": "Europe/Paris"}, **kw}


def synchro(ag, g, inst):
    return synchroniser_agenda(ag, "Principal", g, "primary", inst, False, MAINTENANT)


def test_serie_venue_de_google_remplace_les_anciennes_copies(ag):
    g = FauxAgenda()
    # Avant : chaque occurrence était recopiée à part (identifiant « série_date »).
    ag.ajouter("Principal", "Kiné", datetime(2026, 12, 8, 8, 0))
    ag.ajouter("Principal", "Kiné", datetime(2025, 12, 9, 8, 0))       # hors de la fenêtre
    texte = (ag.racine / "Principal.md").read_text(encoding="utf-8")
    texte = texte.replace("Kiné\n", "Kiné <!--gc:s1_20251209T070000Z-->\n", 1)
    texte = texte.replace("08:00-09:00 Kiné\n", "08:00-09:00 Kiné <!--gc:s1_20261208T070000Z-->\n", 1)
    (ag.racine / "Principal.md").write_text(texte, encoding="utf-8")
    serie_google(g)
    # Une occurrence modifiée dans Google, une autre supprimée.
    g.evs["s1_20261215T070000Z"] = {
        "id": "s1_20261215T070000Z", "summary": "Kiné (à 10 h)", "recurringEventId": "s1",
        "originalStartTime": {"dateTime": "2026-12-15T08:00:00+01:00"},
        "start": {"dateTime": "2026-12-15T10:00:00+01:00"}, "end": {"dateTime": "2026-12-15T11:00:00+01:00"}}
    g.evs["s1_20261222T070000Z"] = {"id": "s1_20261222T070000Z", "status": "cancelled", "recurringEventId": "s1",
                                    "originalStartTime": {"dateTime": "2026-12-22T08:00:00+01:00"}}
    inst, c = synchro(ag, g, {"s1_20261208T070000Z": {}})
    assert c["vers_google"] == 0
    evs = ag.elements("Principal")
    assert [(e.gid, e.repetition) for e in evs] == [("s1", "FREQ=WEEKLY;BYDAY=TU"), ("s1_20261215T070000Z", "")]
    assert evs[0].sauf == (datetime(2026, 12, 22, 8, 0),) and evs[1].remplace == datetime(2026, 12, 15, 8, 0)
    assert jours(ag) == [("Kiné", "08 08:00"), ("Kiné (à 10 h)", "15 10:00"), ("Kiné", "29 08:00")]
    assert synchro(ag, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}

    # Supprimer ici l'occurrence modifiée : supprimée dans Google, retirée de la série.
    e = ag.elements("Principal")[1]
    ag.supprimer("Principal", e.ligne, e.titre)
    inst, c = synchro(ag, g, inst)
    assert "s1_20261215T070000Z" not in g.evs
    assert g.evs["s1"]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=TU",
                                         "EXDATE;TZID=Europe/Paris:20261215T080000,20261222T080000"]
    assert jours(ag) == [("Kiné", "08 08:00"), ("Kiné", "29 08:00")]


def test_serie_creee_ici_envoyee_a_google(ag):
    g = FauxAgenda()
    ag.ajouter("Principal", "Piscine", datetime(2026, 12, 9, 18, 0), repetition="FREQ=WEEKLY;COUNT=10")
    ag.ajouter("Principal", "Anniversaire", datetime(2026, 12, 20), journee=True, repetition="FREQ=YEARLY")
    inst, c = synchro(ag, g, {})
    assert c["vers_google"] == 2
    piscine = g.evs["e1"]
    assert piscine["recurrence"] == ["RRULE:FREQ=WEEKLY;COUNT=10"]
    assert piscine["start"]["timeZone"] == "Europe/Paris"
    assert g.evs["e2"]["recurrence"] == ["RRULE:FREQ=YEARLY"] and g.evs["e2"]["start"] == {"date": "2026-12-20"}
    assert synchro(ag, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}
    # « Celui-ci et les suivants » ici : la série est coupée dans Google, une nouvelle créée.
    e = ag.elements("Principal")[0]
    assert e.titre == "Piscine"
    ag.modifier("Principal", e.ligne, "Piscine", "Principal", "Piscine", datetime(2026, 12, 23, 19, 0),
                datetime(2026, 12, 23, 20, 0), occurrence=datetime(2026, 12, 23, 18, 0), portee="suivantes")
    inst, c = synchro(ag, g, inst)
    assert g.evs["e1"]["recurrence"] == ["RRULE:FREQ=WEEKLY;UNTIL=20261223T165959Z"]
    assert g.evs["e3"]["recurrence"] == ["RRULE:FREQ=WEEKLY;COUNT=8"]
    assert synchro(ag, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}


def test_par_la_page(ag):
    import http.client, json, threading
    import faux
    from nestor.maison import Maison
    from nestor.serveur import creer_serveur
    s = creer_serveur(Maison(faux.CONFIG, faux.fabrique_appareil, faux.fabrique_imprimante), 0, agenda=ag)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def post(chemin, corps):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", chemin, json.dumps(corps), {"X-Nestor": "1", "Content-Type": "application/json"})
        return json.loads(c.getresponse().read())
    try:
        r = post("/agenda/ajouter", {"agenda": "Principal", "titre": "Kiné", "date": "2026-12-08",
                                     "heure": "08:00", "heure_fin": "09:00", "repetition": "FREQ=WEEKLY;BYDAY=TU"})
        assert r["ok"], r
        e = ag.elements("Principal")[0]
        r = post("/agenda/modifier", {"chemin": "Principal", "ligne": e.ligne, "ancien_titre": "Kiné",
                                      "agenda": "Principal", "titre": "Kiné", "date": "2026-12-16", "heure": "10:00",
                                      "heure_fin": "11:00", "repetition": "FREQ=WEEKLY;BYDAY=TU",
                                      "occurrence": "2026-12-15T08:00", "portee": "une"})
        assert r["ok"], r
        r = post("/agenda/supprimer", {"chemin": "Principal", "ligne": e.ligne, "titre": "Kiné",
                                       "occurrence": "2026-12-29T08:00", "portee": "suivantes"})
        assert r["ok"] and r["reponse"] == "« Kiné » supprimé (ce jour-là et les suivants).", r
        assert jours(ag) == [("Kiné", "08 08:00"), ("Kiné", "16 10:00"), ("Kiné", "22 08:00")]
        r = post("/agenda/ajouter", {"agenda": "Principal", "titre": "x", "date": "2026-12-08",
                                     "heure": "08:00", "repetition": "FREQ=SECONDLY"})
        assert not r["ok"] and r["reponse"] == "Répétition non comprise."
    finally:
        s.shutdown()
        s.server_close()


def test_glisser_un_jour_de_serie(ag):
    # Comme la page : la série du mardi glissée d'un jour devient celle du mercredi.
    ag.ajouter("Principal", "Kiné", datetime(2026, 12, 1, 8, 0), repetition="FREQ=WEEKLY;BYDAY=TU;COUNT=4")
    e = ag.elements("Principal")[0]
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 9, 8, 0),
                datetime(2026, 12, 9, 9, 0), repetition="FREQ=WEEKLY;BYDAY=WE;COUNT=4",
                occurrence=datetime(2026, 12, 8, 8, 0), portee="suivantes")
    assert [j for _, j in jours(ag)] == ["01 08:00", "09 08:00", "16 08:00", "23 08:00"]
    assert ag.elements("Principal")[1].repetition == "FREQ=WEEKLY;BYDAY=WE;COUNT=3"
    # La première de la série, « tous » : toute la série glisse.
    e = ag.elements("Principal")[0]
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 2, 8, 0),
                datetime(2026, 12, 2, 9, 0), repetition="FREQ=WEEKLY;BYDAY=WE;UNTIL=20261208T075959",
                occurrence=datetime(2026, 12, 1, 8, 0), portee="toutes")
    assert [j for _, j in jours(ag)] == ["02 08:00", "09 08:00", "16 08:00", "23 08:00"]


def test_annuler_seulement_celui_ci_le_remet_dans_la_serie(ag):
    e = kine(ag)
    ag.modifier("Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 16, 8, 0),
                datetime(2026, 12, 16, 9, 0), occurrence=datetime(2026, 12, 15, 8, 0), portee="une")
    seul = next(x for x in ag.elements("Principal") if not x.repetition)
    ag.retablir("Principal", seul.ligne, "Kiné", "Kiné", datetime(2026, 12, 15, 8, 0))
    evs = ag.evenements(date(2026, 12, 1), date(2027, 1, 1))
    assert [x.debut.day for x in evs] == [8, 15, 22, 29] and all(x.occurrence for x in evs)
    assert len(ag.elements("Principal")) == 1 and ag.elements("Principal")[0].sauf == ()
    with pytest.raises(RefusNote):
        ag.retablir("Principal", 0, "Kiné", "Kiné", datetime(2026, 12, 15, 8, 0))


def test_annuler_celui_ci_et_les_suivants(ag):
    g = FauxAgenda()
    e = kine(ag)
    inst, _ = synchro(ag, g, {})
    avant = jours(ag)
    _, jeton = ag.avec_annulation(["Principal"], lambda: ag.modifier(
        "Principal", e.ligne, "Kiné", "Principal", "Kiné", datetime(2026, 12, 23, 9, 0),
        datetime(2026, 12, 23, 10, 0), repetition="FREQ=WEEKLY;BYDAY=WE",
        occurrence=datetime(2026, 12, 22, 8, 0), portee="suivantes"))
    inst, _ = synchro(ag, g, inst)                  # la synchro note l'identifiant de la nouvelle
    assert len(g.evs) == 2
    ag.annuler(jeton)
    assert jours(ag) == avant and [x.gid for x in ag.elements("Principal")] == ["e1"]
    inst, c = synchro(ag, g, inst)                  # Google suit : nouvelle supprimée, l'ancienne remise
    assert list(g.evs) == ["e1"] and g.evs["e1"]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=TU"]
    with pytest.raises(RefusNote):                  # déjà annulé
        ag.annuler(jeton)
    # Changé entre-temps : pas d'annulation.
    e = ag.elements("Principal")[0]
    _, jeton = ag.avec_annulation(["Principal"], lambda: ag.supprimer(
        "Principal", e.ligne, "Kiné", datetime(2026, 12, 15, 8, 0), "une"))
    ag.ajouter("Principal", "Autre", datetime(2026, 12, 9, 8, 0))
    with pytest.raises(RefusNote):
        ag.annuler(jeton)
