"""L'agenda : les rendez-vous, dans de simples fichiers Markdown du dossier de l'utilisateur.

    Documents\\Nestor\\Agenda\\Principal.md          (un fichier par agenda)

Un rendez-vous par ligne, rangés par date ; la suite (lieu, description) sur les lignes
suivantes, décalées de deux espaces :

    - 2026-12-08 10:00-11:00 Dentiste
      Lieu : 12 rue des Lilas
      Couleur : Tomate                                 (facultatif : les 11 couleurs de Google)
    - 2026-12-25 Noël                                  (toute la journée)
    - 2026-12-24..2026-12-26 Vacances                  (plusieurs jours entiers)
    - 2026-12-31 22:00..2027-01-01 02:00 Réveillon     (à cheval sur deux jours)
    - 2026-01-13 08:00-09:00 Kiné                      (répété : voir repetition.py)
      Répétition : FREQ=WEEKLY;BYDAY=TU
      Sauf : 2026-12-22 08:00                          (occurrences retirées)
    - 2026-11-24 21:00-22:00 Kiné <!--gc:abc_20261124T190000Z-->
      Remplace : 2026-11-24 20:00                      (occurrence modifiée dans Google)

Un rendez-vous copié dans Google Agenda garde son identifiant en commentaire
(`<!--gc:…-->`), invisible dans tout lecteur Markdown. Le fichier est récrit trié par
Nestor : le texte placé avant le premier rendez-vous (titre…) est gardé.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import repetition as rep
from .notes import Carnet, RefusNote, _nettoyer_nom, dossier_documents

log = logging.getLogger("nestor.agenda")

EXTENSION = ".md"
AGENDA_PRINCIPAL = "Principal"
DUREE_PAR_DEFAUT = timedelta(hours=1)
_PREMIERE = re.compile(
    r"^- (\d{4}-\d{2}-\d{2})(?: (\d{1,2}:\d{2}))?"
    r"(?:-(\d{1,2}:\d{2})|\.\.(\d{4}-\d{2}-\d{2})(?: (\d{1,2}:\d{2}))?)?"
    r" +(.*?)\s*$")
_ID = re.compile(r"\s*<!--gc:([A-Za-z0-9_@.-]+)-->\s*$")
_SUITE = re.compile(r"^(?: {2,}|\t)(\S.*)$")
_LIEU = "Lieu : "
_COULEUR = "Couleur : "
_REPETITION = "Répétition : "
_SAUF = "Sauf : "
_REMPLACE = "Remplace : "
# Les 11 couleurs d'un rendez-vous dans Google Agenda (colorId 1 à 11), avec leur nom.
COULEURS = {"1": ("Lavande", "#7986cb"), "2": ("Sauge", "#33b679"), "3": ("Raisin", "#8e24aa"),
            "4": ("Flamant", "#e67c73"), "5": ("Banane", "#f6bf26"), "6": ("Mandarine", "#f4511e"),
            "7": ("Paon", "#039be5"), "8": ("Graphite", "#616161"), "9": ("Myrtille", "#3f51b5"),
            "10": ("Basilic", "#0b8043"), "11": ("Tomate", "#d50000")}
_COULEUR_PAR_NOM = {nom.casefold(): cle for cle, (nom, _) in COULEURS.items()}
FICHIER_REGLAGES = ".reglages.json"     # agendas masqués, couleurs choisies
TACHES = ":taches"                      # les tâches dans la page (pas un vrai agenda)
COULEUR_TACHES = "#ff1a1a"              # rouge vif, par défaut


@dataclass
class Evenement:
    titre: str
    debut: datetime
    fin: datetime                   # exclue ; journée entière : minuit du lendemain du dernier jour
    journee: bool = False
    lieu: str = ""
    description: str = ""
    gid: str | None = None
    couleur: str = ""               # « 1 » à « 11 » (COULEURS) ; « » : celle de l'agenda
    chemin: str = ""                # l'agenda (nom du fichier)
    ligne: int = -1
    derniere: int = -1
    repetition: str = ""            # règle (repetition.py) ; « » : une seule fois
    sauf: tuple[datetime, ...] = () # occurrences retirées de la série
    remplace: datetime | None = None  # occurrence d'une série Google que celui-ci remplace
    occurrence: datetime | None = None  # (déroulé) début prévu de cette occurrence

    def occurrences(self, jusqua: datetime) -> list[datetime]:
        """Débuts des occurrences avant `jusqua` (sans les retirées) ; une seule si pas répété."""
        if not self.repetition:
            return [self.debut] if self.debut < jusqua else []
        regle = rep.lire_ou_rien(self.repetition)
        if regle is None:                       # règle non gérée : la première seulement
            return [self.debut] if self.debut < jusqua else []
        out = []
        for d in regle.occurrences(self.debut):
            if d >= jusqua:
                break
            if d not in self.sauf:
                out.append(d)
        return out

    def lignes(self) -> list[str]:
        d = self.debut
        if self.journee:
            dernier = (self.fin - timedelta(days=1)).date()
            quand = d.strftime("%Y-%m-%d") + (f"..{dernier:%Y-%m-%d}" if dernier > d.date() else "")
        elif self.fin.date() == d.date():
            quand = f"{d:%Y-%m-%d %H:%M}-{self.fin:%H:%M}"
        else:
            quand = f"{d:%Y-%m-%d %H:%M}..{self.fin:%Y-%m-%d %H:%M}"
        premiere = f"- {quand} {self.titre}" + (f" <!--gc:{self.gid}-->" if self.gid else "")
        suite = ([_LIEU + self.lieu] if self.lieu else []) + \
            ([_COULEUR + COULEURS[self.couleur][0]] if self.couleur in COULEURS else []) + \
            ([_REPETITION + self.repetition] if self.repetition else []) + \
            ([_SAUF + ", ".join(_quand(d, self.journee) for d in sorted(self.sauf))] if self.sauf else []) + \
            ([_REMPLACE + _quand(self.remplace, self.journee)] if self.remplace else []) + \
            [l for l in self.description.split("\n") if l.strip()]
        return [premiere] + [f"  {l}" for l in suite]

    def en_dict(self) -> dict:
        return {"chemin": self.chemin, "agenda": self.chemin.rpartition("/")[2],
                "ligne": self.ligne, "titre": self.titre, "lieu": self.lieu,
                "description": self.description, "journee": self.journee,
                "couleur": COULEURS[self.couleur][1] if self.couleur in COULEURS else "",
                "couleur_id": self.couleur,
                "repetition": self.repetition,
                "repetition_texte": rep.decrire(self.repetition, self.debut, self.journee),
                "occurrence": self.occurrence.strftime("%Y-%m-%dT%H:%M") if self.occurrence else "",
                "remplace": bool(self.remplace),
                "debut": self.debut.strftime("%Y-%m-%dT%H:%M"),
                "fin": self.fin.strftime("%Y-%m-%dT%H:%M")}


def _lire_evenements(lignes: list[str], chemin: str) -> tuple[list[str], list[Evenement]]:
    """-> (lignes d'en-tête et autres lignes gardées, rendez-vous)."""
    entete, evenements = [], []
    i = 0
    while i < len(lignes):
        m = _PREMIERE.match(lignes[i])
        ev = _evenement(m, chemin, i) if m else None
        if ev is None:
            if not evenements or lignes[i].strip():
                entete.append(lignes[i])
            i += 1
            continue
        suite = []
        j = i + 1
        while j < len(lignes) and (s := _SUITE.match(lignes[j])):
            suite.append(s.group(1).strip())
            j += 1
        while suite:                            # Lieu, Couleur, Répétition, Sauf, Remplace
            s = suite[0]
            v = s.partition(" : ")[2].strip()
            if s.startswith(_LIEU) and not ev.lieu:
                ev.lieu = v
            elif s.startswith(_COULEUR) and v.casefold() in _COULEUR_PAR_NOM and not ev.couleur:
                ev.couleur = _COULEUR_PAR_NOM[v.casefold()]
            elif s.startswith(_REPETITION) and v and not ev.repetition:
                ev.repetition = rep.normaliser(v)
            elif s.startswith(_SAUF) and not ev.sauf and \
                    all(_lire_quand(x) for x in v.split(",")):
                ev.sauf = tuple(sorted(_lire_quand(x) for x in v.split(",")))
            elif s.startswith(_REMPLACE) and _lire_quand(v) and not ev.remplace:
                ev.remplace = _lire_quand(v)
            else:
                break
            suite.pop(0)
        ev.description = "\n".join(suite)
        ev.derniere = j - 1
        evenements.append(ev)
        i = j
    return entete, evenements


def _evenement(m, chemin: str, ligne: int) -> Evenement | None:
    jour, h1, h2, jour2, h3, titre = m.groups()
    gid = None
    i = _ID.search(titre)
    if i:
        gid, titre = i.group(1), titre[:i.start()].rstrip()
    if not titre:
        return None
    try:
        d = datetime.strptime(jour, "%Y-%m-%d")
        if h1:
            debut = datetime.combine(d.date(), _heure(h1))
            if h2:
                fin = datetime.combine(d.date(), _heure(h2))
            elif jour2:
                fin = datetime.combine(datetime.strptime(jour2, "%Y-%m-%d").date(),
                                       _heure(h3) if h3 else time(0))
            else:
                fin = debut + DUREE_PAR_DEFAUT
            journee = False
        else:
            if h2 or h3:
                return None
            debut = d
            dernier = datetime.strptime(jour2, "%Y-%m-%d") if jour2 else d
            fin = dernier + timedelta(days=1)
            journee = True
    except ValueError:
        return None
    if fin < debut:
        fin = debut
    return Evenement(titre, debut, fin, journee, gid=gid, chemin=chemin, ligne=ligne,
                     derniere=ligne)


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _quand(d: datetime, journee: bool) -> str:
    return f"{d:%Y-%m-%d}" if journee and d.time() == time(0) else f"{d:%Y-%m-%d %H:%M}"


def deroules(evenements: list[Evenement], jusqua: datetime) -> list[Evenement]:
    """Les rendez-vous, chaque série déroulée en ses occurrences (avant `jusqua`), sans
    celles retirées ni celles remplacées par une occurrence modifiée dans Google."""
    remplacees: dict[str, set[datetime]] = {}
    for e in evenements:
        if e.gid and e.remplace:
            remplacees.setdefault(e.gid.rpartition("_")[0], set()).add(e.remplace)
    out = []
    for e in evenements:
        if not e.repetition:
            out.append(e)
            continue
        duree = e.fin - e.debut
        autres = remplacees.get(e.gid or "", set())
        out += [replace(e, debut=d, fin=d + duree, occurrence=d)
                for d in e.occurrences(jusqua) if d not in autres]
    return out


def _lire_quand(texte: str) -> datetime | None:
    texte = texte.strip()
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(texte, f)
        except ValueError:
            pass
    return None


def _heure(t: str) -> time:
    return datetime.strptime(t, "%H:%M").time()


class Agenda:
    def __init__(self, racine: Path | None = None) -> None:
        self.racine = Path(racine) if racine else dossier_documents() / "Nestor" / "Agenda"
        self._verrou = threading.RLock()
        self._annulations: dict[str, tuple[dict, dict]] = {}    # jeton -> (avant, après)
        self.lecture_seule: set[str] = set()     # agendas que Google interdit de modifier
        self.couleurs: dict[str, str] = {}          # données par Google
        self.racine.mkdir(parents=True, exist_ok=True)
        self.masques: set[str] = set()              # agendas cachés (page, voix, rappels)
        self.couleurs_choisies: dict[str, str] = {}  # choisies ici (envoyées à Google)
        self._lire_reglages()
        if not any(self.racine.glob("*" + EXTENSION)):
            self.creer(AGENDA_PRINCIPAL)

    # ------------------------------------------------------------ fichiers
    def _fichier(self, chemin: str) -> Path:
        chemin = str(chemin or "").strip()
        f = (self.racine / (chemin + EXTENSION)).resolve()
        if f.parent != self.racine.resolve() or not f.is_file():
            raise RefusNote("Agenda inconnu.")
        return f

    def creer(self, nom: str) -> str:
        nom = _nettoyer_nom(nom)
        f = self.racine / (nom + EXTENSION)
        with self._verrou:
            if not f.exists():
                f.write_text(f"# {nom}\n\n", encoding="utf-8")
                log.info("Agenda créé : %s", nom)
        return nom

    def agendas(self) -> list[dict]:
        out = []
        for f in sorted(self.racine.glob("*" + EXTENSION), key=lambda f: (f.stem != AGENDA_PRINCIPAL,
                                                                           f.stem.casefold())):
            out.append({"chemin": f.stem, "nom": f.stem,
                        "lecture_seule": f.stem in self.lecture_seule,
                        "masque": f.stem in self.masques,
                        "couleur": self.couleur(f.stem)})
        return out

    def couleur(self, chemin: str) -> str:
        if chemin == TACHES:            # gardée ici seulement : Google n'a pas de couleur de tâche
            return self.couleurs_choisies.get(chemin) or COULEUR_TACHES
        return self.couleurs_choisies.get(chemin) or self.couleurs.get(chemin, "")

    # ------------------------------------------------------------ réglages (masqués, couleurs)
    def _lire_reglages(self) -> None:
        try:
            r = json.loads((self.racine / FICHIER_REGLAGES).read_text(encoding="utf-8"))
            self.masques = {str(c) for c in r.get("masques", [])}
            self.couleurs_choisies = {str(c): str(v) for c, v in dict(r.get("couleurs", {})).items()
                                      if _HEX.match(str(v))}
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def _enregistrer_reglages(self) -> None:
        f = self.racine / FICHIER_REGLAGES
        tmp = f.with_name(f.name + ".ecriture")
        tmp.write_text(json.dumps({"masques": sorted(self.masques), "couleurs": self.couleurs_choisies},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, f)

    def regler(self, chemin: str, masque: bool | None = None, couleur: str | None = None) -> None:
        """Montrer / cacher un agenda (chemin « :taches » : les tâches dans la page), changer
        sa couleur (« #rrggbb », « » : celle de Google)."""
        if chemin != TACHES:
            self._fichier(chemin)
        with self._verrou:
            if masque is not None:
                (self.masques.add if masque else self.masques.discard)(chemin)
            if couleur is not None:
                if couleur and not _HEX.match(couleur):
                    raise RefusNote("Couleur inconnue.")
                if couleur:
                    self.couleurs_choisies[chemin] = couleur.lower()
                else:
                    self.couleurs_choisies.pop(chemin, None)
            self._enregistrer_reglages()

    def couleur_envoyee(self, chemin: str, couleur: str) -> None:
        """La couleur choisie est maintenant celle de Google : plus besoin de la garder ici."""
        with self._verrou:
            if self.couleurs_choisies.get(chemin) == couleur:
                del self.couleurs_choisies[chemin]
                self.couleurs[chemin] = couleur
                self._enregistrer_reglages()

    def _lire(self, chemin: str) -> tuple[Path, list[str], str, list[Evenement]]:
        f = self._fichier(chemin)
        lignes, fin = Carnet._lire_lignes(f)
        entete, evenements = _lire_evenements(lignes, f.stem)
        return f, entete, fin, evenements

    def _ecrire(self, f: Path, entete: list[str], fin: str, evenements: list[Evenement]) -> None:
        while entete and not entete[-1].strip():
            entete = entete[:-1]
        lignes = entete + [""] if entete else []
        for ev in sorted(evenements, key=lambda e: (e.debut, not e.journee, e.titre.casefold())):
            lignes += ev.lignes()
        Carnet._ecrire_lignes(f, lignes + [""], fin)

    # ------------------------------------------------------------ lecture
    def elements(self, chemin: str) -> list[Evenement]:
        return self._lire(chemin)[3]

    def evenements(self, debut: date, fin: date, masques: bool = False) -> list[Evenement]:
        """Les rendez-vous des agendas montrés (tous si `masques`) qui touchent [debut, fin[."""
        d, f = datetime.combine(debut, time(0)), datetime.combine(fin, time(0))
        out = []
        for a in self.agendas():
            if a["masque"] and not masques:
                continue
            try:
                evs = self.elements(a["chemin"])
            except (RefusNote, OSError):
                continue
            out += [e for e in deroules(evs, f) if e.debut < f and (e.fin > d or e.debut >= d)]
        return sorted(out, key=lambda e: (e.debut, not e.journee, e.titre.casefold()))

    # ------------------------------------------------------------ écriture
    def _nouveau(self, chemin: str, titre: str, debut: datetime, fin: datetime | None,
                 journee: bool, lieu: str, description: str, couleur: str = "",
                 repetition: str = "") -> Evenement:
        """Vérifie et met en forme un rendez-vous (pas encore écrit)."""
        titre = re.sub(r"\s+", " ", str(titre or "")).strip(" .")
        if not titre:
            raise RefusNote("Il faut un nom pour le rendez-vous.")
        if len(titre) > 200:
            raise RefusNote("Nom trop long.")
        if chemin in self.lecture_seule:
            raise RefusNote(f"L'agenda « {chemin} » ne peut être modifié que dans Google.")
        if journee:
            debut = datetime.combine(debut.date(), time(0))
            fin = datetime.combine((fin or debut).date(), time(0))
            if fin <= debut:
                fin = debut + timedelta(days=1)
        else:
            fin = fin if fin and fin > debut else debut + DUREE_PAR_DEFAUT
        description = "\n".join(l.rstrip() for l in str(description or "").strip().splitlines())
        if couleur and couleur not in COULEURS:
            raise RefusNote("Couleur inconnue.")
        repetition = str(repetition or "").strip()
        if repetition:
            try:
                repetition = str(rep.Regle.lire(repetition))
            except rep.RegleInconnue:
                raise RefusNote("Répétition non comprise.") from None
        return Evenement(titre[0].upper() + titre[1:], debut, fin, journee,
                         re.sub(r"\s+", " ", str(lieu or "")).strip(), description, couleur=couleur,
                         repetition=repetition)

    def ajouter(self, chemin: str, titre: str, debut: datetime, fin: datetime | None = None,
                journee: bool = False, lieu: str = "", description: str = "",
                couleur: str = "", repetition: str = "") -> Evenement:
        ev = self._nouveau(chemin, titre, debut, fin, journee, lieu, description, couleur, repetition)
        with self._verrou:
            f, entete, fl, evenements = self._lire(chemin)
            ev.chemin = f.stem
            self._ecrire(f, entete, fl, evenements + [ev])
        log.info("Rendez-vous ajouté : %s %s", ev.titre, ev.debut)
        return ev

    def _trouver(self, evenements: list[Evenement], ligne: int, titre: str, quoi: str) -> Evenement:
        e = next((e for e in evenements if e.ligne == int(ligne)
                  and e.titre == str(titre or "").strip()), None)
        if e is None:
            raise RefusNote(f"L'agenda a changé entre-temps : rien n'a été {quoi}.")
        return e

    def modifier(self, chemin: str, ligne: int, ancien_titre: str, vers: str, titre: str,
                 debut: datetime, fin: datetime | None = None, journee: bool = False,
                 lieu: str = "", description: str = "", couleur: str = "",
                 repetition: str | None = None, occurrence: datetime | None = None,
                 portee: str = "toutes") -> Evenement:
        """Modifie un rendez-vous (repéré par sa ligne et son titre) ; `vers` : son agenda,
        le même ou un autre (il y est alors déplacé, et recréé dans l'agenda Google voulu).
        Dans une série, `occurrence` (le début prévu de celle qu'on a ouverte) et `portee` :
        « une » (seulement celle-ci), « suivantes » (celle-ci et les suivantes), « toutes ».
        `repetition` : la nouvelle règle (« » : plus répété ; None : garder)."""
        if chemin in self.lecture_seule:
            raise RefusNote(f"L'agenda « {chemin} » ne peut être modifié que dans Google.")
        if portee not in ("une", "suivantes", "toutes"):
            raise RefusNote("Portée inconnue.")
        vers = vers or chemin
        ev = self._nouveau(vers, titre, debut, fin, journee, lieu, description, couleur,
                           repetition or "")
        with self._verrou:
            f, entete, fl, evenements = self._lire(chemin)
            ancien = self._trouver(evenements, ligne, ancien_titre, "modifié")
            serie = bool(ancien.repetition) and occurrence is not None
            if serie and portee == "suivantes" and occurrence <= ancien.debut:
                portee = "toutes"
            nouveau_seul = False                # ev est un nouveau rendez-vous, l'ancien reste
            if serie and portee == "une":
                ancien.sauf = tuple(sorted(set(ancien.sauf) | {occurrence}))
                ev.repetition, nouveau_seul = "", True
            elif serie and portee == "suivantes":
                regle = rep.Regle.lire(ancien.repetition)
                avant = sum(1 for d in regle.occurrences(ancien.debut) if d < occurrence) \
                    if regle.compte else 0
                ancien.repetition = str(replace(regle, compte=None,
                                                jusqu_au=occurrence - timedelta(seconds=1)))
                decalage = ev.debut - occurrence
                if repetition is None:
                    ev.repetition = str(regle)
                # Même nombre de fois qu'avant : ce sont les fois qui restaient.
                nouvelle = rep.lire_ou_rien(ev.repetition)
                if nouvelle and regle.compte and nouvelle.compte == regle.compte:
                    ev.repetition = str(replace(nouvelle, compte=max(1, regle.compte - avant)))
                ev.sauf = tuple(s + decalage for s in ancien.sauf if s >= occurrence)
                ancien.sauf = tuple(s for s in ancien.sauf if s < occurrence)
                nouveau_seul = True
            elif serie and (repetition is None or repetition):
                # Toute la série : décalée comme l'occurrence ouverte.
                decalage = ev.debut - occurrence
                duree = ev.fin - ev.debut
                ev.debut = ancien.debut + decalage
                ev.fin = ev.debut + duree
                ev.sauf = tuple(s + decalage for s in ancien.sauf)
                if repetition is None:
                    ev.repetition = ancien.repetition
            elif repetition is None:
                ev.repetition, ev.sauf = ancien.repetition, ancien.sauf
            if nouveau_seul:
                ev.chemin = vers
                if vers == chemin:
                    self._ecrire(f, entete, fl, evenements + [ev])
                else:
                    f2, entete2, fl2, evenements2 = self._lire(vers)
                    ev.chemin = f2.stem
                    self._ecrire(f2, entete2, fl2, evenements2 + [ev])
                    self._ecrire(f, entete, fl, evenements)
            elif vers == chemin:
                ev.gid, ev.chemin, ev.remplace = ancien.gid, f.stem, ancien.remplace
                evenements[evenements.index(ancien)] = ev
                self._ecrire(f, entete, fl, evenements)
            else:
                f2, entete2, fl2, evenements2 = self._lire(vers)
                ev.chemin = f2.stem
                self._ecrire(f2, entete2, fl2, evenements2 + [ev])
                self._retirer(evenements, ancien)
                self._ecrire(f, entete, fl, evenements)
        log.info("Rendez-vous modifié : %s %s", ev.titre, ev.debut)
        return ev

    @staticmethod
    def _retirer(evenements: list[Evenement], ev: Evenement) -> None:
        """Retire un rendez-vous ; une série emporte ses occurrences modifiées dans Google ;
        une occurrence modifiée dans Google est retirée de sa série."""
        evenements.remove(ev)
        if ev.gid and ev.repetition:
            for e in [e for e in evenements if e.gid and e.gid.startswith(ev.gid + "_")]:
                evenements.remove(e)
        if ev.gid and ev.remplace:
            serie = next((e for e in evenements if e.gid == ev.gid.rpartition("_")[0]
                          and e.repetition), None)
            if serie is not None:
                serie.sauf = tuple(sorted(set(serie.sauf) | {ev.remplace}))

    # ------------------------------------------------------------ annuler
    MAX_ANNULATIONS = 20

    @staticmethod
    def _empreinte(evenements: list[Evenement]) -> list[str]:
        """Le contenu d'un agenda, sans les identifiants Google (la synchro peut en ajouter)."""
        return sorted(repr((e.titre, e.debut, e.fin, e.journee, e.lieu, e.description, e.couleur,
                            e.repetition, tuple(sorted(e.sauf)), e.remplace)) for e in evenements)

    def avec_annulation(self, chemins: list[str], faire):
        """Fait `faire()` en gardant l'état d'avant des agendas `chemins` ; -> (résultat, jeton)
        pour annuler()."""
        with self._verrou:
            avant = {c: self.elements(c) for c in dict.fromkeys(c for c in chemins if c)}
            resultat = faire()
            apres = {c: self._empreinte(self.elements(c)) for c in avant}
            jeton = uuid.uuid4().hex[:16]
            self._annulations[jeton] = (avant, apres)
            while len(self._annulations) > self.MAX_ANNULATIONS:
                del self._annulations[next(iter(self._annulations))]
        return resultat, jeton

    def annuler(self, jeton: str) -> None:
        """Remet les agendas comme avant la modification `jeton`, s'ils n'ont pas changé depuis
        (à part les identifiants Google)."""
        with self._verrou:
            x = self._annulations.get(str(jeton or ""))
            if x is None:
                raise RefusNote("Plus rien à annuler.")
            avant, apres = x
            for c in avant:
                if self._empreinte(self.elements(c)) != apres[c]:
                    raise RefusNote("L'agenda a changé depuis : rien n'a été annulé.")
            for c, evenements in avant.items():
                f, entete, fl, _ = self._lire(c)
                self._ecrire(f, entete, fl, evenements)
            del self._annulations[jeton]
        log.info("Modification annulée")

    def retablir(self, chemin: str, ligne: int, titre: str, serie_titre: str,
                 occurrence: datetime) -> Evenement:
        """Annule « seulement celui-ci » : retire le rendez-vous à part et remet le jour
        `occurrence` dans sa série (celle de titre `serie_titre` qui l'a dans ses jours retirés)."""
        if chemin in self.lecture_seule:
            raise RefusNote(f"L'agenda « {chemin} » ne peut être modifié que dans Google.")
        with self._verrou:
            f, entete, fl, evenements = self._lire(chemin)
            seul = self._trouver(evenements, ligne, titre, "remis")
            serie = next((e for e in evenements if e.repetition and occurrence in e.sauf
                          and e.titre == str(serie_titre or "").strip()), None)
            if serie is None:
                raise RefusNote("Série introuvable : rien n'a été remis.")
            serie.sauf = tuple(s for s in serie.sauf if s != occurrence)
            evenements.remove(seul)
            self._ecrire(f, entete, fl, evenements)
        return serie

    def supprimer(self, chemin: str, ligne: int, titre: str, occurrence: datetime | None = None,
                  portee: str = "toutes") -> Evenement:
        """Dans une série : `occurrence` et `portee` comme pour modifier()."""
        if chemin in self.lecture_seule:
            raise RefusNote(f"L'agenda « {chemin} » ne peut être modifié que dans Google.")
        with self._verrou:
            f, entete, fl, evenements = self._lire(chemin)
            ev = self._trouver(evenements, ligne, titre, "supprimé")
            serie = bool(ev.repetition) and occurrence is not None
            if serie and portee == "une":
                ev.sauf = tuple(sorted(set(ev.sauf) | {occurrence}))
            elif serie and portee == "suivantes" and occurrence > ev.debut:
                regle = rep.Regle.lire(ev.repetition)
                ev.repetition = str(replace(regle, compte=None,
                                            jusqu_au=occurrence - timedelta(seconds=1)))
                ev.sauf = tuple(s for s in ev.sauf if s < occurrence)
            else:
                self._retirer(evenements, ev)
            self._ecrire(f, entete, fl, evenements)
        return ev

    def appliquer_synchro(self, chemin: str, modifs: dict, nouveaux: list[Evenement],
                          identifiants: list[tuple[int, str, str]]) -> None:
        """Comme Carnet.appliquer_synchro : {gid: None ou Evenement}, nouveaux, et
        [(ligne, titre, gid)] à noter sur les rendez-vous envoyés à Google."""
        if not (modifs or nouveaux or identifiants):
            return
        with self._verrou:
            f, entete, fl, evenements = self._lire(chemin)
            pris: set[int] = set()
            for ligne, titre, gid in identifiants:
                candidats = [e for e in evenements if e.gid is None and e.titre == titre
                             and id(e) not in pris]
                e = next((e for e in candidats if e.ligne == ligne), None) or \
                    (candidats[0] if candidats else None)
                if e is not None:
                    e.gid = gid
                    pris.add(id(e))
            resultat = []
            for e in evenements:
                if e.gid and e.gid in modifs:
                    m = modifs[e.gid]
                    if m is not None:
                        resultat.append(replace(m, gid=e.gid, chemin=f.stem))
                else:
                    resultat.append(e)
            resultat += [replace(n, chemin=f.stem) for n in nouveaux]
            self._ecrire(f, entete, fl, resultat)
