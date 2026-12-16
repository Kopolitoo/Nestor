"""Synchronisation facultative avec Google Tasks (dans les deux sens).

Les notes restent la référence et tout marche sans Internet : Google n'est qu'une copie, qu'on
peut couper. Fichiers, dans `Documents\\Nestor` (jamais dans le dépôt) :

    client_secret_….json     l'identifiant OAuth « application de bureau » (créé par
                             l'utilisateur dans Google Cloud)
    google_jeton.json        l'accès donné par l'utilisateur (secret : ne pas partager)
    google_synchro.json      les listes synchronisées et l'état de la dernière synchro

La liste « Tâches » de Nestor va avec la liste principale de Google (« Mes tâches »), visible
aussi dans Google Agenda (marquée « principale » dans l'état : on peut la renommer). Renommer
ici une liste reliée garde le lien, et le nouveau nom est envoyé à Google. Chaque autre liste de Google a sa liste dans Nestor, dans le groupe
« Google » (créée à la première synchro, et pour toute liste ajoutée ensuite dans Google). Une
liste supprimée dans Google n'est plus synchronisée, mais reste dans Nestor.

Synchronisation d'une liste : chaque tâche garde son identifiant Google dans la note
(`<!--gt:ID-->`). On compare la note, la tâche Google et leur état à la dernière synchro
(« instantané ») pour savoir qui a changé :
- changée d'un seul côté : recopiée de l'autre ;
- changée des deux côtés : la note de Nestor gagne (local d'abord) ;
- supprimée d'un côté : supprimée de l'autre ;
- nouvelle d'un côté : ajoutée de l'autre.
Google ne garde que le JOUR de l'échéance : l'heure du rappel reste dans Nestor.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path

from . import google_agenda
from .dates import HEURE_PAR_DEFAUT
from .notes import Carnet, RefusNote

log = logging.getLogger("nestor.google")

PORTEE_TACHES = "https://www.googleapis.com/auth/tasks"
PORTEES = [PORTEE_TACHES, google_agenda.PORTEE]
API = "https://tasks.googleapis.com/tasks/v1"
INTERVALLE_S = 300            # synchro complète toutes les 5 minutes
VERIFICATION_S = 30           # et dès qu'une liste synchronisée change ici
LISTES_PAR_DEFAUT = {"Tâches": "@default"}
GROUPE = "Google"             # où vont les autres listes de Google


class ErreurGoogle(Exception):
    pass


# ---------------------------------------------------------------- l'API Google Tasks
class ApiTaches:
    """Les quelques appels utiles de l'API Google Tasks (REST)."""

    def __init__(self, session) -> None:
        self.session = session          # google.auth.transport.requests.AuthorizedSession

    def _appel(self, methode: str, chemin: str, **kw):
        r = self.session.request(methode, API + chemin, timeout=30, **kw)
        if r.status_code == 404 and methode == "DELETE":
            return None                 # déjà supprimée
        if r.status_code >= 400:
            raise ErreurGoogle(f"Google Tasks {methode} {chemin} : {r.status_code} {r.text[:200]}")
        return r.json() if r.content else None

    def liste(self, liste_id: str) -> dict:
        return self._appel("GET", f"/users/@me/lists/{liste_id}")

    def listes(self) -> list[dict]:
        out, jeton = [], None
        while True:
            params = {"maxResults": 100}
            if jeton:
                params["pageToken"] = jeton
            r = self._appel("GET", "/users/@me/lists", params=params)
            out += r.get("items", [])
            jeton = r.get("nextPageToken")
            if not jeton:
                return out

    def taches(self, liste_id: str) -> list[dict]:
        out, jeton = [], None
        while True:
            params = {"maxResults": 100, "showCompleted": "true", "showHidden": "true"}
            if jeton:
                params["pageToken"] = jeton
            r = self._appel("GET", f"/lists/{liste_id}/tasks", params=params)
            out += r.get("items", [])
            jeton = r.get("nextPageToken")
            if not jeton:
                return out

    def inserer(self, liste_id: str, corps: dict, parent: str | None = None) -> dict:
        """`parent` : identifiant de la tâche dont c'est une sous-tâche."""
        return self._appel("POST", f"/lists/{liste_id}/tasks", json=corps,
                           params={"parent": parent} if parent else None)

    def rattacher(self, liste_id: str, tache_id: str, parent: str | None) -> dict:
        """Met une tâche sous une autre (sous-tâche) ou au premier niveau (parent None)."""
        return self._appel("POST", f"/lists/{liste_id}/tasks/{tache_id}/move",
                           params={"parent": parent} if parent else None)

    def modifier(self, liste_id: str, tache_id: str, corps: dict) -> dict:
        return self._appel("PATCH", f"/lists/{liste_id}/tasks/{tache_id}", json=corps)

    def supprimer(self, liste_id: str, tache_id: str) -> None:
        self._appel("DELETE", f"/lists/{liste_id}/tasks/{tache_id}")

    def supprimer_liste(self, liste_id: str) -> None:
        self._appel("DELETE", f"/users/@me/lists/{liste_id}")

    def creer_liste(self, titre: str) -> dict:
        return self._appel("POST", "/users/@me/lists", json={"title": titre})

    def renommer_liste(self, liste_id: str, titre: str) -> None:
        self._appel("PATCH", f"/users/@me/lists/{liste_id}", json={"title": titre})


# ---------------------------------------------------------------- conversions
def etat_note(e, parent: str | None = None) -> dict:
    """Une note de Nestor, vue comme Google la verrait ; `parent` : gid de sa tâche."""
    titre, _, notes = e.texte.partition("\n")
    d = {"titre": titre, "notes": notes, "fait": e.fait,
         "jour": e.rappel.strftime("%Y-%m-%d") if e.rappel else None}
    if parent:                      # absent sinon : les instantanés d'avant restent égaux
        d["parent"] = parent
    return d


def etat_google(t: dict) -> dict:
    d = {"titre": (t.get("title") or "").strip(), "notes": (t.get("notes") or "").strip(),
         "fait": t.get("status") == "completed",
         "jour": (t.get("due") or "")[:10] or None}
    if t.get("parent"):
        d["parent"] = t["parent"]
    return d


def corps_google(etat: dict) -> dict:
    corps = {"title": etat["titre"], "notes": etat["notes"] or None,
             "status": "completed" if etat["fait"] else "needsAction",
             "due": f"{etat['jour']}T00:00:00.000Z" if etat["jour"] else None}
    if not etat["fait"]:
        corps["completed"] = None
    return corps


def vers_note(etat: dict, ancien_rappel: datetime | None = None) -> dict:
    """Une tâche Google -> note de Nestor ; l'heure du rappel est gardée si le jour est le même
    (Google n'a pas d'heure), sinon 9 h."""
    texte = etat["titre"] + (f"\n{etat['notes']}" if etat["notes"] else "")
    rappel = None
    if etat["jour"]:
        jour = datetime.strptime(etat["jour"], "%Y-%m-%d").date()
        heure = ancien_rappel.time() if ancien_rappel else HEURE_PAR_DEFAUT
        rappel = datetime.combine(jour, heure)
    return {"texte": texte or "(sans titre)", "fait": etat["fait"], "rappel": rappel}


def synchroniser_liste(carnet: Carnet, chemin: str, api: ApiTaches, liste_id: str,
                       instantane: dict) -> tuple[dict, dict]:
    """Synchronise une liste ; renvoie (nouvel instantané, compte des changements)."""
    compte = {"vers_google": 0, "depuis_google": 0}
    locales = carnet.elements(chemin)
    distantes = {t["id"]: t for t in api.taches(liste_id) if not t.get("deleted")}
    nouvel: dict[str, dict] = {}
    modifs: dict[str, dict | None] = {}
    identifiants: list[tuple[int, str, str]] = []
    vus: set[str] = set()
    gid_ligne = {e.ligne: e.gid for e in locales if e.gid}  # complété au fil des envois

    def envoyer(e, etat):
        corps = {k: v for k, v in corps_google(etat).items() if v is not None}
        # Une sous-tâche : sous sa tâche (envoyée juste avant si elle est nouvelle).
        t = api.inserer(liste_id, corps, **({"parent": etat["parent"]} if etat.get("parent") else {}))
        identifiants.append((e.ligne, e.texte, t["id"]))
        gid_ligne[e.ligne] = t["id"]
        nouvel[t["id"]] = etat
        vus.add(t["id"])
        compte["vers_google"] += 1

    for e in locales:
        L = etat_note(e, gid_ligne.get(e.parent) if e.parent is not None else None)
        if not e.gid or e.gid in vus:
            envoyer(e, L)
            continue
        vus.add(e.gid)
        S, T = instantane.get(e.gid), distantes.get(e.gid)
        if T is None:
            if S is not None:                       # supprimée dans Google
                modifs[e.gid] = None
                compte["depuis_google"] += 1
            else:                                   # identifiant inconnu : on la renvoie
                envoyer(e, L)
            continue
        G = etat_google(T)
        if L == G:
            nouvel[e.gid] = L
        elif S is not None and L == S:              # changée dans Google seulement
            modifs[e.gid] = {**vers_note(G, e.rappel), "parent": G.get("parent")}
            nouvel[e.gid] = G
            compte["depuis_google"] += 1
        else:                                       # changée ici (ou des deux côtés) : ici gagne
            if L.get("parent") != G.get("parent"):
                api.rattacher(liste_id, e.gid, L.get("parent"))
            if {k: v for k, v in L.items() if k != "parent"} != {k: v for k, v in G.items() if k != "parent"}:
                api.modifier(liste_id, e.gid, corps_google(L))
            nouvel[e.gid] = L
            compte["vers_google"] += 1

    nouveaux = []
    for gid, T in distantes.items():
        if gid in vus:
            continue
        if gid in instantane:                       # supprimée ici
            api.supprimer(liste_id, gid)
            compte["vers_google"] += 1
        else:                                       # nouvelle dans Google
            G = etat_google(T)
            if (not G["titre"] and not G["notes"]) or G["fait"]:
                continue        # vide (en cours de saisie) ou déjà terminée : pas d'archives ici
            nouveaux.append({**vers_note(G), "gid": gid, "parent": G.get("parent")})
            nouvel[gid] = G
            compte["depuis_google"] += 1

    carnet.appliquer_synchro(chemin, modifs, nouveaux, identifiants)
    return nouvel, compte


# ---------------------------------------------------------------- le service
class Google:
    """Connexion, état et fil de synchronisation."""

    def __init__(self, carnet: Carnet, dossier: Path | None = None, fabrique_api=None,
                 agenda=None, fabrique_api_agenda=None) -> None:
        self.carnet = carnet
        self.agenda = agenda                        # agenda.Agenda, ou None
        self.dossier = Path(dossier) if dossier else carnet.racine.parent
        self.jeton = self.dossier / "google_jeton.json"
        self.fichier_etat = self.dossier / "google_synchro.json"
        self._fabrique_api = fabrique_api or self._api_reelle
        self._fabrique_api_agenda = fabrique_api_agenda or (
            lambda: google_agenda.ApiAgenda(self._session(), ErreurGoogle))
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._reveil = threading.Event()
        self.connexion_en_cours = False
        self.erreur = ""
        self.derniere = ""                          # heure de la dernière synchro réussie
        self._dates_fichiers: dict[str, float] = {}
        self.etat = self._charger_etat()
        if self.agenda is not None:
            google_agenda.appliquer_reglages(self.agenda, self.etat["agendas"])

    # ------------------------------------------------------------ fichiers
    def client(self) -> Path | None:
        for f in sorted(self.dossier.glob("client_secret*.json")):
            return f
        return None

    def _charger_etat(self) -> dict:
        try:
            etat = json.loads(self.fichier_etat.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            etat = {}
        etat.setdefault("listes", {c: {"google": g, "instantane": {}, "principale": True}
                                   for c, g in LISTES_PAR_DEFAUT.items()})
        # (état d'avant : la principale était reconnue à son nom)
        if not any(x.get("principale") for x in etat["listes"].values()):
            for c in LISTES_PAR_DEFAUT:
                if c in etat["listes"]:
                    etat["listes"][c]["principale"] = True
        etat.setdefault("agendas", {})
        etat.setdefault("listes_a_supprimer", [])
        # Listes du groupe « Google » dont la liste Google a été supprimée dans Google :
        # gardées dans Nestor, mais pas renvoyées (sinon elles reviendraient sans fin).
        etat.setdefault("detachees", [])
        return etat

    def _enregistrer_etat(self) -> None:
        tmp = self.fichier_etat.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.etat, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.fichier_etat)

    # ------------------------------------------------------------ listes supprimées ici
    def lien_liste(self, chemin: str) -> str:
        """« principale » (la liste « Mes tâches » de Google), « liee » ou « »."""
        x = self.etat["listes"].get(chemin)
        if x is None or not self.connecte():
            return ""
        return "principale" if x.get("principale") else "liee"

    def verifier_suppression(self, chemin: str) -> None:
        if self.lien_liste(chemin) == "principale":
            raise RefusNote(f"« {chemin} » va avec la liste principale de Google Tasks, qui ne "
                            "peut pas être supprimée : effacez plutôt ses éléments.")

    def liste_renommee(self, ancien: str, nouveau: str, nom: str) -> None:
        """Une liste a été renommée ici : le lien suit, et le nom est envoyé à Google."""
        with self._verrou:
            detachees = self.etat["detachees"]
            if ancien in detachees:                 # reste détachée tant qu'elle est du groupe
                detachees.remove(ancien)
                if nouveau.startswith(GROUPE + "/"):
                    detachees.append(nouveau)
                self._enregistrer_etat()
            x = self.etat["listes"].get(ancien)
            if x is None or ancien == nouveau:
                self.synchroniser_bientot()         # entrée dans le groupe « Google » ?
                return
            self.etat["listes"][nouveau] = self.etat["listes"].pop(ancien)
            x["titre_a_envoyer"] = nom
            if ancien in self._dates_fichiers:
                self._dates_fichiers[nouveau] = self._dates_fichiers.pop(ancien)
            self._enregistrer_etat()
        log.info("Liste reliée renommée : %s -> %s", ancien, nouveau)
        self.synchroniser_bientot()

    def groupe_renomme(self, ancien: str, nouveau: str) -> None:
        """Un groupe a été renommé ici : les listes reliées qu'il contient gardent leur lien."""
        with self._verrou:
            listes = self.etat["listes"]
            for c in [c for c in listes if c.startswith(ancien + "/")]:
                listes[nouveau + c[len(ancien):]] = listes.pop(c)
            self.etat["detachees"] = [nouveau + c[len(ancien):] if c.startswith(ancien + "/") else c
                                      for c in self.etat["detachees"]]
            self._enregistrer_etat()
        self.synchroniser_bientot()

    def liste_supprimee(self, chemin: str) -> None:
        """Une liste reliée à Google a été supprimée ici : elle le sera aussi dans Google."""
        with self._verrou:
            if chemin in self.etat["detachees"]:
                self.etat["detachees"].remove(chemin)
                self._enregistrer_etat()
            x = self.etat["listes"].pop(chemin, None)
            if x is None:
                return
            if self.connecte():
                self.etat["listes_a_supprimer"].append(x["google"])
            self._enregistrer_etat()
        self.synchroniser_bientot()

    def connecte(self) -> bool:
        return self.jeton.is_file()

    def agenda_autorise(self) -> bool:
        """L'accès à Google Agenda a-t-il été donné ? (connexion faite avant l'étape 17 :
        seulement les tâches ; il faut se reconnecter une fois)."""
        try:
            portees = json.loads(self.jeton.read_text(encoding="utf-8")).get("scopes") or []
        except (OSError, ValueError, AttributeError):
            return False
        return google_agenda.PORTEE in portees

    def resume(self) -> dict:
        return {"client": self.client() is not None, "connecte": self.connecte(),
                "agenda": self.agenda is not None and self.agenda_autorise(),
                "agenda_a_autoriser": self.agenda is not None and self.connecte()
                and not self.agenda_autorise(),
                "connexion_en_cours": self.connexion_en_cours, "erreur": self.erreur,
                "derniere": self.derniere, "listes": sorted(self.etat["listes"]),
                "agendas": sorted(self.etat["agendas"])}

    # ------------------------------------------------------------ connexion
    def connecter(self) -> None:
        """Ouvre la page de Google dans le navigateur (dans un fil : on attend l'accord de
        l'utilisateur jusqu'à 5 minutes)."""
        client = self.client()
        if client is None:
            raise RefusNote("Fichier client_secret….json absent de Documents\\Nestor.")
        if self.connexion_en_cours:
            return
        self.connexion_en_cours = True
        self.erreur = ""

        def attendre():
            try:
                from google_auth_oauthlib.flow import InstalledAppFlow
                flux = InstalledAppFlow.from_client_secrets_file(str(client), PORTEES)
                acces = flux.run_local_server(
                    host="127.0.0.1", port=0, open_browser=True, timeout_seconds=300,
                    authorization_prompt_message="",
                    success_message="Nestor est connecté à Google (tâches et agenda). "
                                    "Vous pouvez fermer cette page.")
                self.jeton.write_text(acces.to_json(), encoding="utf-8")
                log.info("Connecté à Google")
                self.synchroniser_bientot()
            except Exception as ex:                 # refus, délai dépassé, réseau…
                log.exception("Connexion à Google impossible")
                self.erreur = f"Connexion à Google impossible ({type(ex).__name__})."
            finally:
                self.connexion_en_cours = False
        threading.Thread(target=attendre, name="google-connexion", daemon=True).start()

    def deconnecter(self) -> None:
        with self._verrou:
            self.jeton.unlink(missing_ok=True)
            for x in list(self.etat["listes"].values()) + list(self.etat["agendas"].values()):
                x["instantane"] = {}
            self._enregistrer_etat()
        self.derniere = ""
        log.info("Déconnecté de Google Tasks")

    def _session(self):
        from google.auth.transport.requests import AuthorizedSession, Request
        from google.oauth2.credentials import Credentials
        acces = Credentials.from_authorized_user_file(str(self.jeton))   # portées du jeton
        if not acces.valid:
            acces.refresh(Request())
            self.jeton.write_text(acces.to_json(), encoding="utf-8")
        return AuthorizedSession(acces)

    def _api_reelle(self) -> ApiTaches:
        return ApiTaches(self._session())

    # ------------------------------------------------------------ synchronisation
    def synchroniser(self) -> dict:
        """Synchronise toutes les listes choisies ; renvoie le compte des changements."""
        if not self.connecte():
            raise RefusNote("Pas connecté à Google.")
        total = {"vers_google": 0, "depuis_google": 0}
        with self._verrou:
            try:
                api = self._fabrique_api()
                for gid in list(self.etat["listes_a_supprimer"]):
                    api.supprimer_liste(gid)
                    self.etat["listes_a_supprimer"].remove(gid)
                    self._enregistrer_etat()
                    log.info("Liste supprimée aussi dans Google")
                for x in self.etat["listes"].values():      # noms changés ici
                    if x.get("titre_a_envoyer") and not x["google"].startswith("@"):
                        api.renommer_liste(x["google"], x["titre_a_envoyer"])
                        del x["titre_a_envoyer"]
                        self._enregistrer_etat()
                self._suivre_listes_google(api)
                self._envoyer_nouvelles_listes(api)
                for chemin, x in self.etat["listes"].items():
                    try:
                        self.carnet.elements(chemin)
                    except RefusNote:
                        log.warning("Liste synchronisée introuvable : %s", chemin)
                        continue
                    x["instantane"], compte = synchroniser_liste(
                        self.carnet, chemin, api, x["google"], x["instantane"])
                    self._enregistrer_etat()
                    self._dates_fichiers[chemin] = self._date_fichier(chemin)
                    for k in total:
                        total[k] += compte[k]
                if self.agenda is not None and self.agenda_autorise():
                    compte = self._synchroniser_agendas()
                    for k in total:
                        total[k] += compte[k]
            except Exception as ex:
                self.erreur = _message(ex)
                raise
        self.erreur = ""
        self.derniere = datetime.now().strftime("%H:%M")
        if any(total.values()):
            log.info("Synchro Google : %s", total)
        return total

    def _synchroniser_agendas(self) -> dict:
        total = {"vers_google": 0, "depuis_google": 0}
        api = self._fabrique_api_agenda()
        agendas = self.etat["agendas"]
        google_agenda.suivre_agendas(self.agenda, api, agendas)
        self._enregistrer_etat()
        for chemin, x in agendas.items():
            x["instantane"], compte = google_agenda.synchroniser_agenda(
                self.agenda, chemin, api, x["google"], x["instantane"],
                bool(x.get("lecture_seule")), fuseau=x.get("fuseau") or google_agenda.FUSEAU_PAR_DEFAUT)
            self._enregistrer_etat()
            self._dates_fichiers["agenda:" + chemin] = self._date_fichier("agenda:" + chemin)
            for k in total:
                total[k] += compte[k]
        return total

    def _suivre_listes_google(self, api) -> None:
        """Relie chaque liste de Google à une liste de Nestor (groupe « Google »), et oublie
        celles supprimées dans Google."""
        listes = self.etat["listes"]
        for x in listes.values():
            if x["google"].startswith("@"):         # « @default » -> son vrai identifiant
                x["google"] = api.liste(x["google"])["id"]
        distantes = api.listes()
        ids = {l["id"] for l in distantes}
        for chemin in [c for c, x in listes.items() if x["google"] not in ids]:
            log.info("Liste supprimée dans Google, plus synchronisée : %s", chemin)
            del listes[chemin]
            if chemin.startswith(GROUPE + "/") and chemin not in self.etat["detachees"]:
                self.etat["detachees"].append(chemin)
        lies = {x["google"] for x in listes.values()} | set(self.etat["listes_a_supprimer"])
        for l in distantes:
            if l["id"] in lies:
                continue
            chemin = self._liste_locale(l.get("title") or "Sans titre")
            listes[chemin] = {"google": l["id"], "instantane": {}}
            log.info("Nouvelle liste Google suivie : %s", chemin)
        self._enregistrer_etat()

    def _listes_a_envoyer(self) -> list[str]:
        """Les listes du groupe « Google » de Nestor qui n'ont pas encore de liste Google
        (créées ici, ou déplacées dans le groupe), sauf celles supprimées dans Google."""
        dossier = self.carnet.racine / GROUPE
        if not dossier.is_dir():
            return []
        ecartees = set(self.etat["listes"]) | set(self.etat["detachees"])
        return [f"{GROUPE}/{f.stem}" for f in sorted(dossier.glob("*.md"))
                if f.is_file() and not f.name.startswith(".")
                and f"{GROUPE}/{f.stem}" not in ecartees]

    def _envoyer_nouvelles_listes(self, api) -> None:
        """Crée dans Google Tasks les listes du groupe « Google » qui n'y sont pas encore ;
        leurs éléments partent ensuite avec la synchro normale."""
        presentes = {f"{GROUPE}/{f.stem}" for f in (self.carnet.racine / GROUPE).glob("*.md")} \
            if (self.carnet.racine / GROUPE).is_dir() else set()
        self.etat["detachees"] = [c for c in self.etat["detachees"] if c in presentes]
        for chemin in self._listes_a_envoyer():
            gid = api.creer_liste(chemin.split("/", 1)[1])["id"]
            self.etat["listes"][chemin] = {"google": gid, "instantane": {}}
            self._enregistrer_etat()            # tout de suite : jamais deux fois la même
            log.info("Liste créée aussi dans Google : %s", chemin)
        self._enregistrer_etat()

    def _liste_locale(self, titre: str) -> str:
        """La liste de Nestor pour une liste Google : « Google/<titre> », reprise si elle existe
        et n'est pas déjà reliée, sinon créée (« (2) » ajouté si le nom est pris)."""
        lies = set(self.etat["listes"])
        existantes = {x["chemin"].casefold(): x["chemin"] for x in self.carnet.listes()}
        for n in range(1, 100):
            nom = titre if n == 1 else f"{titre} ({n})"
            try:
                voulu = f"{GROUPE}/{nom}"
                trouve = existantes.get(voulu.casefold())
                if trouve:
                    if trouve not in lies:
                        return trouve
                    continue
                return self.carnet.creer_liste(nom, GROUPE)["chemin"]
            except RefusNote:
                continue
        raise RefusNote(f"Impossible de créer la liste « {titre} ».")

    def _date_fichier(self, chemin: str) -> float:
        try:
            if chemin.startswith("agenda:"):
                return (self.agenda.racine / (chemin[7:] + ".md")).stat().st_mtime
            return (self.carnet.racine / (chemin + ".md")).stat().st_mtime
        except OSError:
            return 0.0

    def synchroniser_bientot(self) -> None:
        self._reveil.set()

    def demarrer(self) -> None:
        threading.Thread(target=self._boucle, name="google", daemon=True).start()

    def arreter(self) -> None:
        self._arret.set()
        self._reveil.set()

    def _boucle(self) -> None:
        derniere_complete = 0.0
        while not self._arret.is_set():
            if self.connecte():
                suivis = list(self.etat["listes"]) + ["agenda:" + c for c in self.etat["agendas"]]
                change = any(self._date_fichier(c) != self._dates_fichiers.get(c)
                             for c in suivis) or bool(self._listes_a_envoyer())
                if change or time.monotonic() - derniere_complete >= INTERVALLE_S \
                        or self._reveil.is_set():
                    self._reveil.clear()
                    try:
                        self.synchroniser()
                    except Exception as ex:
                        log.warning("Synchro Google impossible : %s", _message(ex))
                    derniere_complete = time.monotonic()
            self._reveil.wait(VERIFICATION_S)


def _message(ex: Exception) -> str:
    nom = type(ex).__name__
    if "accessNotConfigured" in str(ex) or "SERVICE_DISABLED" in str(ex):
        return ("Activez « Google Calendar API » dans la console Google Cloud "
                "(API et services, Bibliothèque).")
    if nom == "RefreshError":
        return "Google a retiré l'accès : reconnectez Nestor à Google."
    if nom in ("ConnectionError", "Timeout", "ReadTimeout", "ConnectTimeout"):
        return "Pas d'Internet : synchro Google remise à plus tard."
    return f"Synchro Google impossible ({nom})."
