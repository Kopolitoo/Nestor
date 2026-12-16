"""Serveur web local : Vocea et Prunel envoient leurs ordres ici.

N'écoute que sur 127.0.0.1 : aucun autre ordinateur du réseau ne peut s'en servir.

Adresses (réponses en JSON) :
  GET  /  ou  /maison                 -> page web « Maison » (boutons des appareils)
  GET  /reglages                      -> page web des réglages (pièces, noms, protections,
                                         compte Tuya) ; écrit config/appareils.yaml
  GET  /sante                         -> {"ok": true, "version": …}
  GET  /etat                          -> tous les appareils et imprimantes (dernier relevé)
  GET  /appareils/<nom>               -> état lu à l'instant sur l'appareil
  POST /appareils/<nom>/<ordre>       -> ordre : allumer, eteindre, basculer, luminosite,
                                         couleur, blanc, consommation, etat
                                         corps : {"valeur": …, "confirme": false}
  GET  /imprimantes/<nom>             -> état de l'imprimante
  POST /phrase                        -> corps : {"texte": "allume la lumière", "confirme": false}
                                         (notes aussi : « ajoute du pain à la liste des courses »)
  POST /reponse                       -> {"texte"} : réponse à la question posée (réponse d'une
                                         phrase avec "question" et "attente": "texte")
  POST /comprendre                    -> {"compris": bool, "intention"} SANS rien exécuter
  GET  /listes                        -> noms des appareils, ampoules, imprimantes, couleurs
  GET  /historique                    -> page web : graphiques de la consommation des prises
                                         (?prise=<slug> pour n'en montrer qu'une au départ)
  GET  /historique/prises             -> les prises qui mesurent leur consommation
  GET  /historique/donnees?prises=a,b&debut=<s>&fin=<s>
                                      -> moyennes par minute ou par heure, énergie (kWh)
  GET  /reglages/donnees              -> la configuration, SANS les clés locales
  POST /reglages/appareil             -> {categorie, ref, nom, alias, genre, piece,
                                          alimente_par, protection, seuil_w, avertissement}
  POST /reglages/pieces               -> {action: creer|renommer|supprimer|monter|descendre,
                                          nom, nouveau}
  GET  /reglages/tuya                 -> étape de la connexion au compte Tuya, QR code, journal
  GET  /notes                         -> page web des notes et listes (#<chemin> = liste ouverte)
  GET  /notes/listes                  -> toutes les listes {chemin, nom, groupe, a_faire, total}
  GET  /notes/liste?chemin=<chemin>   -> une liste et ses éléments {ligne, texte, fait}
  POST /notes/ajouter {chemin, texte, rappel?, avec_date?} (rappel : date dite, « demain à
       10 h » ; avec_date : une date en fin de texte devient le rappel), /notes/cocher {chemin, ligne, texte, fait},
       /notes/supprimer {chemin, ligne, texte},
       /notes/modifier {chemin, ligne, texte, nouveau, rappel?} (rappel : date dite, « » = retiré),
       /notes/rappel {chemin, ligne, texte, rappel: "AAAA-MM-JJTHH:MM" | ""} (glisser dans l'agenda),
       /notes/sous-tache {chemin, ligne, texte, nouveau, rappel?} (ajoute une sous-tâche),
       /notes/imbriquer {chemin, ligne, texte, sous} (sous : devient sous-tâche de la tâche
       au-dessus ; sinon redevient une tâche),
       /notes/deplacer {chemin, ligne, texte, vers}, /notes/priorite {chemin, ligne, texte,
       priorite: "haute"|"basse"|""}, /notes/trier {chemin, ordre: faits_en_bas|date|priorite},
       /notes/placer {chemin, ligne, texte, index},
       /notes/ordre-listes {groupe, chemins},
       /notes/importer {texte, chemin | nouvelle: {nom, groupe}, apercu, sans_doublons},
       /notes/ordre-groupes {groupes}, /notes/vider {chemin} (retire les cochés),
       /notes/creer {nom, groupe}, /notes/trier {chemin, ordre: "faits_en_bas"},
       /notes/joindre?chemin=…&ligne=…&texte=…&nom=… (corps : le fichier, 100 Mo au plus),
       /notes/retirer-piece {chemin, ligne, texte, nom}, /notes/ouvrir-piece {nom},
       /notes/rattacher {chemin, ligne, texte, cible_ligne, cible_texte, dedans}
         (glisser-déposer : sous-tâche de la cible, ou à sa place et à son niveau),
       /notes/renommer {chemin, nom, groupe} (renommer et/ou changer de groupe),
       /notes/renommer-groupe {groupe, nom}
  GET  /notes/partage?chemin=<chemin>&faits=1 -> le texte à partager (faits=1 : avec les cochés)
  POST /notes/partager {chemin, canal: "whatsapp"|"email", faits} -> ouvre WhatsApp / le courrier
  GET  /agenda                        -> page de l'agenda (mois)
  GET  /agenda/agendas, /agenda/evenements?debut=AAAA-MM-JJ&fin=AAAA-MM-JJ
  POST /agenda/ajouter {agenda, titre, date, heure, duree (min), journee, lieu, repetition},
       /agenda/modifier {chemin, ligne, ancien_titre, …, repetition, occurrence, portee},
       /agenda/supprimer {chemin, ligne, titre, occurrence, portee},
       /agenda/retablir {chemin, ligne, titre, serie_titre, occurrence} (annule « seulement
       celui-ci » : le rendez-vous à part est retiré, le jour revient dans sa série),
       /agenda/annuler {jeton} (jeton « annulation » rendu par modifier et supprimer : remet
       les agendas comme avant, s'ils n'ont pas changé depuis)
       (série : occurrence = début prévu de celle ouverte, « AAAA-MM-JJTHH:MM » ;
        portee = une | suivantes | toutes ; repetition = règle RRULE, « » = une seule fois)
  GET  /google/etat                   -> {client, connecte, connexion_en_cours, erreur, derniere}
  POST /google/connecter, /google/synchroniser, /google/deconnecter  (Google Tasks, facultatif)
  POST /reglages/tuya/qr {code}, /reglages/tuya/annuler, /reglages/tuya/ajouter {ref}
  POST /reglages/chercher             -> cherche sur le réseau local (sans le nuage) les
                                         appareils qui ne répondent pas ; suivi : /reglages/tuya

Chaque POST doit porter l'en-tête « X-Nestor: 1 » (l'ancien « X-Maison: 1 » reste accepté) : une
page web ouverte dans le navigateur ne peut pas l'ajouter sans autorisation, elle ne peut donc
pas piloter la maison à votre place. Les pages servies par Nestor elles-mêmes l'ajoutent (même
origine). Un en-tête Origin venant
d'un autre site est refusé.
Réponse d'un ordre : {"ok", "reponse" (phrase à dire), "confirmation" (question, si une
confirmation est demandée : renvoyer le même ordre avec "confirme": true), "etat"}.
"""

from __future__ import annotations

import json
import logging
import socket
import time
from datetime import date, datetime, time as dtime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import __version__, dates
from .assistant import Assistant
from .maison import Maison
from .notes import Carnet, RefusNote, lire_import
from .reglages import RefusReglage, Reglages

log = logging.getLogger("nestor.serveur")

HOTES_AUTORISES = {"127.0.0.1", "localhost"}
TAILLE_MAX = 10_000
PIECE_MAX = 100 * 1024 * 1024        # une pièce jointe : 100 Mo au plus
# Pièces jointes qu'un clic ne lance pas (programmes, scripts) : on montre leur dossier.
EXTENSIONS_A_NE_PAS_LANCER = {".exe", ".com", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js",
                              ".jse", ".wsf", ".wsh", ".msi", ".msp", ".scr", ".hta", ".lnk",
                              ".pif", ".reg", ".jar", ".cpl", ".url", ".appref-ms"}
PAGE_HISTORIQUE = Path(__file__).with_name("historique.html")
PAGE_MAISON = Path(__file__).with_name("maison.html")
PAGE_REGLAGES = Path(__file__).with_name("reglages.html")
PAGE_NOTES = Path(__file__).with_name("notes.html")
PAGE_AGENDA = Path(__file__).with_name("agenda.html")
ICONE = Path(__file__).with_name("nestor.ico")     # icône de l'onglet du navigateur
# La page n'a le droit de parler qu'à Nestor ; rien d'extérieur (ni police, ni script).
CSP_PAGE = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
DUREE_MAX_S = 400 * 86400


def _quand_rdv(corps: dict) -> tuple[datetime, datetime | None, bool]:
    """Début, fin et « toute la journée » d'un rendez-vous envoyé par la page de l'agenda :
    date, heure, date_fin (facultative), heure_fin (ou duree en minutes), journee."""
    jour = date.fromisoformat(str(corps.get("date") or ""))
    jour_fin = date.fromisoformat(str(corps.get("date_fin") or jour.isoformat()))
    if jour_fin < jour:
        raise RefusNote("La fin est avant le début.")
    if corps.get("journee") is True:
        return datetime.combine(jour, dtime(0)), datetime.combine(jour_fin + timedelta(days=1), dtime(0)), True
    debut = datetime.combine(jour, dtime.fromisoformat(str(corps.get("heure") or "")))
    if corps.get("heure_fin"):
        fin = datetime.combine(jour_fin, dtime.fromisoformat(str(corps["heure_fin"])))
        if fin <= debut and jour_fin == jour:
            fin += timedelta(days=1)                # 23 h – 1 h : finit le lendemain
        if fin <= debut:
            raise RefusNote("La fin est avant le début.")
    else:
        fin = debut + timedelta(minutes=max(5, min(24 * 60, int(corps.get("duree") or 60))))
    return debut, fin, False


def _occurrence(corps: dict) -> datetime | None:
    """Début prévu de l'occurrence d'une série qu'on a ouverte (« AAAA-MM-JJTHH:MM »)."""
    texte = str(corps.get("occurrence") or "").strip()
    return datetime.fromisoformat(texte) if texte else None


def creer_serveur(maison: Maison, port: int, hote: str = "127.0.0.1",
                  reglages: Reglages | None = None,
                  carnet: Carnet | None = None,
                  assistant: Assistant | None = None,
                  google=None, agenda=None) -> ThreadingHTTPServer:
    """`reglages`, `carnet` : None = page désactivée (tests qui n'en ont pas besoin).
    `assistant` : comprend les phrases (notes, puis domotique) ; créé ici s'il manque.
    `google` : synchro Google Tasks (google_taches.Google), facultative."""
    if assistant is None:
        assistant = Assistant(maison, carnet, agenda=agenda)

    class Gestionnaire(BaseHTTPRequestHandler):
        server_version = f"Nestor/{__version__}"

        def log_message(self, format, *args):      # noqa: A002 (nom imposé)
            log.debug("%s - %s", self.address_string(), format % args)

        # -------------------------------------------------- réponses
        def _json(self, code: int, donnees: dict):
            corps = json.dumps(donnees, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def _html(self, corps: bytes):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP_PAGE)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(corps)

        def _icone(self):
            corps = ICONE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/x-icon")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(corps)

        def _historique(self, p: list[str]):
            if maison.historique is None:
                return self._json(503, {"ok": False, "reponse": "Historique désactivé."})
            if p == ["historique"]:
                # ?prise= accepte aussi un nom dit (« télé », « K1 » -> sa prise) : Vocea
                # envoie le nom compris ; on redirige vers le slug que la page connaît.
                voulu = (parse_qs(urlparse(self.path).query).get("prise") or [""])[0]
                if voulu:
                    objet = maison.trouver(voulu)
                    if objet is not None and objet.type == "imprimante":
                        objet = objet.parent
                    if objet is not None and objet.slug != voulu:
                        self.send_response(302)
                        self.send_header("Location", "/historique?prise=" + quote(objet.slug))
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                return self._html(PAGE_HISTORIQUE.read_bytes())
            if p == ["historique", "prises"]:
                return self._json(200, {"ok": True, "prises": maison.prises_mesurees()})
            if p == ["historique", "donnees"]:
                q = parse_qs(urlparse(self.path).query)
                try:
                    fin = float(q.get("fin", [time.time()])[0])
                    debut = float(q.get("debut", [fin - 86400])[0])
                except ValueError:
                    return self._json(400, {"ok": False, "reponse": "Période illisible."})
                if not debut < fin or fin - debut > DUREE_MAX_S:
                    return self._json(400, {"ok": False, "reponse": "Période incorrecte."})
                connues = {x["slug"] for x in maison.prises_mesurees()}
                demandees = [x for x in (q.get("prises", [""])[0]).split(",") if x]
                prises = [x for x in demandees if x in connues] if demandees else sorted(connues)
                return self._json(200, {"ok": True, "debut": debut, "fin": fin,
                                        **maison.historique.lire(prises, debut, fin)})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _hote_correct(self) -> bool:
            # Protection contre le « DNS rebinding » : une page web qui se ferait passer pour
            # 127.0.0.1 garderait son propre nom dans l'en-tête Host.
            hote_demande = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return hote_demande in HOTES_AUTORISES

        def _origine_correcte(self) -> bool:
            origine = self.headers.get("Origin")
            if origine is None:
                return True
            return (urlparse(origine).hostname or "") in HOTES_AUTORISES

        def _reglages_get(self, p: list[str]):
            if reglages is None:
                return self._json(503, {"ok": False, "reponse": "Réglages désactivés."})
            if p == ["reglages", "donnees"]:
                return self._json(200, {"ok": True, **reglages.donnees()})
            if p == ["reglages", "tuya"]:
                return self._json(200, {"ok": True, **reglages.tuya_etat()})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _reglages_post(self, p: list[str], corps: dict):
            if reglages is None:
                return self._json(503, {"ok": False, "reponse": "Réglages désactivés."})
            try:
                if p == ["reglages", "appareil"]:
                    return self._json(200, reglages.modifier(corps))
                if p == ["reglages", "pieces"]:
                    return self._json(200, reglages.pieces(corps))
                if p == ["reglages", "tuya", "qr"]:
                    return self._json(200, reglages.tuya_demarrer(corps.get("code")))
                if p == ["reglages", "chercher"]:
                    return self._json(200, reglages.chercher_absents())
                if p == ["reglages", "tuya", "annuler"]:
                    return self._json(200, reglages.tuya_annuler())
                if p == ["reglages", "tuya", "ajouter"]:
                    return self._json(200, reglages.tuya_ajouter(corps.get("ref")))
            except RefusReglage as e:
                return self._json(200, {"ok": False, "reponse": str(e)})
            except Exception:
                log.exception("Réglages : erreur imprévue")
                return self._json(500, {"ok": False,
                                        "reponse": "Erreur imprévue, voir le journal de Nestor."})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _notes_get(self, p: list[str]):
            if carnet is None:
                return self._json(503, {"ok": False, "reponse": "Notes désactivées."})
            try:
                if p == ["notes", "listes"]:
                    listes = carnet.listes()
                    for x in listes:                # « principale », « liee » ou « »
                        x["google"] = google.lien_liste(x["chemin"]) if google is not None else ""
                    return self._json(200, {"ok": True, "dossier": str(carnet.racine),
                                            "listes": listes})
                if p == ["notes", "liste"]:
                    chemin = (parse_qs(urlparse(self.path).query).get("chemin") or [""])[0]
                    r = carnet.lire(chemin)
                    r["google"] = google.lien_liste(r["chemin"]) if google is not None else ""
                    r["taches"] = r["chemin"] == carnet.liste_taches()
                    return self._json(200, {"ok": True, **r})
                if p == ["notes", "partage"]:
                    q = parse_qs(urlparse(self.path).query)
                    return self._json(200, {"ok": True, **carnet.texte_partage(
                        (q.get("chemin") or [""])[0], (q.get("faits") or ["0"])[0] == "1")})
            except RefusNote as e:
                return self._json(200, {"ok": False, "reponse": str(e)})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _notes_post(self, p: list[str], corps: dict):
            if carnet is None:
                return self._json(503, {"ok": False, "reponse": "Notes désactivées."})
            try:
                chemin = str(corps.get("chemin") or "")
                if p == ["notes", "ajouter"]:
                    texte, rappel = str(corps.get("texte") or ""), None
                    if corps.get("rappel"):
                        rappel = dates.comprendre(str(corps["rappel"]))
                        if rappel is None:
                            return self._json(200, {"ok": False, "reponse": "Date non comprise."})
                    elif corps.get("avec_date") is True and "\n" not in texte.strip():
                        nom, quand = dates.extraire(texte)
                        if quand is not None and nom:
                            texte, rappel = nom, quand
                    r = carnet.ajouter(chemin, texte, rappel=rappel)
                    dit = f", rappel {dates.dire(rappel)}" if rappel else ""
                    return self._json(200, {"ok": True, "reponse": f"Ajouté à {r['nom']}{dit}.", **r})
                if p == ["notes", "cocher"]:
                    r = carnet.cocher(chemin, int(corps.get("ligne")), corps.get("texte"),
                                      corps.get("fait") is True)
                    return self._json(200, {"ok": True, **r})
                if p == ["notes", "modifier"]:
                    rappel = Carnet._GARDER
                    if "rappel" in corps:
                        dit = str(corps.get("rappel") or "").strip()
                        rappel = dates.comprendre(dit) if dit else None
                        if dit and rappel is None:
                            return self._json(200, {"ok": False, "reponse": "Date du rappel non comprise."})
                    r = carnet.modifier(chemin, int(corps.get("ligne")), corps.get("texte"),
                                        corps.get("nouveau"), rappel)
                    return self._json(200, {"ok": True, "reponse": "Modifié.", **r})
                if p == ["notes", "rappel"]:
                    dit = str(corps.get("rappel") or "").strip()
                    try:
                        rappel = datetime.fromisoformat(dit) if dit else None
                    except ValueError:
                        return self._json(200, {"ok": False, "reponse": "Date du rappel non comprise."})
                    r = carnet.definir_rappel(chemin, int(corps.get("ligne")), corps.get("texte"), rappel)
                    quand = f"le {rappel:%d/%m} à {rappel:%H:%M}" if rappel else "sans rappel"
                    return self._json(200, {"ok": True, "reponse": f"« {r['texte'].splitlines()[0]} » {quand}.", **r})
                if p == ["notes", "sous-tache"]:
                    dit = str(corps.get("rappel") or "").strip()
                    rappel = dates.comprendre(dit) if dit else None
                    if dit and rappel is None:
                        return self._json(200, {"ok": False, "reponse": "Date du rappel non comprise."})
                    r = carnet.ajouter_sous_tache(chemin, int(corps.get("ligne")), corps.get("texte"),
                                                  str(corps.get("nouveau") or ""), rappel)
                    return self._json(200, {"ok": True, "reponse":
                                            f"Sous-tâche ajoutée à « {r['tache']} ».", **r})
                if p == ["notes", "imbriquer"]:
                    sous = corps.get("sous") is True
                    r = carnet.imbriquer(chemin, int(corps.get("ligne")), corps.get("texte"), sous)
                    return self._json(200, {"ok": True, "reponse": f"Sous-tâche de « {r['tache']} »."
                                            if sous else "Redevenue une tâche.", **r})
                if p == ["notes", "retirer-piece"]:
                    r = carnet.retirer_piece(chemin, int(corps.get("ligne")), corps.get("texte"),
                                             str(corps.get("nom") or ""))
                    return self._json(200, {"ok": True, "reponse":
                                            f"« {r['nom']} » retiré (mis dans la corbeille).", **r})
                if p == ["notes", "ouvrir-piece"]:
                    f = carnet.chemin_piece(str(corps.get("nom") or ""))
                    if f.suffix.lower() in EXTENSIONS_A_NE_PAS_LANCER:
                        assistant.ouvrir_fichier(str(f.parent))
                        return self._json(200, {"ok": True, "reponse":
                                                f"« {f.name} » est un programme : Nestor ne le lance "
                                                "pas, voici son dossier."})
                    assistant.ouvrir_fichier(str(f))
                    return self._json(200, {"ok": True})
                if p == ["notes", "rattacher"]:
                    r = carnet.rattacher(chemin, int(corps.get("ligne")), corps.get("texte"),
                                         int(corps.get("cible_ligne")), corps.get("cible_texte"),
                                         corps.get("dedans") is True)
                    dit = (f"Sous-tâche de « {r['tache']} »." if r["tache"]
                           else "Redevenue une tâche." if r["sorti"] else "")
                    return self._json(200, {"ok": True, "reponse": dit, **r})
                if p == ["notes", "priorite"]:
                    r = carnet.definir_priorite(chemin, int(corps.get("ligne")), corps.get("texte"),
                                                str(corps.get("priorite") or ""))
                    return self._json(200, {"ok": True, **r})
                if p == ["notes", "deplacer"]:
                    r = carnet.deplacer(chemin, int(corps.get("ligne")), corps.get("texte"),
                                        str(corps.get("vers") or ""))
                    return self._json(200, {"ok": True, "reponse": f"Déplacé vers {r['nom']}.", **r})
                if p == ["notes", "importer"]:
                    titre, elements = lire_import(str(corps.get("texte") or ""))
                    if corps.get("apercu") is True:
                        return self._json(200, {"ok": True, "titre": titre, "elements": [
                            {"texte": t, "fait": f} for t, f in elements]})
                    if not elements:
                        return self._json(200, {"ok": False, "reponse": "Rien à importer."})
                    if isinstance(corps.get("nouvelle"), dict):
                        n = corps["nouvelle"]
                        chemin = carnet.creer_liste(n.get("nom"), n.get("groupe") or "")["chemin"]
                    r = carnet.importer(chemin, elements, corps.get("sans_doublons") is not False)
                    deja = f" ({r['ignores']} déjà présent{'s' if r['ignores'] > 1 else ''})" \
                        if r["ignores"] else ""
                    return self._json(200, {"ok": True, **r, "reponse":
                                            f"{r['ajoutes']} élément{'s' if r['ajoutes'] > 1 else ''} "
                                            f"importé{'s' if r['ajoutes'] > 1 else ''} dans {r['nom']}{deja}."})
                if p == ["notes", "placer"]:
                    r = carnet.placer(chemin, int(corps.get("ligne")), corps.get("texte"),
                                      int(corps.get("index")))
                    return self._json(200, {"ok": True, **r})
                if p == ["notes", "ordre-listes"]:
                    chemins = corps.get("chemins")
                    if not isinstance(chemins, list):
                        raise ValueError("chemins")
                    carnet.ordonner_listes(str(corps.get("groupe") or ""), [str(c) for c in chemins])
                    return self._json(200, {"ok": True})
                if p == ["notes", "ordre-groupes"]:
                    groupes = corps.get("groupes")
                    if not isinstance(groupes, list):
                        raise ValueError("groupes")
                    carnet.ordonner_groupes([str(g) for g in groupes])
                    return self._json(200, {"ok": True})
                if p == ["notes", "supprimer"]:
                    r = carnet.supprimer(chemin, int(corps.get("ligne")), corps.get("texte"))
                    return self._json(200, {"ok": True, "reponse": "Supprimé.", **r})
                if p == ["notes", "vider"]:
                    n = carnet.vider_faits(chemin)
                    return self._json(200, {"ok": True, "nombre": n, "reponse":
                                            f"{n} élément{'s' if n > 1 else ''} retiré"
                                            f"{'s' if n > 1 else ''}."})
                if p == ["notes", "creer"]:
                    r = carnet.creer_liste(corps.get("nom"), corps.get("groupe") or "")
                    if google is not None:
                        google.synchroniser_bientot()       # dans le groupe « Google » ?
                    return self._json(200, {"ok": True, "reponse": f"Liste « {r['nom']} » créée.",
                                            **r})
                if p == ["notes", "partager"]:
                    return self._json(200, assistant.partager(
                        chemin, str(corps.get("canal") or "whatsapp"),
                        corps.get("faits") is True).en_dict())
                if p == ["notes", "trier"]:
                    ordre = str(corps.get("ordre") or "faits_en_bas")
                    r = carnet.trier_ou_inverser(chemin, ordre)
                    dit = {("faits_en_bas", False): "Terminés rangés en bas.",
                           ("faits_en_bas", True): "Terminés rangés en haut.",
                           ("date", False): "Trié par date : la plus proche d'abord.",
                           ("date", True): "Trié par date : la plus lointaine d'abord.",
                           ("priorite", False): "Trié par priorité : haute d'abord.",
                           ("priorite", True): "Trié par priorité : basse d'abord."}
                    return self._json(200, {"ok": True, **r, "reponse":
                                            dit[(ordre, r["inverse"])] if r["nombre"]
                                            else "Rien à trier."})
                if p == ["notes", "supprimer-liste"]:
                    if google is not None:
                        google.verifier_suppression(chemin)
                    r = carnet.supprimer_liste(chemin)
                    if google is not None:
                        google.liste_supprimee(r["chemin"])
                    return self._json(200, {"ok": True, "reponse":
                                            f"Liste « {r['nom']} » supprimée (mise dans la corbeille).", **r})
                if p == ["notes", "renommer"]:
                    ancien = carnet.lire(chemin)["chemin"]
                    r = carnet.renommer_liste(chemin, corps.get("nom"), corps.get("groupe") or "")
                    if google is not None:
                        google.liste_renommee(ancien, r["chemin"], r["nom"])
                    return self._json(200, {"ok": True, "reponse": "Liste modifiée.", **r})
                if p == ["notes", "renommer-groupe"]:
                    r = carnet.renommer_groupe(str(corps.get("groupe") or ""), corps.get("nom"))
                    if google is not None:
                        google.groupe_renomme(str(corps.get("groupe") or ""), r["groupe"])
                    return self._json(200, {"ok": True, "reponse": f"Groupe « {r['groupe']} ».",
                                            **r})
            except RefusNote as e:
                return self._json(200, {"ok": False, "reponse": str(e)})
            except (TypeError, ValueError):
                return self._json(400, {"ok": False, "reponse": "Demande illisible."})
            except OSError:
                log.exception("Notes : fichier illisible ou impossible à écrire")
                return self._json(500, {"ok": False, "reponse":
                                        "Fichier des notes inaccessible, voir le journal de Nestor."})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _agenda(self, p: list[str], methode: str, corps: dict | None = None):
            if agenda is None:
                return self._json(503, {"ok": False, "reponse": "Agenda désactivé."})
            try:
                if methode == "GET" and p == ["agenda", "agendas"]:
                    from .agenda import COULEURS, COULEUR_TACHES, TACHES
                    return self._json(200, {"ok": True, "agendas": agenda.agendas(),
                                            "taches_masquees": TACHES in agenda.masques,
                                            "taches_couleur": agenda.couleur(TACHES),
                                            "taches_couleur_defaut": COULEUR_TACHES,
                                            "couleurs": [{"id": k, "nom": n, "hex": h}
                                                         for k, (n, h) in COULEURS.items()]})
                if methode == "GET" and p == ["agenda", "evenements"]:
                    q = parse_qs(urlparse(self.path).query)
                    debut = date.fromisoformat((q.get("debut") or [""])[0])
                    fin = date.fromisoformat((q.get("fin") or [""])[0])
                    if not debut < fin <= debut + timedelta(days=400):
                        raise ValueError("période")
                    # Les tâches à faire qui ont un rappel ces jours-là (comme Google Agenda).
                    taches = []
                    if carnet is not None:
                        d0, d1 = datetime.combine(debut, dtime(0)), datetime.combine(fin, dtime(0))
                        taches = [{"chemin": t["chemin"], "liste": t["nom"], "ligne": t["ligne"],
                                   "texte": t["texte"], "rappel": t["rappel"].strftime("%Y-%m-%dT%H:%M")}
                                  for t in carnet.rappels() if d0 <= t["rappel"] < d1]
                    return self._json(200, {"ok": True, "taches": taches, "evenements": [
                        e.en_dict() for e in agenda.evenements(debut, fin)]})
                if methode == "POST" and p in (["agenda", "ajouter"], ["agenda", "modifier"]):
                    debut, fin, journee = _quand_rdv(corps)
                    champs = dict(titre=corps.get("titre"), debut=debut, fin=fin, journee=journee,
                                  lieu=str(corps.get("lieu") or ""),
                                  description=str(corps.get("description") or ""),
                                  couleur=str(corps.get("couleur") or ""))
                    vers = str(corps.get("agenda") or "Principal")
                    if p[1] == "ajouter":
                        ev = agenda.ajouter(vers, repetition=str(corps.get("repetition") or ""), **champs)
                        fait = "ajouté"
                    else:
                        chemin = str(corps.get("chemin") or "")
                        ev, jeton = agenda.avec_annulation([chemin, vers], lambda: agenda.modifier(
                            chemin, int(corps.get("ligne")), str(corps.get("ancien_titre") or ""), vers,
                            repetition=str(corps["repetition"]) if "repetition" in corps
                            and corps["repetition"] is not None else None,
                            occurrence=_occurrence(corps),
                            portee=str(corps.get("portee") or "toutes"), **champs))
                        fait = "modifié"
                    quand = "toute la journée" if journee else f"à {ev.debut:%H:%M}"
                    return self._json(200, {"ok": True, "date": f"{ev.debut:%Y-%m-%d}", "reponse":
                                            f"« {ev.titre} » {fait} le {ev.debut:%d/%m} {quand}.",
                                            "annulation": jeton if p[1] == "modifier" else ""})
                if methode == "POST" and p == ["agenda", "regler"]:
                    masque = corps.get("masque")
                    couleur = corps.get("couleur")
                    agenda.regler(str(corps.get("chemin") or ""),
                                  masque=bool(masque) if masque is not None else None,
                                  couleur=str(couleur) if couleur is not None else None)
                    return self._json(200, {"ok": True})
                if methode == "POST" and p == ["agenda", "retablir"]:
                    ev = agenda.retablir(str(corps.get("chemin") or ""), int(corps.get("ligne")),
                                         str(corps.get("titre") or ""), str(corps.get("serie_titre") or ""),
                                         _occurrence(corps))
                    return self._json(200, {"ok": True, "reponse": f"« {ev.titre} » remis dans sa série."})
                if methode == "POST" and p == ["agenda", "supprimer"]:
                    portee = str(corps.get("portee") or "toutes")
                    chemin = str(corps.get("chemin") or "")
                    ev, jeton = agenda.avec_annulation([chemin], lambda: agenda.supprimer(
                        chemin, int(corps.get("ligne")), str(corps.get("titre") or ""),
                        _occurrence(corps), portee))
                    quoi = {"une": " (ce jour-là)", "suivantes": " (ce jour-là et les suivants)"}
                    return self._json(200, {"ok": True, "reponse": f"« {ev.titre} » supprimé"
                                            f"{quoi.get(portee, '') if ev.repetition else ''}.",
                                            "annulation": jeton})
                if methode == "POST" and p == ["agenda", "annuler"]:
                    agenda.annuler(str(corps.get("jeton") or ""))
                    return self._json(200, {"ok": True, "reponse": "Annulé : remis comme avant."})
            except RefusNote as e:
                return self._json(200, {"ok": False, "reponse": str(e)})
            except (TypeError, ValueError):
                return self._json(400, {"ok": False, "reponse": "Demande illisible."})
            except OSError:
                log.exception("Agenda : fichier illisible ou impossible à écrire")
                return self._json(500, {"ok": False, "reponse":
                                        "Fichier de l'agenda inaccessible, voir le journal de Nestor."})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _google(self, p: list[str], methode: str):
            if google is None:
                return self._json(503, {"ok": False, "reponse": "Google désactivé."})
            try:
                if methode == "GET" and p == ["google", "etat"]:
                    return self._json(200, {"ok": True, **google.resume()})
                if methode == "POST" and p == ["google", "connecter"]:
                    google.connecter()
                    return self._json(200, {"ok": True, "reponse":
                                            "Page de Google ouverte dans le navigateur : "
                                            "choisissez votre compte et autorisez Nestor."})
                if methode == "POST" and p == ["google", "synchroniser"]:
                    c = google.synchroniser()
                    return self._json(200, {"ok": True, **c, "reponse":
                                            f"Synchronisé : {c['vers_google']} vers Google, "
                                            f"{c['depuis_google']} depuis Google."})
                if methode == "POST" and p == ["google", "deconnecter"]:
                    google.deconnecter()
                    return self._json(200, {"ok": True, "reponse": "Nestor est déconnecté de Google."})
            except RefusNote as e:
                return self._json(200, {"ok": False, "reponse": str(e)})
            except Exception:
                log.exception("Google")
                return self._json(200, {"ok": False, "reponse": google.erreur or
                                        "Synchro Google impossible, voir le journal de Nestor."})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        def _chemin(self) -> list[str]:
            return [unquote(p) for p in urlparse(self.path).path.split("/") if p]

        def _corps(self) -> dict:
            taille = int(self.headers.get("Content-Length") or 0)
            if taille > TAILLE_MAX:
                raise ValueError("corps trop grand")
            if not taille:
                return {}
            donnees = json.loads(self.rfile.read(taille).decode("utf-8"))
            if not isinstance(donnees, dict):
                raise ValueError("objet JSON attendu")
            return donnees

        # -------------------------------------------------- GET
        def do_GET(self):
            if not self._hote_correct():
                return self._json(403, {"ok": False, "reponse": "Hôte refusé."})
            p = self._chemin()
            if p in ([], ["maison"]):
                return self._html(PAGE_MAISON.read_bytes())
            if p == ["reglages"]:
                return self._html(PAGE_REGLAGES.read_bytes())
            if p == ["notes"]:
                return self._html(PAGE_NOTES.read_bytes())
            if p == ["agenda"]:
                return self._html(PAGE_AGENDA.read_bytes())
            if p == ["favicon.ico"]:
                return self._icone()
            if p and p[0] == "agenda":
                return self._agenda(p, "GET")
            if p and p[0] == "notes":
                return self._notes_get(p)
            if p and p[0] == "reglages":
                return self._reglages_get(p)
            if p and p[0] == "google":
                return self._google(p, "GET")
            if p == ["sante"]:
                return self._json(200, {"ok": True, "version": __version__})
            if p == ["etat"]:
                return self._json(200, {"ok": True, **maison.etat_general()})
            if p == ["listes"]:
                return self._json(200, {"ok": True, **maison.listes()})
            if p and p[0] == "historique":
                return self._historique(p)
            if len(p) == 2 and p[0] == "appareils":
                a = maison.trouver(p[1])
                if a is None:
                    return self._json(404, {"ok": False, "reponse": "Appareil inconnu."})
                return self._json(200, {"ok": True, "etat": a.etat()})
            if len(p) == 2 and p[0] == "imprimantes":
                imp = maison.imprimantes.get(p[1])
                if imp is None:
                    return self._json(404, {"ok": False, "reponse": "Imprimante inconnue."})
                return self._json(200, {"ok": True, "etat": imp.etat()})
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

        # -------------------------------------------------- POST
        def _joindre(self):
            """POST /notes/joindre?chemin=…&ligne=…&texte=…&nom=… : le corps est le fichier."""
            taille = int(self.headers.get("Content-Length") or 0)
            if taille > PIECE_MAX:
                self.close_connection = True
                return self._json(413, {"ok": False, "reponse": "Fichier trop gros (100 Mo au plus)."})
            donnees = self.rfile.read(taille) if taille else b""
            if not self._hote_correct() or not self._origine_correcte():
                return self._json(403, {"ok": False, "reponse": "Hôte refusé."})
            if self.headers.get("X-Nestor") != "1":
                return self._json(403, {"ok": False, "reponse": "En-tête X-Nestor manquant."})
            if carnet is None:
                return self._json(503, {"ok": False, "reponse": "Notes désactivées."})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            try:
                r = carnet.joindre(q.get("chemin", ""), int(q.get("ligne", "-1")), q.get("texte", ""),
                                   q.get("nom", ""), donnees)
            except RefusNote as e:
                return self._json(200, {"ok": False, "reponse": str(e)})
            except ValueError:
                return self._json(400, {"ok": False, "reponse": "Demande illisible."})
            return self._json(200, {"ok": True, "reponse": f"« {r['nom']} » joint.", **r})

        def do_POST(self):
            if self._chemin() == ["notes", "joindre"]:
                return self._joindre()
            # Le corps est lu avant tout refus : sinon Windows coupe parfois la connexion
            # avant que le client ait lu la réponse.
            try:
                corps = self._corps()
                illisible = False
            except (ValueError, UnicodeDecodeError):
                corps, illisible = {}, True
            if not self._hote_correct() or not self._origine_correcte():
                return self._json(403, {"ok": False, "reponse": "Hôte refusé."})
            if "1" not in (self.headers.get("X-Nestor"), self.headers.get("X-Maison")):
                return self._json(403, {"ok": False, "reponse": "En-tête X-Nestor manquant."})
            if illisible:
                return self._json(400, {"ok": False, "reponse": "Demande illisible."})
            confirme = corps.get("confirme") is True
            p = self._chemin()
            if p == ["phrase"]:
                texte = str(corps.get("texte") or "")
                return self._json(200, assistant.phrase(texte, confirme).en_dict())
            if p == ["reponse"]:
                texte = str(corps.get("texte") or "")
                return self._json(200, assistant.repondre(texte).en_dict())
            if p == ["comprendre"]:
                texte = str(corps.get("texte") or "")
                return self._json(200, {"ok": True, **assistant.comprendre(texte)})
            if len(p) == 3 and p[0] == "appareils":
                if maison.trouver(p[1]) is None:
                    return self._json(404, {"ok": False, "reponse": "Appareil inconnu."})
                r = maison.executer(p[2], p[1], corps.get("valeur"), confirme)
                return self._json(200, r.en_dict())
            if p and p[0] == "reglages":
                return self._reglages_post(p, corps)
            if p and p[0] == "notes":
                if google is not None:
                    google.synchroniser_bientot()   # la copie Google suit sans attendre
                return self._notes_post(p, corps)
            if p and p[0] == "google":
                return self._google(p, "POST")
            if p and p[0] == "agenda":
                if google is not None:
                    google.synchroniser_bientot()
                return self._agenda(p, "POST", corps)
            if len(p) == 3 and p[0] == "imprimantes" and p[2] == "etat":
                return self._json(200, maison.executer("impression", p[1]).en_dict())
            return self._json(404, {"ok": False, "reponse": "Adresse inconnue."})

    serveur = ServeurMaison((hote, port), Gestionnaire)
    serveur.daemon_threads = True
    return serveur


class ServeurMaison(ThreadingHTTPServer):
    # Sous Windows, SO_REUSEADDR permettrait à un 2e Nestor d'écouter le même port :
    # on demande au contraire l'usage exclusif, pour qu'un 2e lancement échoue proprement.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
