"""Notes et listes : de simples fichiers Markdown dans le dossier de l'utilisateur.

    Documents\\Nestor\\Notes\\Courses.md
    Documents\\Nestor\\Notes\\Projets\\Vocea.md      (un sous-dossier = un groupe de listes)

Une liste est un fichier .md ; ses éléments sont les lignes « - [ ] texte » (à faire) et
« - [x] texte » (fait). Une note sur plusieurs lignes continue sur les lignes suivantes,
décalées de deux espaces (comme dans tout fichier Markdown) :

    - [ ] Idée pour Prunel
      Un clic long pourrait ouvrir le menu,
      à essayer avec le délai doublé.

Tout le reste du fichier (titre, paragraphes, lignes ajoutées à la
main) est gardé tel quel : on peut ouvrir et modifier les fichiers avec n'importe quel éditeur,
et Claude peut les lire. Rien n'est gardé en mémoire : chaque demande relit le fichier.

Un élément est désigné par son numéro de ligne ET son texte : si le fichier a changé entre-temps
(modifié à la main, ou par la voix), l'ordre est refusé au lieu de toucher la mauvaise ligne.

Rappel : à la fin de la première ligne, « ⏰ AAAA-MM-JJ HH:MM » (lisible, et compris par
d'autres outils de notes) :

    - [ ] Appeler le déménageur ⏰ 2026-12-07 10:00

Une tâche copiée dans Google Tasks garde son identifiant Google en commentaire, invisible dans
la page et dans tout lecteur Markdown :

    - [ ] Appeler le déménageur ⏰ 2026-12-07 10:00 <!--gt:MTIzNDU2-->

Priorité (notation du module Tasks d'Obsidian), avant le rappel : « ⏫ » haute, « 🔽 » basse,
rien = normale. Elle reste dans Nestor (Google Tasks n'a pas de priorité).

    - [ ] Payer le loyer ⏫ ⏰ 2026-12-05 09:00

Sous-tâches : les éléments décalés de deux espaces sous une tâche (un seul niveau, comme
Google Tasks). Une tâche et ses sous-tâches se déplacent, se trient et se suppriment ensemble.

    - [ ] Préparer le déménagement
      - [x] Réserver le camion
      - [ ] Cartons
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .texte import normaliser

log = logging.getLogger("nestor.notes")

EXTENSION = ".md"
FICHIER_ORDRE = ".ordre.json"      # ordre choisi des groupes et des listes (sinon alphabétique)
LISTE_TACHES = "Tâches"            # la liste des tâches dictées (suit ses renommages)
LONGUEUR_NOM_MAX = 60
LONGUEUR_TEXTE_MAX = 4000
_ELEMENT = re.compile(r"^(\s*)[-*+] \[( |x|X)\] ?(.*)$")
_SUITE = re.compile(r"^(?: {2,}|\t)(\S.*)$")      # ligne suivante d'une note longue
_INTERDITS_NOM = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RAPPEL = re.compile(r"\s*⏰\s*(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}:\d{2}))?\s*$")
FORMAT_RAPPEL = "%Y-%m-%d %H:%M"
_ID_GOOGLE = re.compile(r"\s*<!--gt:([A-Za-z0-9_-]+)-->\s*$")


PRIORITES = {"haute": "⏫", "basse": "🔽"}
_RANG_PRIORITE = {"haute": 0, "": 1, "basse": 2}
_PRIORITE = re.compile(r"\s*(⏫|🔺|🔼|🔽|⏬)\ufe0f?\s*$")
_LUES = {"⏫": "haute", "🔺": "haute", "🔼": "haute", "🔽": "basse", "⏬": "basse"}
# Pièce jointe : « 📎 [[devis.pdf]] » (comme un lien d'Obsidian) ; le fichier est dans
# Documents\Nestor\Pièces jointes. Reste dans Nestor : n'est pas envoyée à Google.
_PIECE = re.compile(r"\s*📎\s*\[\[([^\[\]\n/\\]+)\]\]\s*$")
DOSSIER_PIECES = "Pièces jointes"


def _separer(premiere: str) -> tuple[str, datetime | None, str | None, str]:
    """Première ligne -> (texte, rappel, identifiant Google, priorité) ; les pièces jointes
    restent au bout du texte (voir _separer_pieces)."""
    gid = None
    m = _ID_GOOGLE.search(premiere)
    if m:
        gid, premiere = m.group(1), premiere[:m.start()].rstrip()
    texte, rappel = _separer_rappel(premiere)
    priorite = ""
    p = _PRIORITE.search(texte)
    if p and texte[:p.start()].strip():
        priorite, texte = _LUES[p.group(1)], texte[:p.start()].rstrip()
    return texte, rappel, gid, priorite


def _separer_pieces(texte: str) -> tuple[str, tuple[str, ...]]:
    """« Devis 📎 [[devis.pdf]] » -> (« Devis », (« devis.pdf »,))."""
    pieces = []
    while (m := _PIECE.search(texte)) and texte[:m.start()].strip():
        pieces.insert(0, m.group(1).strip())
        texte = texte[:m.start()].rstrip()
    return texte, tuple(pieces)


def _premiere_ligne(texte: str, rappel: datetime | None, gid: str | None,
                    priorite: str = "", pieces: tuple[str, ...] = ()) -> str:
    for nom in pieces:
        texte += f" 📎 [[{nom}]]"
    if priorite in PRIORITES:
        texte += f" {PRIORITES[priorite]}"
    if rappel is not None:
        texte += f" ⏰ {rappel.strftime(FORMAT_RAPPEL)}"
    if gid:
        texte += f" <!--gt:{gid}-->"
    return texte


def _separer_rappel(premiere: str) -> tuple[str, datetime | None]:
    """« Appeler ⏰ 2026-12-07 10:00 » -> (« Appeler », date) ; une date illisible reste du texte."""
    m = _RAPPEL.search(premiere)
    if not m:
        return premiere, None
    try:
        quand = datetime.strptime(f"{m.group(1)} {m.group(2) or '09:00'}", FORMAT_RAPPEL)
    except ValueError:
        return premiere, None
    return premiere[:m.start()].rstrip(), quand

# Listes créées la première fois (dossier de notes absent) : celles dont l'utilisateur a parlé.
LISTES_DE_DEPART = ("Courses", "Déménagement", "Perso", "Idées", "3D", "Électronique",
                    "Projets/Vocea", "Projets/Prunel", "Projets/Nestor")


# ---------------------------------------------------------------- import d'une liste collée
# « [10:15, 09/12/2026] Marie : » (copie de messages WhatsApp)
_PREFIXE_MESSAGE = re.compile(r"^\[[^\]]{4,40}\]\s*[^:\n]{1,40}:\s*")
_PUCE = re.compile(r"^(?:[-*+•·▪◦‣–—]|\d{1,3}[.)]|[a-z][.)])\s+", re.IGNORECASE)
_CASE = re.compile(r"^\[( |x|X)\]\s*")
_FAIT = re.compile(r"^(?:✓|✔|☑|✅)\s*")
_TITRE_GRAS = re.compile(r"^\*([^*\n]{1,60})\*$")


def lire_import(texte: str) -> tuple[str | None, list[tuple[str, bool]]]:
    """Texte collé (WhatsApp, courrier, liste partagée par Nestor…) -> (titre éventuel,
    [(texte, fait)]). Une ligne = un élément ; puces, numéros et cases retirés ; « ✓ ~café~ »
    = fait ; une ligne décalée de 2 espaces ou plus continue l'élément précédent (notes
    longues partagées par Nestor). Un premier « *Titre* » donne le nom de la liste."""
    titre, elements = None, []
    for brute in str(texte or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not brute.strip():
            continue
        suite = bool(re.match(r"^(?: {2,}|\t)", brute)) and elements
        ligne = _PREFIXE_MESSAGE.sub("", brute.strip())
        if suite:
            t, f = elements[-1]
            elements[-1] = (t + "\n" + ligne, f)
            continue
        m = _TITRE_GRAS.match(ligne)
        if m and not elements and titre is None:
            titre = m.group(1).strip()
            continue
        fait = False
        if _FAIT.match(ligne):
            fait, ligne = True, _FAIT.sub("", ligne)
        ligne = _PUCE.sub("", ligne)
        c = _CASE.match(ligne)
        if c:
            fait, ligne = fait or c.group(1) != " ", _CASE.sub("", ligne)
        ligne = ligne.strip()
        if len(ligne) > 2 and ligne[0] == ligne[-1] == "~":          # ~barré~ = fait
            fait, ligne = True, ligne[1:-1].strip()
        ligne = re.sub(r"[ \t\u00a0]+", " ", ligne).strip()
        if ligne:
            elements.append((ligne[:LONGUEUR_TEXTE_MAX], fait))
    return titre, elements


class RefusNote(Exception):
    """Demande impossible : le message est montré tel quel à l'utilisateur."""


def dossier_documents() -> Path:
    """Le dossier Documents de Windows, même s'il a été déplacé (OneDrive, autre disque)."""
    try:
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                        ("d", ctypes.c_ubyte * 8)]

        # FOLDERID_Documents = {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        guid = GUID(0xFDD39AD0, 0x238F, 0x46AF,
                    (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        chemin = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None,
                                                      ctypes.byref(chemin)) == 0:
            try:
                return Path(chemin.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(chemin)
    except (AttributeError, OSError):
        pass
    return Path.home() / "Documents"


def dossier_par_defaut() -> Path:
    """Documents\\Nestor\\Notes ; la variable NESTOR_NOTES permet d'en choisir un autre."""
    autre = os.environ.get("NESTOR_NOTES")
    return Path(autre) if autre else dossier_documents() / "Nestor" / "Notes"


@dataclass
class Element:
    ligne: int          # numéro de ligne dans le fichier (0 = première)
    texte: str          # plusieurs lignes séparées par « \n » pour une note longue
    fait: bool
    fin: int = -1       # dernière ligne de la note (= ligne pour une note d'une ligne)
    rappel: datetime | None = None
    gid: str | None = None      # identifiant de la tâche Google (synchronisation)
    priorite: str = ""          # "haute", "basse" ou "" (normale)
    retrait: str = ""           # le début de la ligne (espaces)
    parent: int | None = None   # sous-tâche : ligne de sa tâche
    bout: int = -1              # dernière ligne de l'élément ET de ses sous-tâches
    sous: tuple[int, int] = (0, 0)  # tâche : (sous-tâches faites, sous-tâches)
    pieces: tuple[str, ...] = ()    # noms des pièces jointes (dossier « Pièces jointes »)

    def en_dict(self) -> dict:
        d = {"ligne": self.ligne, "texte": self.texte, "fait": self.fait}
        if self.priorite:
            d["priorite"] = self.priorite
        if self.rappel is not None:
            d["rappel"] = self.rappel.strftime(FORMAT_RAPPEL)
        if self.parent is not None:
            d["parent"] = self.parent
        if self.sous[1]:
            d["sous"] = list(self.sous)
        if self.pieces:
            d["pieces"] = list(self.pieces)
        return d


def _nettoyer_nom(nom: str) -> str:
    nom = unicodedata.normalize("NFC", _INTERDITS_NOM.sub(" ", str(nom or "")))
    nom = re.sub(r"\s+", " ", nom).strip(" .")
    if not nom:
        raise RefusNote("Il faut un nom.")
    if len(nom) > LONGUEUR_NOM_MAX:
        raise RefusNote(f"Nom trop long ({LONGUEUR_NOM_MAX} caractères au plus).")
    return nom[0].upper() + nom[1:]


def _nettoyer_texte(texte: str) -> str:
    """Espaces simplifiés ; une note longue garde ses lignes (les lignes vides sont ôtées)."""
    lignes = str(texte or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lignes = [l for l in (re.sub(r"[ \t\u00a0]+", " ", l).strip() for l in lignes) if l]
    texte = "\n".join(lignes)
    if not texte:
        raise RefusNote("La note est vide.")
    if len(texte) > LONGUEUR_TEXTE_MAX:
        raise RefusNote(f"Note trop longue ({LONGUEUR_TEXTE_MAX} caractères au plus).")
    return texte


class Carnet:
    """Les listes de notes, rangées dans `racine` (un fichier .md par liste)."""

    def __init__(self, racine: Path | None = None, creer_depart: bool = True) -> None:
        self.racine = Path(racine) if racine else dossier_par_defaut()
        self._verrou = threading.Lock()
        if creer_depart and not self.racine.exists():
            self.racine.mkdir(parents=True, exist_ok=True)
            for chemin in LISTES_DE_DEPART:
                groupe, _, nom = chemin.rpartition("/")
                self.creer_liste(nom, groupe)
            log.info("Dossier des notes créé : %s", self.racine)

    # ------------------------------------------------------------ fichiers
    def _fichier(self, chemin: str) -> Path:
        """« Projets/Vocea » -> fichier existant, toujours DANS le dossier des notes."""
        chemin = str(chemin or "").replace("\\", "/").strip("/")
        if not chemin:
            raise RefusNote("Liste inconnue.")
        f = (self.racine / (chemin + EXTENSION)).resolve()
        racine = self.racine.resolve()
        if racine not in f.parents or not f.is_file():
            raise RefusNote("Liste inconnue.")
        return f

    def _chemin(self, f: Path) -> str:
        return f.relative_to(self.racine.resolve()).with_suffix("").as_posix()

    @staticmethod
    def _lire_lignes(f: Path) -> tuple[list[str], str]:
        brut = f.read_bytes()
        texte = brut.decode("utf-8-sig", errors="replace")
        fin = "\r\n" if "\r\n" in texte else "\n"
        return texte.replace("\r\n", "\n").split("\n"), fin

    @staticmethod
    def _ecrire_lignes(f: Path, lignes: list[str], fin: str) -> None:
        provisoire = f.with_name(f.name + ".ecriture")
        provisoire.write_bytes(fin.join(lignes).encode("utf-8"))
        os.replace(provisoire, f)          # jamais un fichier à moitié écrit

    @staticmethod
    def _elements(lignes: list[str]) -> list[Element]:
        elements = []
        i = 0
        while i < len(lignes):
            m = _ELEMENT.match(lignes[i])
            if not (m and m.group(3).strip()):
                i += 1
                continue
            premiere, rappel, gid, priorite = _separer(m.group(3).strip())
            premiere, pieces = _separer_pieces(premiere)
            morceaux = [premiere]
            j = i + 1
            while j < len(lignes) and not _ELEMENT.match(lignes[j]):
                suite = _SUITE.match(lignes[j])
                if not suite:
                    break
                morceaux.append(suite.group(1).strip())
                j += 1
            elements.append(Element(i, "\n".join(morceaux), m.group(2) != " ", j - 1, rappel,
                                    gid, priorite, m.group(1), pieces=pieces))
            i = j
        # Sous-tâches : décalées sous une tâche (un seul niveau, comme Google Tasks).
        tache = None
        for e in elements:
            e.bout = e.fin
            if len(e.retrait.expandtabs(2)) >= 2 and tache is not None:
                e.parent = tache.ligne
                tache.bout = e.fin
                faites, total = tache.sous
                tache.sous = (faites + e.fait, total + 1)
            else:
                tache = e
        return elements

    @staticmethod
    def _freres(elements: list[Element], e: Element) -> list[Element]:
        """Les éléments du même niveau : les tâches, ou les sous-tâches de la même tâche."""
        return [x for x in elements if x.parent == e.parent]

    def _bloc_de(self, e: Element, retrait: str, gid: str | None = None) -> list[str]:
        return self._bloc(e.texte, e.fait, retrait, e.rappel, gid, e.priorite, e.pieces)

    @staticmethod
    def _bloc(texte: str, fait: bool, retrait: str = "",
              rappel: datetime | None = None, gid: str | None = None,
              priorite: str = "", pieces: tuple[str, ...] = ()) -> list[str]:
        """Les lignes du fichier pour une note (la suite décalée de deux espaces)."""
        premiere, *suite = texte.split("\n")
        premiere = _premiere_ligne(premiere, rappel, gid, priorite, pieces)
        return ([f"{retrait}- [{'x' if fait else ' '}] {premiere}"]
                + [f"{retrait}  {l}" for l in suite])

    # ------------------------------------------------------------ lecture
    def listes(self) -> list[dict]:
        """Toutes les listes, groupe par groupe (« » = à la racine), puis par nom."""
        if not self.racine.is_dir():
            return []
        racine = self.racine.resolve()
        resultat = []
        for f in racine.rglob("*" + EXTENSION):
            if not f.is_file() or any(p.startswith(".") for p in f.relative_to(racine).parts):
                continue
            chemin = self._chemin(f)
            try:
                elements = self._elements(self._lire_lignes(f)[0])
            except OSError:
                continue
            groupe = chemin.rpartition("/")[0]
            resultat.append({"chemin": chemin, "nom": f.stem, "groupe": groupe,
                             "a_faire": sum(not e.fait for e in elements),
                             "total": len(elements)})
        ordre = self._ordre()
        groupes = {g: i for i, g in enumerate(ordre["groupes"])}
        rangs = {g: {n: i for i, n in enumerate(noms)} for g, noms in ordre["listes"].items()}
        inconnu = 10 ** 6

        def cle(x):
            g = x["groupe"]
            return (g != "", groupes.get(g, inconnu), normaliser(g),
                    rangs.get(g, {}).get(x["nom"], inconnu), normaliser(x["nom"]))
        resultat.sort(key=cle)
        return resultat

    # ------------------------------------------------------------ ordre choisi
    def _ordre(self) -> dict:
        try:
            o = json.loads((self.racine / FICHIER_ORDRE).read_text(encoding="utf-8"))
            return {"groupes": [str(g) for g in o.get("groupes", [])],
                    "listes": {str(g): [str(n) for n in noms]
                               for g, noms in dict(o.get("listes", {})).items()},
                    "taches": str(o.get("taches") or "")}
        except (OSError, ValueError, AttributeError, TypeError):
            return {"groupes": [], "listes": {}, "taches": ""}

    def liste_taches(self) -> str:
        """Le chemin de la liste des tâches (« Tâches », ou son nouveau nom si on l'a renommée)."""
        return self._ordre()["taches"] or LISTE_TACHES

    def _enregistrer_ordre(self, ordre: dict) -> None:
        f = self.racine / FICHIER_ORDRE
        provisoire = f.with_name(f.name + ".ecriture")
        provisoire.write_text(json.dumps(ordre, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(provisoire, f)

    def ordonner_listes(self, groupe: str, chemins: list[str]) -> None:
        """L'ordre des listes d'un groupe (« » = sans groupe), donné par leurs chemins."""
        groupe = str(groupe or "")
        with self._verrou:
            existants = {x["chemin"]: x for x in self.listes() if x["groupe"] == groupe}
            noms = []
            for c in chemins:
                if c not in existants:
                    raise RefusNote("Les listes ont changé entre-temps : rien n'a été modifié.")
                noms.append(existants[c]["nom"])
            o = self._ordre()
            o["listes"][groupe] = noms
            self._enregistrer_ordre(o)

    def ordonner_groupes(self, groupes: list[str]) -> None:
        existants = {x["groupe"] for x in self.listes() if x["groupe"]}
        if any(g not in existants for g in groupes):
            raise RefusNote("Les groupes ont changé entre-temps : rien n'a été modifié.")
        with self._verrou:
            o = self._ordre()
            o["groupes"] = [str(g) for g in groupes]
            self._enregistrer_ordre(o)

    def _renommer_dans_ordre(self, ancien_groupe: str, ancien_nom: str | None,
                             groupe: str, nom: str | None) -> None:
        """Après un renommage, la liste (ou le groupe, nom None) garde sa place ; la liste des
        tâches est suivie."""
        o = self._ordre()
        taches = o["taches"] or LISTE_TACHES
        if ancien_nom is None:
            if taches.startswith(ancien_groupe + "/"):
                o["taches"] = groupe + taches[len(ancien_groupe):]
        elif taches == (f"{ancien_groupe}/{ancien_nom}" if ancien_groupe else ancien_nom):
            o["taches"] = f"{groupe}/{nom}" if groupe else nom
        if ancien_nom is None:                       # un groupe
            o["groupes"] = [groupe if g == ancien_groupe else g for g in o["groupes"]]
            if ancien_groupe in o["listes"]:
                o["listes"][groupe] = o["listes"].pop(ancien_groupe)
        else:
            noms = o["listes"].get(ancien_groupe, [])
            if ancien_nom in noms:
                if groupe == ancien_groupe:
                    noms[noms.index(ancien_nom)] = nom
                else:
                    noms.remove(ancien_nom)
                    o["listes"].setdefault(groupe, []).append(nom)
        try:
            self._enregistrer_ordre(o)
        except OSError:
            log.exception("Ordre des listes non mis à jour")

    def lire(self, chemin: str) -> dict:
        f = self._fichier(chemin)
        lignes, _ = self._lire_lignes(f)
        return {"chemin": self._chemin(f), "nom": f.stem,
                "elements": [e.en_dict() for e in self._elements(lignes)]}

    def trouver_liste(self, nom_dit: str) -> str | None:
        """Le chemin d'une liste à partir d'un nom dit (« les courses », « Vocea »)."""
        voulu = normaliser(nom_dit)
        # « la liste des courses », « ma liste de courses », « mes idées » -> « courses », « idées »
        debuts = ("moi ", "la liste ", "ma liste ", "liste ", "les ", "la ", "le ", "l ", "mes ",
                  "ma ", "mon ", "des ", "de la ", "de ", "du ", "d ", "aux ", "au ", "groupe ")
        avant = None
        while avant != voulu:
            avant = voulu
            for debut in debuts:
                if voulu.startswith(debut):
                    voulu = voulu[len(debut):]
        if not voulu:
            return None
        listes = self.listes()
        for cle in ("nom", "chemin"):
            for x in listes:
                if normaliser(x[cle].replace("/", " ")) == voulu:
                    return x["chemin"]
        # « course » pour « Courses », « idée » pour « Idées » : pluriel approché.
        for x in listes:
            n = normaliser(x["nom"])
            if n.rstrip("sx") == voulu.rstrip("sx"):
                return x["chemin"]
        return None

    def texte_partage(self, chemin: str, avec_faits: bool = False) -> dict:
        """La liste mise en forme pour un message (WhatsApp : *gras*, ~barré~).

            *Courses*
            • du pain
            • Idée pour Prunel
               la suite de la note longue
            ✓ ~café~                 (seulement avec avec_faits)
        """
        l = self.lire(chemin)
        elements = [e for e in l["elements"] if avec_faits or not e["fait"]]
        if not elements:
            raise RefusNote(f"Rien à partager dans « {l['nom']} »." if l["elements"]
                            else f"La liste « {l['nom']} » est vide.")
        lignes = [f"*{l['nom']}*"]
        for e in elements:
            premiere, *suite = e["texte"].split("\n")
            decale = "   " if "parent" in e else ""         # sous-tâche
            lignes.append(decale + (f"✓ ~{premiere}~" if e["fait"] else f"{'◦' if decale else '•'} {premiere}"))
            lignes += [f"{decale}   {x}" for x in suite]
        return {"chemin": l["chemin"], "nom": l["nom"], "texte": "\n".join(lignes),
                "nombre": len(elements)}

    # ------------------------------------------------------------ écriture
    def creer_liste(self, nom: str, groupe: str = "") -> dict:
        nom = _nettoyer_nom(nom)
        dossier = self.racine
        if str(groupe or "").strip():
            dossier = dossier / _nettoyer_nom(groupe)
        f = dossier / (nom + EXTENSION)
        with self._verrou:
            existants = {normaliser(x["chemin"]) for x in self.listes()}
            chemin = (f.relative_to(self.racine).with_suffix("").as_posix())
            if normaliser(chemin) in existants:
                raise RefusNote(f"La liste « {nom} » existe déjà.")
            dossier.mkdir(parents=True, exist_ok=True)
            f.write_text(f"# {nom}\n\n", encoding="utf-8")
        log.info("Liste créée : %s", chemin)
        return {"chemin": chemin, "nom": nom}

    def rappels(self) -> list[dict]:
        """Les éléments à faire qui ont un rappel, toutes listes confondues, du plus proche au
        plus lointain : {chemin, nom, ligne, texte, rappel (datetime)}."""
        out = []
        for x in self.listes():
            try:
                f = self._fichier(x["chemin"])
                elements = self._elements(self._lire_lignes(f)[0])
            except (RefusNote, OSError):
                continue
            for e in elements:
                if e.rappel is not None and not e.fait:
                    out.append({"chemin": x["chemin"], "nom": x["nom"], "ligne": e.ligne,
                                "texte": e.texte, "rappel": e.rappel})
        return sorted(out, key=lambda r: r["rappel"])

    def definir_rappel(self, chemin: str, ligne: int, texte: str,
                       rappel: datetime | None) -> dict:
        """Ajoute, change ou retire (None) le rappel d'un élément."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            m = _ELEMENT.match(lignes[e.ligne])
            premiere = _premiere_ligne(_separer(m.group(3).strip())[0], rappel, e.gid,
                                       e.priorite)
            lignes[e.ligne] = f"{m.group(1)}- [{m.group(2)}] {premiere}"
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": e.ligne, "texte": e.texte,
                "rappel": rappel.strftime(FORMAT_RAPPEL) if rappel else None}

    def definir_priorite(self, chemin: str, ligne: int, texte: str, priorite: str) -> dict:
        """« haute », « basse » ou « » (normale)."""
        priorite = str(priorite or "")
        if priorite not in _RANG_PRIORITE:
            raise RefusNote("Priorité inconnue.")
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            m = _ELEMENT.match(lignes[e.ligne])
            premiere = _premiere_ligne(_separer(m.group(3).strip())[0], e.rappel, e.gid, priorite)
            lignes[e.ligne] = f"{m.group(1)}- [{m.group(2)}] {premiere}"
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": e.ligne, "texte": e.texte, "priorite": priorite}

    def ajouter(self, chemin: str, texte: str, rappel: datetime | None = None) -> dict:
        texte = _nettoyer_texte(texte)
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            elements = self._elements(lignes)
            # Après le dernier élément ; sinon à la fin (en ôtant les lignes vides de la fin).
            if elements:
                position = elements[-1].fin + 1
            else:
                while lignes and not lignes[-1].strip():
                    lignes.pop()
                lignes.append("")
                position = len(lignes)
            lignes[position:position] = self._bloc(texte, False, rappel=rappel)
            if lignes[-1] != "":
                lignes.append("")
            self._ecrire_lignes(f, lignes, fin)
        r = {"chemin": self._chemin(f), "nom": f.stem, "texte": texte}
        if rappel is not None:
            r["rappel"] = rappel.strftime(FORMAT_RAPPEL)
        return r

    # ------------------------------------------------------------ synchronisation
    def elements(self, chemin: str) -> list[Element]:
        """Les éléments complets (avec l'identifiant Google), pour la synchronisation."""
        return self._elements(self._lire_lignes(self._fichier(chemin))[0])

    def appliquer_synchro(self, chemin: str, modifs: dict, nouveaux: list[dict],
                          identifiants: list[tuple[int, str, str]]) -> None:
        """Ce que la synchronisation change ici, en une seule écriture :
        - modifs : {gid: None (supprimé) ou {texte, fait, rappel, parent?}} (parent : gid de
          sa tâche, None = plus une sous-tâche) ;
        - nouveaux : [{texte, fait, rappel, gid, parent?}] ajoutés à la fin (une sous-tâche :
          sous sa tâche) ;
        - identifiants : [(ligne, texte, gid)] à noter sur les éléments envoyés à Google.
        Le fichier est relu sous le verrou : une modification faite entre-temps est gardée."""
        if not (modifs or nouveaux or identifiants):
            return
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            elements = self._elements(lignes)
            nouveaux_gid: dict[int, str] = {}
            for ligne, texte, gid in identifiants:
                candidats = [e for e in elements if e.gid is None and e.texte == texte
                             and e.ligne not in nouveaux_gid]
                e = next((e for e in candidats if e.ligne == ligne), None) or \
                    (candidats[0] if candidats else None)
                if e is not None:
                    nouveaux_gid[e.ligne] = gid
            for e in reversed(elements):             # de la fin : les numéros restent justes
                retrait = _ELEMENT.match(lignes[e.ligne]).group(1)
                if e.gid and e.gid in modifs:
                    m = modifs[e.gid]
                    bloc = [] if m is None else self._bloc(
                        m["texte"], m["fait"], retrait, m.get("rappel"), e.gid, e.priorite,
                        e.pieces)
                elif e.ligne in nouveaux_gid:
                    bloc = self._bloc(e.texte, e.fait, retrait, e.rappel, nouveaux_gid[e.ligne],
                                      e.priorite, e.pieces)
                else:
                    continue
                lignes[e.ligne:e.fin + 1] = bloc
            # Sous-tâche passée sous une autre tâche (ou plus sous aucune) dans Google.
            for gid, m in modifs.items():
                if m is not None and "parent" in m:
                    self._rattacher(lignes, gid, m["parent"])
            haut = [n for n in nouveaux if not n.get("parent")]
            if haut:
                restants = self._elements(lignes)
                if restants:
                    position = restants[-1].bout + 1
                else:
                    while lignes and not lignes[-1].strip():
                        lignes.pop()
                    lignes.append("")
                    position = len(lignes)
                bloc = [l for n in haut
                        for l in self._bloc(n["texte"], n["fait"], "", n.get("rappel"), n["gid"])]
                lignes[position:position] = bloc
            for n in nouveaux:
                if not n.get("parent"):
                    continue
                elements = self._elements(lignes)
                tache = next((x for x in elements if x.gid == n["parent"] and x.parent is None), None)
                if tache is not None:
                    position, retrait = tache.bout + 1, tache.retrait + "  "
                else:                               # tâche inconnue ici : à la fin
                    position, retrait = (elements[-1].bout + 1 if elements else len(lignes)), ""
                lignes[position:position] = self._bloc(n["texte"], n["fait"], retrait,
                                                       n.get("rappel"), n["gid"])
            if lignes and lignes[-1] != "":
                lignes.append("")
            self._ecrire_lignes(f, lignes, fin)

    def _rattacher(self, lignes: list[str], gid: str, parent: str | None) -> None:
        """Met l'élément `gid` sous la tâche `parent` (gid), ou au premier niveau (None)."""
        elements = self._elements(lignes)
        e = next((x for x in elements if x.gid == gid), None)
        if e is None:
            return
        actuel = next((x.gid for x in elements if x.ligne == e.parent), None) \
            if e.parent is not None else None
        if actuel == parent:
            return
        n = e.fin + 1 - e.ligne
        if parent:
            tache = next((x for x in elements if x.gid == parent and x.parent is None), None)
            if tache is None or tache is e or e.sous[1]:
                return                              # inconnue ici, ou plus d'un niveau
            bloc = self._bloc_de(e, tache.retrait + "  ", e.gid)
            position = tache.bout + 1
        else:
            ancienne = next(x for x in elements if x.ligne == e.parent)
            bloc = self._bloc_de(e, ancienne.retrait, e.gid)
            position = ancienne.bout + 1
        del lignes[e.ligne:e.fin + 1]
        if e.ligne < position:
            position -= n
        lignes[position:position] = bloc

    def _element(self, lignes: list[str], ligne: int, texte: str) -> Element:
        for e in self._elements(lignes):
            if e.ligne == ligne and e.texte == str(texte or "").strip():
                return e
        raise RefusNote("La liste a changé entre-temps : rien n'a été modifié.")

    def cocher(self, chemin: str, ligne: int, texte: str, fait: bool) -> dict:
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            cocher = [e]
            if fait:        # comme Google Tasks : une tâche faite, ses sous-tâches aussi
                cocher += [x for x in self._elements(lignes) if x.parent == e.ligne]
            for x in cocher:
                m = _ELEMENT.match(lignes[x.ligne])
                lignes[x.ligne] = f"{m.group(1)}- [{'x' if fait else ' '}] {m.group(3).strip()}"
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": e.ligne, "texte": e.texte, "fait": bool(fait)}

    _GARDER = object()          # « rappel non précisé » : on garde l'ancien

    def modifier(self, chemin: str, ligne: int, texte: str, nouveau: str,
                 rappel=_GARDER) -> dict:
        """Change le texte d'un élément (une ou plusieurs lignes) ; coché, rappel et lien
        Google sont gardés, sauf `rappel` donné (None = retiré)."""
        nouveau = _nettoyer_texte(nouveau)
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            retrait = _ELEMENT.match(lignes[e.ligne]).group(1)
            quand = e.rappel if rappel is Carnet._GARDER else rappel
            lignes[e.ligne:e.fin + 1] = self._bloc(nouveau, e.fait, retrait, quand, e.gid,
                                                   e.priorite, e.pieces)
            self._ecrire_lignes(f, lignes, fin)
        r = {"ligne": e.ligne, "texte": nouveau}
        if quand is not None:
            r["rappel"] = quand.strftime(FORMAT_RAPPEL)
        return r

    def deplacer(self, chemin: str, ligne: int, texte: str, vers: str) -> dict:
        """Déplace un élément à la fin d'une autre liste (coché et rappel gardés). Le lien
        Google est retiré : la synchro le recrée dans la bonne liste Google."""
        with self._verrou:
            f = self._fichier(chemin)
            cible = self._fichier(vers)
            if cible == f:
                raise RefusNote("L'élément est déjà dans cette liste.")
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            # D'abord écrire dans la liste d'arrivée : en cas d'erreur, rien n'est perdu.
            lignes_c, fin_c = self._lire_lignes(cible)
            elements_c = self._elements(lignes_c)
            if elements_c:
                position = elements_c[-1].fin + 1
            else:
                while lignes_c and not lignes_c[-1].strip():
                    lignes_c.pop()
                lignes_c.append("")
                position = len(lignes_c)
            enfants = [x for x in self._elements(lignes) if x.parent == e.ligne]
            lignes_c[position:position] = self._bloc_de(e, "") + \
                [l for x in enfants for l in self._bloc_de(x, "  ")]
            if lignes_c[-1] != "":
                lignes_c.append("")
            self._ecrire_lignes(cible, lignes_c, fin_c)
            del lignes[e.ligne:e.bout + 1]
            self._ecrire_lignes(f, lignes, fin)
        log.info("Élément déplacé : %s -> %s", self._chemin(f), self._chemin(cible))
        return {"texte": e.texte, "vers": self._chemin(cible), "nom": cible.stem, "ligne": position}

    def importer(self, chemin: str, elements: list[tuple[str, bool]],
                 sans_doublons: bool = True) -> dict:
        """Ajoute d'un coup des éléments (lire_import) à la fin d'une liste ; ceux déjà
        présents (même texte, sans tenir compte des majuscules et accents) sont ignorés."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            existants = self._elements(lignes)
            vus = {normaliser(e.texte) for e in existants} if sans_doublons else set()
            ajout, ignores = [], 0
            for texte, fait in elements:
                texte = _nettoyer_texte(texte)
                cle = normaliser(texte)
                if sans_doublons and cle in vus:
                    ignores += 1
                    continue
                vus.add(cle)
                ajout += self._bloc(texte, fait)
            if ajout:
                if existants:
                    position = existants[-1].fin + 1
                else:
                    while lignes and not lignes[-1].strip():
                        lignes.pop()
                    lignes.append("")
                    position = len(lignes)
                lignes[position:position] = ajout
                if lignes[-1] != "":
                    lignes.append("")
                self._ecrire_lignes(f, lignes, fin)
        n = len(elements) - ignores
        log.info("Import dans %s : %d ajoutés, %d déjà présents", self._chemin(f), n, ignores)
        return {"chemin": self._chemin(f), "nom": f.stem, "ajoutes": n, "ignores": ignores}

    def ajouter_sous_tache(self, chemin: str, ligne: int, texte: str, nouveau: str,
                           rappel: datetime | None = None) -> dict:
        """Ajoute une sous-tâche à la fin de celles d'une tâche (à une sous-tâche : à sa tâche)."""
        nouveau = _nettoyer_texte(nouveau)
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            elements = self._elements(lignes)
            tache = next(x for x in elements if x.ligne == e.parent) if e.parent is not None else e
            position = tache.bout + 1
            lignes[position:position] = self._bloc(nouveau, False, tache.retrait + "  ", rappel)
            self._ecrire_lignes(f, lignes, fin)
        return {"chemin": self._chemin(f), "nom": f.stem, "texte": nouveau, "ligne": position,
                "tache": tache.texte.split("\n")[0]}

    def imbriquer(self, chemin: str, ligne: int, texte: str, sous: bool) -> dict:
        """sous=True : l'élément devient une sous-tâche de la tâche au-dessus ;
        sous=False : la sous-tâche redevient une tâche (juste après la sienne)."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            elements = self._elements(lignes)
            if sous:
                if e.parent is not None:
                    raise RefusNote("C'est déjà une sous-tâche.")
                if e.sous[1]:
                    raise RefusNote("Elle a déjà des sous-tâches : un seul niveau, comme Google Tasks.")
                avant = [x for x in elements if x.parent is None and x.ligne < e.ligne]
                if not avant:
                    raise RefusNote("Il n'y a pas de tâche au-dessus.")
                tache = avant[-1]
                bloc = self._bloc_de(e, tache.retrait + "  ", e.gid)
                del lignes[e.ligne:e.fin + 1]
                position = tache.bout + 1           # avant e : pas décalé par la suppression
                nom = tache.texte.split("\n")[0]
            else:
                if e.parent is None:
                    raise RefusNote("Ce n'est pas une sous-tâche.")
                tache = next(x for x in elements if x.ligne == e.parent)
                bloc = self._bloc_de(e, tache.retrait, e.gid)
                del lignes[e.ligne:e.fin + 1]
                position = tache.bout + 1 - (e.fin + 1 - e.ligne)
                nom = ""
            lignes[position:position] = bloc
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": position, "texte": e.texte, "tache": nom}

    def rattacher(self, chemin: str, ligne: int, texte: str, cible_ligne: int, cible_texte: str,
                  dedans: bool) -> dict:
        """Glisser-déposer d'un élément sur un autre (la cible) :
        dedans=True : il devient la dernière sous-tâche de la cible (une tâche) ;
        dedans=False : il prend la place de la cible, à son niveau (une sous-tâche posée sur
        une tâche en sort ; une tâche posée sur une sous-tâche y entre)."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            t = self._element(lignes, int(cible_ligne), cible_texte)
            if e.ligne == t.ligne:
                raise RefusNote("Posé sur lui-même : rien à faire.")
            elements = {x.ligne: x for x in self._elements(lignes)}
            if dedans:
                if t.parent is not None:
                    raise RefusNote("Une sous-tâche ne peut pas en avoir : un seul niveau, "
                                    "comme Google Tasks.")
                parent = t
            else:
                parent = elements[t.parent] if t.parent is not None else None
            if parent is not None and parent.ligne == e.ligne:
                raise RefusNote("Une tâche ne peut pas aller dans ses propres sous-tâches.")
            meme_niveau = (parent.ligne if parent is not None else None) == e.parent
            if not meme_niveau and parent is not None and e.sous[1]:
                raise RefusNote("Elle a déjà des sous-tâches : un seul niveau, comme Google Tasks.")
            if meme_niveau:
                bloc = lignes[e.ligne:e.bout + 1]       # avec ses sous-tâches, tel quel
            else:
                retrait = parent.retrait + "  " if parent is not None else elements[e.parent].retrait
                bloc = self._bloc_de(e, retrait, e.gid)
            position = parent.bout + 1 if dedans else t.ligne
            taille = e.bout + 1 - e.ligne
            if position > e.ligne:
                position -= taille
            del lignes[e.ligne:e.bout + 1]
            lignes[position:position] = bloc
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": position, "texte": e.texte,
                "tache": parent.texte.split("\n")[0] if parent is not None else "",
                "sorti": not meme_niveau and parent is None}

    def placer(self, chemin: str, ligne: int, texte: str, index: int) -> dict:
        """Met un élément à la place `index` (0 = premier) parmi ceux de son niveau (les tâches,
        ou les sous-tâches de sa tâche) ; une tâche bouge avec ses sous-tâches."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            autres = [x for x in self._freres(self._elements(lignes), e) if x.ligne != e.ligne]
            index = max(0, min(len(autres), int(index)))
            bloc = lignes[e.ligne:e.bout + 1]
            if not autres:
                return {"ligne": e.ligne, "index": 0, "total": 1}
            position = autres[index].ligne if index < len(autres) else autres[-1].bout + 1
            if position > e.ligne:
                position -= len(bloc)
            del lignes[e.ligne:e.bout + 1]
            lignes[position:position] = bloc
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": position, "index": index, "total": len(autres) + 1}

    def supprimer(self, chemin: str, ligne: int, texte: str) -> dict:
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            pieces = [n for x in self._elements(lignes)
                      if e.ligne <= x.ligne <= e.bout for n in x.pieces]
            del lignes[e.ligne:e.bout + 1]          # avec ses sous-tâches
            self._ecrire_lignes(f, lignes, fin)
            for nom in pieces:                       # leurs fichiers : à la corbeille
                self._piece_a_la_corbeille(nom)
        return {"texte": e.texte, "sous": e.sous[1]}

    # ------------------------------------------------------------ pièces jointes
    @property
    def dossier_pieces(self) -> Path:
        return self.racine.parent / DOSSIER_PIECES

    def chemin_piece(self, nom: str) -> Path:
        """Le fichier d'une pièce jointe (seulement dans le dossier des pièces jointes)."""
        nom = str(nom or "")
        if not nom or nom != Path(nom).name or nom.startswith("."):
            raise RefusNote("Pièce jointe inconnue.")
        f = self.dossier_pieces / nom
        if not f.is_file():
            raise RefusNote(f"Le fichier « {nom} » n'est plus dans « {DOSSIER_PIECES} ».")
        return f

    def joindre(self, chemin: str, ligne: int, texte: str, nom: str, donnees: bytes) -> dict:
        """Copie un fichier dans « Pièces jointes » (nom libre, « (2) » si déjà pris) et
        l'attache à l'élément."""
        propre = _INTERDITS_NOM.sub(" ", unicodedata.normalize("NFC", Path(str(nom or "")).name))
        propre = re.sub(r"\s+", " ", propre.replace("[", "(").replace("]", ")")).strip(" .")
        if not propre:
            raise RefusNote("Il faut un nom de fichier.")
        base, point, ext = propre.rpartition(".")
        if not point or not base:
            base, ext = propre, ""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            self.dossier_pieces.mkdir(parents=True, exist_ok=True)
            vers, n = self.dossier_pieces / propre, 2
            while vers.exists():
                vers = self.dossier_pieces / (f"{base} ({n}).{ext}" if ext else f"{base} ({n})")
                n += 1
            provisoire = vers.with_name(vers.name + ".copie")
            provisoire.write_bytes(donnees)
            os.replace(provisoire, vers)
            retrait = _ELEMENT.match(lignes[e.ligne]).group(1)
            lignes[e.ligne:e.fin + 1] = self._bloc(e.texte, e.fait, retrait, e.rappel, e.gid,
                                                   e.priorite, e.pieces + (vers.name,))
            self._ecrire_lignes(f, lignes, fin)
        log.info("Pièce jointe ajoutée : %s", vers.name)
        return {"ligne": e.ligne, "texte": e.texte, "nom": vers.name}

    def retirer_piece(self, chemin: str, ligne: int, texte: str, nom: str) -> dict:
        """Retire une pièce jointe de l'élément ; son fichier va dans la corbeille."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            if nom not in e.pieces:
                raise RefusNote("Cette pièce jointe n'est plus là.")
            retrait = _ELEMENT.match(lignes[e.ligne]).group(1)
            lignes[e.ligne:e.fin + 1] = self._bloc(e.texte, e.fait, retrait, e.rappel, e.gid,
                                                   e.priorite, tuple(n for n in e.pieces if n != nom))
            self._ecrire_lignes(f, lignes, fin)
            self._piece_a_la_corbeille(nom)
        return {"ligne": e.ligne, "texte": e.texte, "nom": nom}

    def _piece_a_la_corbeille(self, nom: str) -> None:
        """Le fichier va dans Corbeille\\Pièces jointes (jamais effacé) ; s'il est encore
        attaché ailleurs (copie à la main), il reste."""
        try:
            f = self.chemin_piece(nom)
        except RefusNote:
            return
        for x in self.listes():
            try:
                if any(nom in e.pieces for e in self._elements(self._lire_lignes(self._fichier(x["chemin"]))[0])):
                    return
            except (RefusNote, OSError):
                continue
        corbeille = self.racine.parent / "Corbeille" / DOSSIER_PIECES
        corbeille.mkdir(parents=True, exist_ok=True)
        vers, n = corbeille / f.name, 2
        while vers.exists():
            vers = corbeille / f"{f.stem} ({n}){f.suffix}"
            n += 1
        os.replace(f, vers)

    def vider_faits(self, chemin: str) -> int:
        """Retire tous les éléments cochés ; renvoie leur nombre."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            elements = self._elements(lignes)
            faits = [e for e in elements if e.fait]
            retirer = {i for e in faits for i in range(e.ligne, e.bout + 1)}   # avec ses sous-tâches
            if faits:
                lignes = [l for i, l in enumerate(lignes) if i not in retirer]
                self._ecrire_lignes(f, lignes, fin)
        return sum(1 for e in elements if e.ligne in retirer)

    @staticmethod
    def _ordonner(suite: list[Element], ordre: str, inverse: bool) -> list[Element]:
        """L'ordre voulu d'une suite de notes (tri stable : à égalité, l'ordre actuel reste).
        - « faits_en_bas » : les cochées en bas (inverse : en haut), le reste ne bouge pas ;
        - « date » : par rappel, le plus proche d'abord (inverse : le plus lointain), celles
          sans rappel ensuite ;
        - « priorite » : haute, normale, basse (inverse : basse d'abord) ; à priorité égale,
          par rappel dans le même sens.
        Pour « date » et « priorite », les cochées restent en bas dans les deux sens."""
        faits = [e for e in suite if e.fait]
        a_faire = [e for e in suite if not e.fait]
        if ordre == "faits_en_bas":
            return faits + a_faire if inverse else a_faire + faits

        def par_date(groupe):
            datees = sorted((e for e in groupe if e.rappel), key=lambda e: e.rappel, reverse=inverse)
            return datees + [e for e in groupe if not e.rappel]

        if ordre == "date":
            return par_date(a_faire) + par_date(faits)

        def par_priorite(groupe):
            rangs = sorted(set(_RANG_PRIORITE.values()), reverse=inverse)
            return [x for r in rangs
                    for x in par_date([e for e in groupe if _RANG_PRIORITE.get(e.priorite, 1) == r])]
        return par_priorite(a_faire) + par_priorite(faits)

    def trier_ou_inverser(self, chemin: str, ordre: str) -> dict:
        """Trie ; si la liste est déjà triée dans ce sens, trie dans l'autre sens (un 2e clic
        sur le même bouton inverse le tri)."""
        n = self.trier(chemin, ordre)
        if n:
            return {"nombre": n, "inverse": False}
        n = self.trier(chemin, ordre, inverse=True)
        return {"nombre": n, "inverse": bool(n)}

    def trier(self, chemin: str, ordre: str = "faits_en_bas", inverse: bool = False) -> int:
        """Trie une liste (voir _ordonner). Le tri se fait dans chaque suite de notes : des
        notes séparées par un titre ou un paragraphe restent de leur côté. Renvoie le nombre
        de notes déplacées."""
        if ordre not in ("faits_en_bas", "date", "priorite"):
            raise RefusNote("Ordre de tri inconnu.")
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            elements = self._elements(lignes)
            enfants: dict[int, list[Element]] = {}
            for e in elements:
                if e.parent is not None:
                    enfants.setdefault(e.parent, []).append(e)
            suites: list[list[Element]] = []
            for e in (x for x in elements if x.parent is None):
                if suites and suites[-1][-1].bout + 1 == e.ligne:
                    suites[-1].append(e)
                else:
                    suites.append([e])
            deplaces = 0
            for suite in reversed(suites):          # de la fin : les numéros restent justes
                triee = self._ordonner(suite, ordre, inverse)
                deplaces += sum(a is not b for a, b in zip(suite, triee))
                bloc = []
                for e in triee:                     # chaque tâche, puis ses sous-tâches triées
                    bloc += lignes[e.ligne:e.fin + 1]
                    sous = enfants.get(e.ligne, [])
                    sous_triees = self._ordonner(sous, ordre, inverse)
                    deplaces += sum(a is not b for a, b in zip(sous, sous_triees))
                    bloc += [l for x in sous_triees for l in lignes[x.ligne:x.fin + 1]]
                lignes[suite[0].ligne:suite[-1].bout + 1] = bloc
            if deplaces:
                self._ecrire_lignes(f, lignes, fin)
        return deplaces

    def renommer_liste(self, chemin: str, nom: str, groupe: str = "") -> dict:
        """Renomme une liste et/ou la range dans un autre groupe (« » = sans groupe)."""
        nom = _nettoyer_nom(nom)
        groupe = _nettoyer_nom(groupe) if str(groupe or "").strip() else ""
        with self._verrou:
            ancien = self._fichier(chemin)
            ancien_chemin = self._chemin(ancien)
            dossier = self.racine.resolve() / groupe if groupe else self.racine.resolve()
            nouveau = dossier / (nom + EXTENSION)
            nouveau_chemin = f"{groupe}/{nom}" if groupe else nom
            if nouveau_chemin == ancien_chemin:
                return {"chemin": nouveau_chemin, "nom": nom}
            # Seule la casse change (« courses » -> « Courses ») : c'est le même fichier.
            if normaliser(nouveau_chemin) != normaliser(ancien_chemin) and any(
                    normaliser(x["chemin"]) == normaliser(nouveau_chemin) for x in self.listes()):
                raise RefusNote(f"La liste « {nouveau_chemin} » existe déjà.")
            dossier.mkdir(parents=True, exist_ok=True)
            os.replace(ancien, nouveau)
            # Le titre « # Ancien nom » suit le nouveau nom ; un autre titre est gardé.
            lignes, fin = self._lire_lignes(nouveau)
            for i, l in enumerate(lignes):
                if l.strip():
                    if l.strip() == f"# {ancien.stem}":
                        lignes[i] = f"# {nom}"
                        self._ecrire_lignes(nouveau, lignes, fin)
                    break
            self._retirer_dossier_vide(ancien.parent)
            self._renommer_dans_ordre(ancien_chemin.rpartition("/")[0], ancien.stem, groupe, nom)
        log.info("Liste renommée : %s -> %s", ancien_chemin, nouveau_chemin)
        return {"chemin": nouveau_chemin, "nom": nom}

    def supprimer_liste(self, chemin: str) -> dict:
        """Supprime une liste : son fichier va dans `Documents\\Nestor\\Corbeille` (on peut
        l'y reprendre à la main), elle quitte l'ordre choisi, un groupe vidé disparaît."""
        with self._verrou:
            f = self._fichier(chemin)
            chemin = self._chemin(f)
            nombre = len(self._elements(self._lire_lignes(f)[0]))
            corbeille = self.racine.parent / "Corbeille"
            corbeille.mkdir(parents=True, exist_ok=True)
            base = f"{chemin.replace('/', ' - ')} ({datetime.now():%Y-%m-%d %Hh%M})"
            vers = corbeille / (base + EXTENSION)
            n = 2
            while vers.exists():
                vers = corbeille / f"{base} {n}{EXTENSION}"
                n += 1
            os.replace(f, vers)
            groupe = chemin.rpartition("/")[0]
            o = self._ordre()
            if f.stem in o["listes"].get(groupe, []):
                o["listes"][groupe].remove(f.stem)
                try:
                    self._enregistrer_ordre(o)
                except OSError:
                    log.exception("Ordre des listes non mis à jour")
            self._retirer_dossier_vide(f.parent)
        log.info("Liste supprimée (mise dans la corbeille) : %s -> %s", chemin, vers)
        return {"chemin": chemin, "nom": f.stem, "nombre": nombre, "corbeille": str(vers)}

    def renommer_groupe(self, groupe: str, nom: str) -> dict:
        nom = _nettoyer_nom(nom)
        racine = self.racine.resolve()
        ancien = (racine / str(groupe or "")).resolve()
        if ancien.parent != racine or not ancien.is_dir() or not str(groupe or "").strip():
            raise RefusNote("Groupe inconnu.")
        nouveau = racine / nom
        if nouveau.name == ancien.name:
            return {"groupe": nom}
        with self._verrou:
            if normaliser(nom) != normaliser(ancien.name) and nouveau.exists():
                raise RefusNote(f"Le groupe « {nom} » existe déjà.")
            os.replace(ancien, nouveau)
            self._renommer_dans_ordre(ancien.name, None, nom, None)
        log.info("Groupe renommé : %s -> %s", ancien.name, nom)
        return {"groupe": nom}

    def _retirer_dossier_vide(self, dossier: Path) -> None:
        """Un groupe dont on a sorti la dernière liste disparaît (jamais le dossier des notes)."""
        try:
            if dossier.resolve() != self.racine.resolve() and not any(dossier.iterdir()):
                dossier.rmdir()
        except OSError:
            pass
