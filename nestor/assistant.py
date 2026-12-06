"""L'assistant : comprend une phrase dite (Vocea) et la confie à la bonne partie de Nestor.

    « crée une liste appelée Cartons »        -> notes
    « ajoute du pain à la liste des courses »  -> notes
    « montre la liste des courses »            -> page des notes dans le navigateur
    « ajoute une tâche »                       -> questions : son nom, puis le rappel
    « partage la liste des courses (par mail) » -> WhatsApp (ou le courrier) s'ouvre, liste écrite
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
from datetime import datetime
from urllib.parse import quote

from . import dates
from .maison import Maison, Resultat
from .notes import Carnet, RefusNote
from .phrases import MOT_CLE
from .texte import normaliser

log = logging.getLogger("nestor.assistant")

DUREE_QUESTION_S = 60
ADRESSE_NOTES = "http://127.0.0.1:8765/notes"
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
    def __init__(self, maison: Maison, carnet: Carnet | None, ouvrir=webbrowser.open) -> None:
        self.maison = maison
        self.carnet = carnet
        self.ouvrir = ouvrir
        self._question: _Question | None = None
        self._verrou = threading.Lock()

    # ------------------------------------------------------------ entrées
    def phrase(self, texte: str, confirme: bool = False) -> Resultat:
        m = _Mots.de(texte)
        if m.simples and m.simples[0] == MOT_CLE:
            m = _Mots(m.dits[1:], m.simples[1:])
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
        chemin = self.carnet.trouver_liste(LISTE_TACHES)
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
