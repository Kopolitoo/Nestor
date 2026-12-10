"""Synchronisation facultative de l'agenda avec Google Agenda (dans les deux sens).

Même principe que pour les tâches (voir google_taches.py) : chaque rendez-vous garde son
identifiant Google (`<!--gc:…-->`), et un instantané de la dernière synchro dit qui a changé.
- Chaque agenda Google a son fichier dans Documents\\Nestor\\Agenda ; l'agenda principal de
  Google va avec « Principal ».
- Les agendas que Google interdit de modifier (jours fériés, agendas partagés en lecture) sont
  recopiés tels quels : ce qui change ici y est remplacé par la version de Google.
- Seuls les rendez-vous d'une fenêtre (30 jours passés, ~13 mois à venir) sont comparés ; les
  plus anciens restent dans les fichiers sans être touchés.
- Rendez-vous répétés : chaque occurrence est une ligne (modifier ou supprimer une ligne ne
  touche que cette occurrence dans Google).
"""

from __future__ import annotations

import html
import logging
import re
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

from .agenda import COULEURS, Agenda, Evenement

log = logging.getLogger("nestor.google")

API = "https://www.googleapis.com/calendar/v3"
PORTEE = "https://www.googleapis.com/auth/calendar"
PASSE = timedelta(days=30)
AVENIR = timedelta(days=400)
_LECTURE = {"reader", "freeBusyReader"}


class ApiAgenda:
    def __init__(self, session, erreur) -> None:
        self.session = session
        self._erreur = erreur                       # classe d'exception (ErreurGoogle)

    def _appel(self, methode: str, chemin: str, **kw):
        r = self.session.request(methode, API + chemin, timeout=30, **kw)
        if r.status_code in (404, 410) and methode == "DELETE":
            return None
        if r.status_code >= 400:
            raise self._erreur(f"Google Agenda {methode} {chemin} : {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None

    def agendas(self) -> list[dict]:
        out, jeton = [], None
        while True:
            params = {"maxResults": 250}
            if jeton:
                params["pageToken"] = jeton
            r = self._appel("GET", "/users/me/calendarList", params=params)
            out += r.get("items", [])
            jeton = r.get("nextPageToken")
            if not jeton:
                return out

    def evenements(self, agenda_id: str, debut: datetime, fin: datetime) -> list[dict]:
        out, jeton = [], None
        while True:
            params = {"singleEvents": "true", "maxResults": 2500, "showDeleted": "false",
                      "timeMin": _rfc(debut), "timeMax": _rfc(fin)}
            if jeton:
                params["pageToken"] = jeton
            r = self._appel("GET", f"/calendars/{quote(agenda_id, safe='')}/events", params=params)
            out += r.get("items", [])
            jeton = r.get("nextPageToken")
            if not jeton:
                return out

    def inserer(self, agenda_id: str, corps: dict) -> dict:
        return self._appel("POST", f"/calendars/{quote(agenda_id, safe='')}/events", json=corps)

    def modifier(self, agenda_id: str, ev_id: str, corps: dict) -> dict:
        return self._appel("PATCH", f"/calendars/{quote(agenda_id, safe='')}/events/{ev_id}",
                           json=corps)

    def supprimer(self, agenda_id: str, ev_id: str) -> None:
        self._appel("DELETE", f"/calendars/{quote(agenda_id, safe='')}/events/{ev_id}")

    def regler_couleur(self, agenda_id: str, couleur: str) -> None:
        """La couleur de l'agenda dans la liste des agendas de l'utilisateur."""
        self._appel("PATCH", f"/users/me/calendarList/{quote(agenda_id, safe='')}",
                    params={"colorRgbFormat": "true"},
                    json={"backgroundColor": couleur, "foregroundColor": "#ffffff"})


def _rfc(d: datetime) -> str:
    return d.astimezone().isoformat(timespec="seconds")


def _texte(description: str) -> str:
    """Description Google (parfois en HTML) -> lignes de texte non vides."""
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", description or "")
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return "\n".join(l.strip() for l in t.replace("\r", "").split("\n") if l.strip())


def _local(valeur: dict) -> tuple[datetime, bool]:
    """start/end Google -> (heure locale sans fuseau, journée entière ?)."""
    if valeur.get("date"):
        return datetime.strptime(valeur["date"], "%Y-%m-%d"), True
    d = datetime.fromisoformat(valeur["dateTime"].replace("Z", "+00:00"))
    return d.astimezone().replace(tzinfo=None, second=0, microsecond=0), False


def depuis_google(g: dict) -> Evenement:
    debut, journee = _local(g.get("start") or {})
    fin, _ = _local(g.get("end") or g.get("start") or {})
    if fin <= debut:
        fin = debut + (timedelta(days=1) if journee else timedelta(0))
    titre = re.sub(r"\s+", " ", g.get("summary") or "").strip() or "(sans titre)"
    couleur = str(g.get("colorId") or "")
    return Evenement(titre, debut, fin, journee, re.sub(r"\s+", " ", g.get("location") or "").strip(),
                     _texte(g.get("description") or ""), couleur=couleur if couleur in COULEURS else "")


def etat(e: Evenement) -> dict:
    d = {"titre": e.titre, "lieu": e.lieu, "description": _texte(e.description),
         "journee": e.journee, "debut": e.debut.strftime("%Y-%m-%dT%H:%M"),
         "fin": e.fin.strftime("%Y-%m-%dT%H:%M")}
    if e.couleur:                   # absente si vide : les instantanés d'avant restent égaux
        d["couleur"] = e.couleur
    return d


def corps_google(e: Evenement) -> dict:
    if e.journee:
        debut = {"date": e.debut.strftime("%Y-%m-%d"), "dateTime": None}
        fin = {"date": e.fin.strftime("%Y-%m-%d"), "dateTime": None}
    else:
        debut = {"dateTime": _rfc(e.debut), "date": None}
        fin = {"dateTime": _rfc(e.fin), "date": None}
    return {"summary": e.titre, "location": e.lieu or None,
            "description": e.description or None, "start": debut, "end": fin,
            "colorId": e.couleur or None}


def _sans_vides(corps: dict) -> dict:
    """Pour une création : sans les champs vides."""
    out = {}
    for k, v in corps.items():
        if isinstance(v, dict):
            v = {a: b for a, b in v.items() if b is not None}
        if v is not None:
            out[k] = v
    return out


def synchroniser_agenda(agenda: Agenda, chemin: str, api: ApiAgenda, agenda_id: str,
                        instantane: dict, lecture_seule: bool,
                        maintenant: datetime | None = None) -> tuple[dict, dict]:
    """Synchronise un agenda ; renvoie (nouvel instantané, compte des changements)."""
    maintenant = maintenant or datetime.now()
    debut_f = datetime.combine((maintenant - PASSE).date(), time(0))
    fin_f = datetime.combine((maintenant + AVENIR).date(), time(0))
    compte = {"vers_google": 0, "depuis_google": 0}
    tous = agenda.elements(chemin)
    locaux = [e for e in tous if debut_f <= e.debut < fin_f]
    distants = {g["id"]: g for g in api.evenements(agenda_id, debut_f, fin_f)
                if g.get("status") != "cancelled" and (g.get("start") or {})}
    nouvel: dict[str, dict] = {}
    modifs: dict[str, Evenement | None] = {}
    identifiants: list[tuple[int, str, str]] = []
    # Un rendez-vous commencé avant la fenêtre peut encore y être renvoyé par Google : déjà ici.
    vus: set[str] = {e.gid for e in tous if e.gid and not debut_f <= e.debut < fin_f}

    def prendre_google(gid: str, G_ev: Evenement):
        modifs[gid] = G_ev
        nouvel[gid] = etat(G_ev)
        compte["depuis_google"] += 1

    for e in locaux:
        L = etat(e)
        if not e.gid or e.gid in vus:
            if lecture_seule:
                continue                            # ajouté à la main : reste ici seulement
            try:
                g = api.inserer(agenda_id, _sans_vides(corps_google(e)))
            except Exception as ex:
                log.warning("Rendez-vous non envoyé à Google (%s) : %s", e.titre, ex)
                continue
            identifiants.append((e.ligne, e.titre, g["id"]))
            nouvel[g["id"]] = L
            vus.add(g["id"])
            compte["vers_google"] += 1
            continue
        vus.add(e.gid)
        S, g = instantane.get(e.gid), distants.get(e.gid)
        if g is None:
            if S is not None:                       # supprimé dans Google
                modifs[e.gid] = None
                compte["depuis_google"] += 1
            continue                                # inconnu : on n'y touche pas
        G_ev = depuis_google(g)
        G = etat(G_ev)
        if L == G:
            nouvel[e.gid] = L
        elif lecture_seule or (S is not None and L == S):
            prendre_google(e.gid, G_ev)             # changé dans Google (ou agenda en lecture)
        else:                                       # changé ici (ou des deux côtés) : ici gagne
            try:
                api.modifier(agenda_id, e.gid, corps_google(e))
                nouvel[e.gid] = L
                compte["vers_google"] += 1
            except Exception as ex:                 # Google refuse (anniversaire…) : sa version
                log.warning("Modification refusée par Google (%s) : %s", e.titre, ex)
                prendre_google(e.gid, G_ev)

    nouveaux = []
    for gid, g in distants.items():
        if gid in vus:
            continue
        if gid in instantane and not lecture_seule:     # supprimé ici
            try:
                api.supprimer(agenda_id, gid)
                compte["vers_google"] += 1
                continue
            except Exception as ex:
                log.warning("Suppression refusée par Google : %s", ex)
        G_ev = depuis_google(g)
        G_ev.gid = gid
        nouveaux.append(G_ev)
        nouvel[gid] = etat(G_ev)
        compte["depuis_google"] += 1

    agenda.appliquer_synchro(chemin, modifs, nouveaux, identifiants)
    return nouvel, compte


def suivre_agendas(agenda: Agenda, api: ApiAgenda, etat_agendas: dict) -> None:
    """Relie chaque agenda Google à un fichier (l'agenda principal à « Principal ») ; oublie
    ceux qui ont disparu de Google ; note ceux en lecture seule et leurs couleurs."""
    distants = api.agendas()
    ids = {a["id"] for a in distants}
    for chemin in [c for c, x in etat_agendas.items() if x["google"] not in ids]:
        log.info("Agenda disparu de Google, plus synchronisé : %s", chemin)
        del etat_agendas[chemin]
    par_id = {x["google"]: c for c, x in etat_agendas.items()}
    for a in distants:
        chemin = par_id.get(a["id"])
        if chemin is None:
            nom = "Principal" if a.get("primary") else (a.get("summaryOverride")
                                                         or a.get("summary") or "Agenda")
            chemin = _nom_libre(agenda, nom, set(etat_agendas))
            etat_agendas[chemin] = {"google": a["id"], "instantane": {}}
            log.info("Nouvel agenda Google suivi : %s", chemin)
        etat_agendas[chemin]["lecture_seule"] = a.get("accessRole") in _LECTURE
        etat_agendas[chemin]["couleur"] = a.get("backgroundColor") or ""
        # Couleur choisie dans Nestor : envoyée à Google (elle ne reste ici qu'en cas d'échec).
        choisie = agenda.couleurs_choisies.get(chemin)
        if choisie and choisie != etat_agendas[chemin]["couleur"]:
            try:
                api.regler_couleur(a["id"], choisie)
                etat_agendas[chemin]["couleur"] = choisie
            except Exception as ex:
                log.warning("Couleur de l'agenda non envoyée à Google (%s) : %s", chemin, ex)
                continue
        if choisie and choisie == etat_agendas[chemin]["couleur"]:
            agenda.couleur_envoyee(chemin, choisie)
    appliquer_reglages(agenda, etat_agendas)


def _nom_libre(agenda: Agenda, nom: str, lies: set[str]) -> str:
    for n in range(1, 100):
        essai = nom if n == 1 else f"{nom} ({n})"
        try:
            chemin = agenda.creer(essai)
        except Exception:
            continue
        if chemin not in lies:
            return chemin
    raise ValueError(f"Impossible de créer l'agenda « {nom} ».")


def appliquer_reglages(agenda: Agenda, etat_agendas: dict) -> None:
    agenda.lecture_seule = {c for c, x in etat_agendas.items() if x.get("lecture_seule")}
    agenda.couleurs = {c: x.get("couleur", "") for c, x in etat_agendas.items()}
