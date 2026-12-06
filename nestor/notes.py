"""Notes et listes : de simples fichiers Markdown dans le dossier de l'utilisateur.

    Documents\\Nestor\\Notes\\Courses.md
    Documents\\Nestor\\Notes\\Projets\\Vocea.md      (un sous-dossier = un groupe de listes)

Une liste est un fichier .md ; ses éléments sont les lignes « - [ ] texte » (à faire) et
« - [x] texte » (fait). Tout le reste du fichier (titre, paragraphes, lignes ajoutées à la
main) est gardé tel quel : on peut ouvrir et modifier les fichiers avec n'importe quel éditeur,
et Claude peut les lire. Rien n'est gardé en mémoire : chaque demande relit le fichier.

Un élément est désigné par son numéro de ligne ET son texte : si le fichier a changé entre-temps
(modifié à la main, ou par la voix), l'ordre est refusé au lieu de toucher la mauvaise ligne.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .texte import normaliser

log = logging.getLogger("nestor.notes")

EXTENSION = ".md"
LONGUEUR_NOM_MAX = 60
LONGUEUR_TEXTE_MAX = 500
_ELEMENT = re.compile(r"^(\s*)[-*+] \[( |x|X)\] ?(.*)$")
_INTERDITS_NOM = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Listes créées la première fois (dossier de notes absent) : celles dont l'utilisateur a parlé.
LISTES_DE_DEPART = ("Courses", "Déménagement", "Perso", "Idées", "3D", "Électronique",
                    "Projets/Vocea", "Projets/Prunel", "Projets/Nestor")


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
    texte: str
    fait: bool

    def en_dict(self) -> dict:
        return {"ligne": self.ligne, "texte": self.texte, "fait": self.fait}


def _nettoyer_nom(nom: str) -> str:
    nom = unicodedata.normalize("NFC", _INTERDITS_NOM.sub(" ", str(nom or "")))
    nom = re.sub(r"\s+", " ", nom).strip(" .")
    if not nom:
        raise RefusNote("Il faut un nom.")
    if len(nom) > LONGUEUR_NOM_MAX:
        raise RefusNote(f"Nom trop long ({LONGUEUR_NOM_MAX} caractères au plus).")
    return nom[0].upper() + nom[1:]


def _nettoyer_texte(texte: str) -> str:
    texte = re.sub(r"\s+", " ", str(texte or "")).strip()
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
        for i, l in enumerate(lignes):
            m = _ELEMENT.match(l)
            if m and m.group(3).strip():
                elements.append(Element(i, m.group(3).strip(), m.group(2) != " "))
        return elements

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
        resultat.sort(key=lambda x: (x["groupe"] != "", normaliser(x["groupe"]),
                                     normaliser(x["nom"])))
        return resultat

    def lire(self, chemin: str) -> dict:
        f = self._fichier(chemin)
        lignes, _ = self._lire_lignes(f)
        return {"chemin": self._chemin(f), "nom": f.stem,
                "elements": [e.en_dict() for e in self._elements(lignes)]}

    def trouver_liste(self, nom_dit: str) -> str | None:
        """Le chemin d'une liste à partir d'un nom dit (« les courses », « Vocea »)."""
        voulu = normaliser(nom_dit)
        for article in ("les ", "la ", "le ", "l ", "mes ", "ma ", "mon "):
            if voulu.startswith(article):
                voulu = voulu[len(article):]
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

    def ajouter(self, chemin: str, texte: str) -> dict:
        texte = _nettoyer_texte(texte)
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            elements = self._elements(lignes)
            # Après le dernier élément ; sinon à la fin (en ôtant les lignes vides de la fin).
            if elements:
                position = elements[-1].ligne + 1
            else:
                while lignes and not lignes[-1].strip():
                    lignes.pop()
                lignes.append("")
                position = len(lignes)
            lignes.insert(position, f"- [ ] {texte}")
            if lignes[-1] != "":
                lignes.append("")
            self._ecrire_lignes(f, lignes, fin)
        return {"chemin": self._chemin(f), "nom": f.stem, "texte": texte}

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
            m = _ELEMENT.match(lignes[e.ligne])
            lignes[e.ligne] = f"{m.group(1)}- [{'x' if fait else ' '}] {e.texte}"
            self._ecrire_lignes(f, lignes, fin)
        return {"ligne": e.ligne, "texte": e.texte, "fait": bool(fait)}

    def supprimer(self, chemin: str, ligne: int, texte: str) -> dict:
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            e = self._element(lignes, int(ligne), texte)
            del lignes[e.ligne]
            self._ecrire_lignes(f, lignes, fin)
        return {"texte": e.texte}

    def vider_faits(self, chemin: str) -> int:
        """Retire tous les éléments cochés ; renvoie leur nombre."""
        with self._verrou:
            f = self._fichier(chemin)
            lignes, fin = self._lire_lignes(f)
            faits = {e.ligne for e in self._elements(lignes) if e.fait}
            if faits:
                lignes = [l for i, l in enumerate(lignes) if i not in faits]
                self._ecrire_lignes(f, lignes, fin)
        return len(faits)
