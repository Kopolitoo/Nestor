"""L'assistant : comprend une phrase dite (Vocea) et la confie à la bonne partie de Nestor.

    « crée une liste appelée Cartons »        -> notes
    « ajoute du pain à la liste des courses »  -> notes
    « montre la liste des courses »            -> page des notes dans le navigateur
    « ajoute une tâche »                       -> questions : son nom, puis le rappel
    « partage la liste des courses (par mail) » -> WhatsApp (ou le courrier) s'ouvre, liste écrite
    « ajoute un rendez-vous chez le dentiste mardi à 10 h » -> agenda (questions si besoin)
    « qu'est-ce que j'ai demain ? », « quels sont les rendez-vous de la semaine ? »
                                               -> la réponse écrite, et la page de l'agenda
    « montre l'agenda (du mois prochain) »     -> page de l'agenda
    tout le reste                              -> domotique (« allume la lumière »…)

Questions de suivi : la réponse porte « question » et « attente: texte ». Vocea montre la
question ; la phrase suivante est envoyée à /reponse (pas tapée). Une seule question à la fois,
oubliée au bout de DUREE_QUESTION_S. « Annule » abandonne.

Le texte d'une note garde ce qui a été dicté (majuscules, ponctuation) : la phrase est découpée
mot par mot, chaque mot comparé sous sa forme simplifiée (sans accents ni ponctuation).
"""

from __future__ import annotations

import logging
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from types import SimpleNamespace
from datetime import date, datetime, time as heure, timedelta
from urllib.parse import quote

from . import dates, fenetres
from .agenda import AGENDA_PRINCIPAL, Agenda
from .maison import Maison, Resultat
from .notes import Carnet, RefusNote
from .phrases import MOT_CLE
from .texte import normaliser

log = logging.getLogger("nestor.assistant")

DUREE_QUESTION_S = 60
ADRESSE_NOTES = "http://127.0.0.1:8765/notes"
ADRESSE_AGENDA = "http://127.0.0.1:8765/agenda"
LISTE_TACHES = "Tâches"

_ANNULER = {"annule", "annuler", "annulez", "laisse tomber", "stop", "rien", "abandonne",
            "non merci", "oublie"}
_SANS_RAPPEL = {"non", "aucun", "pas de rappel", "sans rappel", "pas besoin", "jamais", "rien",
                "aucun rappel", "non merci", "pas de rappel merci"}

_CREER = ("cree", "creer", "creez", "fais", "faire", "ajoute", "ajouter", "nouvelle")
# Pas « mets » : « mets la lumière à 50 % » est de la domotique.
_AJOUTER = ("ajoute", "ajouter", "ajoutez", "note", "noter", "notez", "inscris", "rajoute",
            "rajouter")
_PARTAGER = ("partage", "partager", "partagez", "envoie", "envoyer", "envoyez", "transmets",
             "transmettre", "transmettez")
# « … par mail », « … sur WhatsApp » : le moyen, à la fin de la phrase.
_CANAUX = {("par", "whatsapp"): "whatsapp", ("sur", "whatsapp"): "whatsapp",
           ("par", "mail"): "email", ("par", "e", "mail"): "email", ("par", "email"): "email",
           ("par", "courriel"): "email", ("par", "message"): "whatsapp"}
_MONTRER = ("montre", "montrer", "montrez", "affiche", "afficher", "affichez", "ouvre", "ouvrir",
            "ouvrez", "voir", "lis", "lire")
_RDV = (("un", "rendez", "vous"), ("un", "nouveau", "rendez", "vous"), ("rendez", "vous"),
        ("un", "rdv"), ("rdv",), ("un", "evenement"), ("un", "nouvel", "evenement"))
_VERBES_RDV = _CREER + _AJOUTER + ("prends", "prendre", "programme", "programmer", "planifie",
                                   "planifier", "fixe", "fixer")
# « qu'est-ce que j'ai demain ? », « quels sont les rendez-vous de la semaine ? »
_PROGRAMME = (("qu", "est", "ce", "que", "j", "ai"), ("qu", "est", "ce", "qu", "il", "y", "a"),
              ("qu", "ai", "je"), ("j", "ai", "quoi"), ("quel", "est", "mon", "programme"),
              ("quel", "est", "le", "programme"), ("c", "est", "quoi", "mon", "programme"),
              ("quels", "sont", "mes", "rendez", "vous"), ("quels", "sont", "les", "rendez", "vous"),
              ("quels", "rendez", "vous"), ("liste", "les", "rendez", "vous"),
              ("liste", "mes", "rendez", "vous"), ("donne", "moi", "les", "rendez", "vous"),
              ("donne", "moi", "mes", "rendez", "vous"), ("mes", "rendez", "vous"),
              ("les", "rendez", "vous"), ("mon", "programme"), ("le", "programme"))
_AGENDA = (("l", "agenda"), ("mon", "agenda"), ("agenda",), ("le", "calendrier"),
           ("mon", "calendrier"), ("calendrier",), ("mes", "rendez", "vous"), ("les", "rendez", "vous"))
_TOUTE_LA_JOURNEE = {"toute la journee", "la journee", "journee entiere", "toute la journee entiere",
                     "pas d heure", "sans heure", "aucune heure", "jour entier"}
_JOURS_COURTS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
         "octobre", "novembre", "décembre"]

_NOMMEE = (("qui", "s", "appelle"), ("qui", "s", "appellera"), ("appelee",), ("appele",),
           ("nommee",), ("nomme",), ("intitulee",), ("intitule",))
# « … à la liste des courses », « … dans mes idées », « … aux courses »
_VERS = (("a", "la", "liste"), ("dans", "la", "liste"), ("sur", "la", "liste"), ("a", "ma", "liste"),
         ("dans", "ma", "liste"), ("sur", "ma", "liste"), ("aux",), ("au",), ("a",), ("dans",),
         ("sur",), ("pour",))


@dataclass
class _Mots:
    """La phrase mot par mot : la forme dite (gardée pour le texte) et la forme comparable."""
    dits: list[str]
    simples: list[str]

    @classmethod
    def de(cls, texte: str) -> "_Mots":
        dits, simples = [], []
        for mot in str(texte).split():
            s = normaliser(mot)
            if s:
                dits.append(mot)
                simples.append(s)
        return cls(dits, simples)

    def texte(self, debut: int = 0, fin: int | None = None) -> str:
        t = " ".join(self.dits[debut:fin]).strip(" ,;:.!?…\"'«»")
        return t

    def commence(self, mots: tuple[str, ...], a: int = 0) -> bool:
        # « l'imprimante » donne « l imprimante » : un mot dit peut valoir deux mots simples.
        simples = " ".join(self.simples[a:]).split()
        return tuple(simples[:len(mots)]) == mots

    def avance(self, mots: tuple[str, ...], a: int) -> int:
        """L'indice du mot dit qui suit `mots` (lus à partir de `a`)."""
        n, i = 0, a
        while i < len(self.simples) and n < len(mots):
            n += len(self.simples[i].split())
            i += 1
        return i


@dataclass
class _Question:
    etape: str                     # "nom_liste", "texte_note", "liste_note", "nom_tache", "rappel"
    donnees: dict = field(default_factory=dict)
    jusqua: float = 0.0


def _question(texte: str) -> Resultat:
    return Resultat(True, texte, details={"question": texte, "attente": "texte"})


class Assistant:
    def __init__(self, maison: Maison, carnet: Carnet | None, ouvrir=webbrowser.open,
                 agenda: Agenda | None = None, ouvrir_fichier=None) -> None:
        self.maison = maison
        self.carnet = carnet
        self.agenda = agenda
        self.ouvrir = ouvrir
        # Un fichier (pièce jointe) : ouvert puis mis devant (Nestor tourne en fond). Avec un
        # `ouvrir` donné (essais), c'est lui qui sert.
        self.ouvrir_fichier = ouvrir_fichier or (
            fenetres.ouvrir_devant if ouvrir is webbrowser.open else ouvrir)
        self._question: _Question | None = None
        self._verrou = threading.Lock()

    # ------------------------------------------------------------ entrées
    def phrase(self, texte: str, confirme: bool = False) -> Resultat:
        m = _Mots.de(texte)
        if m.simples and m.simples[0] == MOT_CLE:
            m = _Mots(m.dits[1:], m.simples[1:])
        if self.agenda is not None and m.simples:
            try:
                r = self._agenda(m)
            except RefusNote as e:
                return Resultat(False, str(e))
            if r is not None:
                return r
        if self.carnet is not None and m.simples:
            try:
                r = self._notes(m)
            except RefusNote as e:
                return Resultat(False, str(e))
            if r is not None:
                return r
        return self.maison.phrase(texte, confirme)

    def repondre(self, texte: str) -> Resultat:
        """La réponse à la question posée (la phrase dite juste après)."""
        with self._verrou:
            q, self._question = self._question, None
        if q is None or time.time() > q.jusqua:
            return Resultat(False, "Aucune question en attente.")
        simple = normaliser(texte)
        if simple in _ANNULER:
            return Resultat(True, "Annulé.")
        try:
            return self._suite(q, texte, simple)
        except RefusNote as e:
            return Resultat(False, str(e))

    def comprendre(self, texte: str) -> dict:
        m = _Mots.de(texte)
        if m.simples and m.simples[0] == MOT_CLE:
            m = _Mots(m.dits[1:], m.simples[1:])
        if self.agenda is not None and self._intention_agenda(m) is not None:
            return {"compris": True, "intention": {"action": self._intention_agenda(m)[0]}}
        if self.carnet is not None and self._intention_notes(m) is not None:
            return {"compris": True, "intention": {"action": self._intention_notes(m)}}
        return self.maison.comprendre(texte)

    # ------------------------------------------------------------ notes
    def _demander(self, etape: str, texte: str, **donnees) -> Resultat:
        with self._verrou:
            self._question = _Question(etape, donnees, time.time() + DUREE_QUESTION_S)
        return _question(texte)

    def _intention_notes(self, m: _Mots) -> str | None:
        s = m.simples
        if not s:
            return None
        if s[0] in _CREER and (m.commence(("une", "liste"), 1) or m.commence(("une", "nouvelle", "liste"), 1)
                               or m.commence(("liste",), 1)):
            return "creer_liste"
        if s[0] in _CREER + _AJOUTER and (m.commence(("une", "tache"), 1)
                                          or m.commence(("une", "nouvelle", "tache"), 1)
                                          or m.commence(("tache",), 1)):
            return "tache"
        if s[0] in _AJOUTER:
            return "ajouter"
        if s[0] in _PARTAGER and self._liste_et_canal(m)[0]:
            return "partager"
        if s[0] in _MONTRER and (self._liste_de(" ".join(s[1:])) or _parle_de_notes(s[1:])):
            return "montrer"
        return None

    def _notes(self, m: _Mots) -> Resultat | None:
        intention = self._intention_notes(m)
        if intention == "creer_liste":
            i = 1
            for debut in (("une", "nouvelle", "liste"), ("une", "liste"), ("liste",)):
                if m.commence(debut, 1):
                    i = m.avance(debut, 1)
                    break
            for nommee in _NOMMEE:
                if m.commence(nommee, i):
                    i = m.avance(nommee, i)
                    break
            nom, groupe = _nom_et_groupe(m, i)
            if not nom:
                return self._demander("nom_liste", "Comment voulez-vous appeler la nouvelle liste ?")
            return self._creer_liste(nom, groupe)
        if intention == "tache":
            for debut in (("une", "nouvelle", "tache"), ("une", "tache"), ("tache",)):
                if m.commence(debut, 1):
                    i = m.avance(debut, 1)
                    break
            return self._nom_de_tache(m.texte(i))
        if intention == "ajouter":
            note, chemin = self._note_et_liste(m)
            if not chemin and self.maison.comprendre(" ".join(m.dits)).get("compris"):
                return None          # une phrase de domotique, pas une note
            if not note:
                return self._demander("texte_note", "Que voulez-vous ajouter ?",
                                      chemin=chemin)
            if not chemin:
                return self._demander("liste_note", f"« {note} » : dans quelle liste ?", note=note)
            return self._ajouter(chemin, note)
        if intention == "partager":
            chemin, canal = self._liste_et_canal(m)
            return self.partager(chemin, canal)
        if intention == "montrer":
            chemin = self._liste_de(" ".join(m.simples[1:]))
            adresse = ADRESSE_NOTES + ("#" + quote(chemin, safe="") if chemin else "")
            self.ouvrir(adresse)
            nom = chemin.rpartition("/")[2] if chemin else "les notes"
            return Resultat(True, f"J'ouvre {nom}." if chemin else "J'ouvre les notes.",
                            details={"ouvrir": adresse})
        return None

    def _liste_et_canal(self, m: _Mots) -> tuple[str | None, str]:
        """« partage la liste des courses à Marie par mail » -> (« Courses », « email ») : la
        liste est le plus long début qui est le nom d'une liste (« à Marie » est ignoré :
        on choisit le contact dans WhatsApp)."""
        mots = m.simples[1:]
        canal = "whatsapp"
        for fin, c in _CANAUX.items():
            if tuple(mots[-len(fin):]) == fin:
                mots, canal = mots[:-len(fin)], c
                break
        for n in range(len(mots), 0, -1):
            chemin = self._liste_de(" ".join(mots[:n]))
            if chemin:
                return chemin, canal
        return None, canal

    def partager(self, chemin: str, canal: str = "whatsapp", avec_faits: bool = False) -> Resultat:
        """Ouvre WhatsApp (ou un nouveau courrier) avec la liste écrite : on choisit le contact."""
        p = self.carnet.texte_partage(chemin, avec_faits)
        if canal == "email":
            adresse = ("mailto:?subject=" + quote(p["nom"]) + "&body="
                       + quote(p["texte"].replace("\n", "\r\n")))
            reponse = f"Le courrier s'ouvre avec la liste « {p['nom']} »."
        elif canal == "whatsapp":
            adresse = "whatsapp://send?text=" + quote(p["texte"])
            reponse = f"WhatsApp s'ouvre avec la liste « {p['nom']} » : choisissez le contact."
        else:
            raise RefusNote("Moyen de partage inconnu.")
        self.ouvrir(adresse)
        log.info("Partage de %s (%s, %d éléments)", p["chemin"], canal, p["nombre"])
        return Resultat(True, reponse, details={"ouvrir": adresse, "chemin": p["chemin"]})

    def _liste_de(self, simple: str) -> str | None:
        return self.carnet.trouver_liste(simple) if simple.strip() else None

    def _note_et_liste(self, m: _Mots) -> tuple[str, str | None]:
        """« ajoute du pain à la liste des courses » -> (« du pain », « Courses »). On cherche,
        de la fin vers le début, un « à / dans / aux … » suivi du nom d'une liste."""
        for i in range(len(m.simples) - 1, 0, -1):
            for vers in _VERS:
                if m.commence(vers, i):
                    j = m.avance(vers, i)
                    chemin = self._liste_de(" ".join(m.simples[j:]))
                    if chemin:
                        return m.texte(1, i), chemin
        # « note pour Vocea : le micro coupe » : la liste juste après le verbe.
        for vers in _VERS:
            if m.commence(vers, 1):
                j = m.avance(vers, 1)
                for k in (3, 2, 1):
                    if j + k < len(m.simples):
                        chemin = self._liste_de(" ".join(m.simples[j:j + k]))
                        if chemin:
                            return m.texte(j + k), chemin
        return m.texte(1), None

    def _creer_liste(self, nom: str, groupe: str = "") -> Resultat:
        r = self.carnet.creer_liste(nom, groupe)
        dans = f" dans {r['chemin'].rpartition('/')[0]}" if "/" in r["chemin"] else ""
        return Resultat(True, f"Liste « {r['nom']} » créée{dans}.", details={"chemin": r["chemin"]})

    def _ajouter(self, chemin: str, note: str) -> Resultat:
        r = self.carnet.ajouter(chemin, note)
        return Resultat(True, f"« {r['texte']} » ajouté à {r['nom']}.",
                        details={"chemin": r["chemin"]})

    def _suite(self, q: _Question, texte: str, simple: str) -> Resultat:
        m = _Mots.de(texte)
        if q.etape == "nom_liste":
            nom, groupe = _nom_et_groupe(m, 0)
            return self._creer_liste(nom, groupe)
        if q.etape == "texte_note":
            note = m.texte()
            chemin = q.donnees.get("chemin")
            if not chemin:
                return self._demander("liste_note", f"« {note} » : dans quelle liste ?", note=note)
            return self._ajouter(chemin, note)
        if q.etape == "liste_note":
            chemin = self._liste_de(simple)
            if not chemin:
                with self._verrou:     # on redemande : un nom mal entendu n'annule pas tout
                    self._question = _Question("liste_note", q.donnees, time.time() + DUREE_QUESTION_S)
                return Resultat(False, f"Je ne trouve pas la liste « {m.texte()} ». Dans quelle liste ?",
                                details={"question": "Dans quelle liste ?", "attente": "texte"})
            return self._ajouter(chemin, q.donnees["note"])
        if q.etape == "rdv_nom":
            if q.donnees.get("quand"):          # le jour était déjà dit
                return self._rendez_vous(m.texte(), datetime.fromisoformat(q.donnees["quand"]),
                                         q.donnees["heure_dite"])
            return self._rendez_vous(*dates.extraire_detail(m.texte()))
        if q.etape == "rdv_quand":
            quand, heure_dite = dates.analyser(texte)
            if quand is None:
                return self._redemander(q, "Je n'ai pas compris la date. Quand ? "
                                        "Par exemple « mardi à 10 heures ».")
            return self._rendez_vous(q.donnees["nom"], quand, heure_dite)
        if q.etape == "rdv_heure":
            jour = datetime.fromisoformat(q.donnees["jour"])
            if simple in _TOUTE_LA_JOURNEE:
                return self._rendez_vous(q.donnees["nom"], jour, False, journee=True)
            quand, heure_dite = dates.analyser(texte, jour.replace(hour=0))
            if quand is None or not heure_dite:
                return self._redemander(q, "Je n'ai pas compris l'heure. À quelle heure ? "
                                        "Ou dites « toute la journée ».")
            return self._rendez_vous(q.donnees["nom"], datetime.combine(jour.date(), quand.time()),
                                     True)
        if q.etape == "nom_tache":
            return self._nom_de_tache(m.texte())
        if q.etape == "rappel":
            if simple in _SANS_RAPPEL:
                return self._tache(q.donnees["nom"], None)
            quand = dates.comprendre(texte)
            if quand is not None:
                return self._tache(q.donnees["nom"], quand)
            if not q.donnees.get("redemande"):
                # Une date mal comprise : on redemande une fois, avec un exemple.
                return self._demander("rappel", "Je n'ai pas compris la date. Quand voulez-vous "
                                      "le rappel ? Par exemple « demain à 10 heures ».",
                                      nom=q.donnees["nom"], redemande=True)
            r = self._tache(q.donnees["nom"], None)
            r.reponse = f"Date non comprise : {r.reponse[:-1]}, sans rappel."
            return r
        return Resultat(False, "Question inconnue.")

    def _redemander(self, q: _Question, texte: str) -> Resultat:
        if q.donnees.get("redemande"):
            return Resultat(False, "Rendez-vous non ajouté : je n'ai pas compris.")
        return self._demander(q.etape, texte, **q.donnees, redemande=True)

    # ------------------------------------------------------------ agenda
    def _intention_agenda(self, m: _Mots) -> tuple[str, int] | None:
        """-> (intention, indice du mot qui suit) : « rendez_vous », « programme », « agenda »."""
        s = m.simples
        if s[0] in _VERBES_RDV:
            for rdv in _RDV:
                if m.commence(rdv, 1):
                    return "rendez_vous", m.avance(rdv, 1)
        for debut in _PROGRAMME:
            if m.commence(debut):
                return "programme", m.avance(debut, 0)
        if s[0] in _MONTRER:
            for a in (("moi",) + x for x in _AGENDA):
                if m.commence(a, 1):
                    return "agenda", m.avance(a, 1)
            for a in _AGENDA:
                if m.commence(a, 1):
                    return "agenda", m.avance(a, 1)
        return None

    def _agenda(self, m: _Mots) -> Resultat | None:
        trouve = self._intention_agenda(m)
        if trouve is None:
            return None
        intention, i = trouve
        if intention == "rendez_vous":
            nom, quand, heure_dite = dates.extraire_detail(m.texte(i), debut=0)
            return self._rendez_vous(nom, quand, heure_dite)
        if intention == "programme":
            return self._programme(" ".join(m.simples[i:]))
        # montrer l'agenda (« du mois prochain », « de la semaine prochaine », « de mardi »)
        jour = _periode(" ".join(m.simples[i:]))[0] if i < len(m.simples) else None
        adresse = ADRESSE_AGENDA + (f"#{jour:%Y-%m-%d}" if jour else "")
        self.ouvrir(adresse)
        return Resultat(True, "J'ouvre l'agenda.", details={"ouvrir": adresse})

    def _rendez_vous(self, nom: str, quand: datetime | None = None, heure_dite: bool = False,
                     journee: bool = False) -> Resultat:
        nom = nom.strip(" ,;:.!?…")
        if not nom:
            if quand is not None:
                return self._demander("rdv_nom", "Quel rendez-vous ?", quand=quand.isoformat(),
                                      heure_dite=heure_dite)
            return self._demander("rdv_nom", "Quel rendez-vous voulez-vous ajouter ?")
        if quand is None:
            return self._demander("rdv_quand", f"« {nom} » : quel jour et à quelle heure ?", nom=nom)
        if not heure_dite and not journee:
            return self._demander("rdv_heure", f"« {nom} » {_jour_dit(quand.date())} : à quelle "
                                  "heure ? Ou dites « toute la journée ».", nom=nom,
                                  jour=quand.isoformat())
        chemin = self._agenda_par_defaut()
        ev = self.agenda.ajouter(chemin, nom, quand, journee=journee)
        quand_dit = _jour_dit(ev.debut.date()) + ("" if journee else f" à {_heure_dite(ev.debut)}")
        return Resultat(True, f"Rendez-vous « {ev.titre} » ajouté {quand_dit}.",
                        details={"agenda": chemin, "debut": ev.debut.isoformat()})

    def _agenda_par_defaut(self) -> str:
        agendas = [a["chemin"] for a in self.agenda.agendas() if not a["lecture_seule"]]
        if AGENDA_PRINCIPAL in agendas:
            return AGENDA_PRINCIPAL
        if agendas:
            return agendas[0]
        return self.agenda.creer(AGENDA_PRINCIPAL)

    def _programme(self, reste: str) -> Resultat:
        debut, nb_jours, dit = _periode(reste)
        if debut is None:
            return Resultat(False, "Je n'ai pas compris quel jour.")
        evenements = self.agenda.evenements(debut, debut + timedelta(days=nb_jours))
        # Les tâches à faire dont le rappel tombe ces jours-là, mêlées aux rendez-vous.
        if self.carnet is not None:
            d0 = datetime.combine(debut, heure(0))
            d1 = d0 + timedelta(days=nb_jours)
            evenements = sorted(evenements + [
                SimpleNamespace(titre=f"tâche « {t['texte'].split(chr(10))[0]} »",
                                debut=t["rappel"], fin=t["rappel"], journee=False)
                for t in self.carnet.rappels() if d0 <= t["rappel"] < d1],
                key=lambda e: (e.debut, not e.journee))
        adresse = f"{ADRESSE_AGENDA}#{debut:%Y-%m-%d}"
        self.ouvrir(adresse)
        if not evenements:
            return Resultat(True, f"Rien de prévu {dit}.", details={"ouvrir": adresse})
        if nb_jours == 1:
            texte = f"{dit[0].upper()}{dit[1:]} : " + " ; ".join(_court(e, debut) for e in evenements)
        else:
            par_jour = []
            for k in range(nb_jours):
                jour = debut + timedelta(days=k)
                ceux = [e for e in evenements
                        if e.debut.date() <= jour and (e.fin.date() > jour or e.debut.date() == jour)]
                if ceux:
                    par_jour.append(f"{_JOURS_COURTS[jour.weekday()]} {jour.day} : "
                                    + ", ".join(_court(e, jour) for e in ceux))
            texte = f"{dit[0].upper()}{dit[1:]} : " + " ; ".join(par_jour)
        return Resultat(True, texte + ".", details={"ouvrir": adresse, "nombre": len(evenements)})

    def _nom_de_tache(self, nom: str) -> Resultat:
        """« appeler le déménageur demain à 10 heures » : le rappel est déjà dit."""
        if not nom:
            return self._demander("nom_tache", "Comment voulez-vous appeler la tâche ?")
        nom_seul, quand = dates.extraire(nom)
        if quand is not None and nom_seul:
            return self._tache(nom_seul, quand)
        return self._demander("rappel", f"« {nom} » : quand voulez-vous un rappel ?", nom=nom)

    def _tache(self, nom: str, rappel: datetime | None) -> Resultat:
        """Les tâches vont dans la liste « Tâches » (créée au besoin) ; le rappel sonne sur ce
        PC (voir rappels.py)."""
        voulue = self.carnet.liste_taches()     # « Tâches », ou son nouveau nom
        chemin = voulue if voulue in {x["chemin"] for x in self.carnet.listes()} \
            else self.carnet.trouver_liste(LISTE_TACHES)
        if chemin is None:
            chemin = self.carnet.creer_liste(LISTE_TACHES)["chemin"]
        self.carnet.ajouter(chemin, nom, rappel=rappel)
        if rappel is not None:
            return Resultat(True, f"Tâche « {nom} » ajoutée, rappel {dates.dire(rappel)}.",
                            details={"chemin": chemin})
        return Resultat(True, f"Tâche « {nom} » ajoutée.", details={"chemin": chemin})


def _nom_et_groupe(m: _Mots, i: int) -> tuple[str, str]:
    """« Cartons dans le groupe Déménagement » -> (« Cartons », « Déménagement »)."""
    for j in range(len(m.simples) - 1, i, -1):
        for dans in (("dans", "le", "groupe"), ("dans", "la", "categorie"), ("dans", "les"),
                     ("dans", "le", "projet"), ("dans",)):
            if m.commence(dans, j):
                k = m.avance(dans, j)
                if k < len(m.simples) and dans != ("dans",):
                    return m.texte(i, j), m.texte(k)
    return m.texte(i), ""


def _parle_de_notes(simples: list[str]) -> bool:
    return " ".join(simples) in ("les notes", "mes notes", "notes", "les listes", "mes listes",
                                 "moi les notes", "moi mes listes", "moi les listes")


# ---------------------------------------------------------------- agenda : jours dits
def _jour_dit(jour: date) -> str:
    """« aujourd'hui », « demain (lundi 7 décembre) », « mardi 8 décembre »."""
    auj = date.today()
    nom = f"{_JOURS_COURTS[jour.weekday()]} {jour.day} {_MOIS[jour.month - 1]}"
    if jour.year != auj.year:
        nom += f" {jour.year}"
    if jour == auj:
        return "aujourd'hui"
    if jour == auj + timedelta(days=1):
        return f"demain ({nom})"
    return nom


def _heure_dite(d: datetime) -> str:
    return f"{d.hour} h" + (f" {d.minute:02d}" if d.minute else "")


def _court(e, jour: date) -> str:
    if e.journee or (e.debut.date() < jour):
        return e.titre
    return f"{_heure_dite(e.debut)} {e.titre}"


def _periode(reste: str) -> tuple[date | None, int, str]:
    """« demain » -> (demain, 1 jour, « demain (lundi 7 décembre) ») ; « de la semaine » -> les
    7 prochains jours ; « de la semaine prochaine » -> lundi prochain + 7 jours ; « du mois
    prochain » -> le 1er du mois prochain (pour montrer l'agenda)."""
    t = " ".join(reste.split())
    for debut in ("de prevu ", "comme rendez vous ", "de rendez vous ", "au programme ", "pour ",
                  "de ", "du ", "d ", "ce ", "cette ", "prevus ", "prevu "):
        if t.startswith(debut):
            t = t[len(debut):]
    t = t.removesuffix(" de prevu").removesuffix(" au programme")
    auj = date.today()
    if t in ("", "aujourd hui", "ajourd hui", "jour", "aujourd hui de prevu"):
        return auj, 1, "aujourd'hui"
    if "semaine" in t:
        if "prochaine" in t:
            lundi = auj + timedelta(days=7 - auj.weekday())
            return lundi, 7, "la semaine prochaine"
        return auj, 7, "les 7 prochains jours"
    if "mois" in t and "prochain" in t:
        premier = (auj.replace(day=1) + timedelta(days=32)).replace(day=1)
        return premier, 1, "le mois prochain"
    if t in ("mois", "la mois", "le mois"):
        return auj, 1, "ce mois"
    if t in ("week end", "le week end", "weekend"):
        samedi = auj + timedelta(days=(5 - auj.weekday()) % 7)
        return samedi, 2, "ce week-end"
    quand = dates.comprendre(t)
    if quand is None:
        return None, 1, ""
    return quand.date(), 1, _jour_dit(quand.date())
