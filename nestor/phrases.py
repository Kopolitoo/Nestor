"""Comprendre une phrase dite (« allume la lumière », « lumière à 30 % »…).

Le texte vient de Vocea (Whisper ou Vosk) : il peut contenir des erreurs. On reste tolérant :
accents et ponctuation ignorés, noms d'appareils comparés de façon approchée.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from .texte import chercher_couleur, normaliser, trouver_pourcentage

MOT_CLE = "nestor"

# Mots qui ne disent rien de l'appareil visé.
_MOTS_VIDES = {
    "le", "la", "les", "l", "du", "de", "des", "d", "un", "une", "au", "aux", "a", "en", "sur",
    "ma", "mon", "mes", "ta", "ton", "tes", "s", "il", "te", "plait", "stp", "merci", "svp",
    "vous", "peux", "pourrais", "tu", "est", "ce", "que", "qu", "et", "moi", "please",
    "prise", "toute", "tout", "maintenant",
}

# Formes du verbe (normalisées, sans accents).
_ALLUMER = ("allume", "allumer", "allumez", "allumes", "rallume", "rallumer", "active",
            "activer", "activez", "demarre", "demarrer", "mets en marche", "met en marche",
            "mettre en marche", "branche", "brancher")
_ETEINDRE = ("eteins", "eteint", "eteindre", "eteignez", "etein", "coupe", "couper", "coupez",
             "desactive", "desactiver", "arrete", "arreter", "arretez", "debranche",
             "debrancher")
_PLUS = ("monte", "monter", "augmente", "augmenter", "plus fort", "plus de lumiere",
         "eclaire plus")
_MOINS = ("baisse", "baisser", "diminue", "diminuer", "tamise", "tamiser", "moins fort",
          "moins de lumiere")
_CONSO = ("consomme", "consommation", "consomment", "watts", "watt", "puissance")
_IMPRESSION = ("impression", "imprime", "imprimante", "imprimantes")
# « est-ce que » seul ne suffit pas : « est-ce que tu peux allumer la télé » est une demande.
_QUESTION_ETAT = ("est allume", "est allumee", "est eteint", "est eteinte", "sont allumes",
                  "sont allumees", "sont eteints", "sont eteintes", "etat de", "etat du")
_MAX = ("au maximum", "au max", "a fond", "a cent", "maximum", "pleine puissance")
_MIN = ("au minimum", "au min", "minimum", "veilleuse", "tout doucement")


@dataclass
class Intention:
    action: str                   # allumer, eteindre, luminosite, couleur, blanc, consommation,
                                  # etat, impression
    cible: str | None = None      # slug de l'appareil ou de l'imprimante (None = celui par défaut)
    valeur: object = None


def _contient(texte: str, formes) -> bool:
    return any(re.search(rf"\b{f}\b", texte) for f in formes)


def _retirer(texte: str, formes) -> str:
    for f in sorted(formes, key=len, reverse=True):
        texte = re.sub(rf"\b{f}\b", " ", texte)
    return texte


class Comprehension:
    """Connaît les noms des appareils et transforme une phrase en `Intention`."""

    def __init__(self, noms: dict[str, list[str]], ampoule: str | None = None,
                 imprimantes: dict[str, list[str]] | None = None,
                 ampoules: set[str] | None = None):
        """noms : slug -> [nom, alias…] des appareils ; ampoule : slug de l'ampoule par
        défaut ; imprimantes : slug -> [nom, alias…] ; ampoules : slugs de toutes les ampoules
        (« salon à 20 % » règle la lampe du salon)."""
        self.noms = {s: [normaliser(n) for n in liste] for s, liste in noms.items()}
        self.ampoule = ampoule
        self.ampoules = set(ampoules or ()) | ({ampoule} if ampoule else set())
        self.imprimantes = {s: [normaliser(n) for n in liste]
                            for s, liste in (imprimantes or {}).items()}

    # ---------------------------------------------------------- appareil visé
    @staticmethod
    def _chercher(reste: str, catalogue: dict[str, list[str]]) -> str | None:
        # 1. Un nom (ou alias) présent tel quel : le plus long gagne (« lampe du salon » avant
        #    « lampe »). Cherché avant de retirer les petits mots, qui font partie de certains
        #    noms (« du »).
        trouves = [(len(n), s) for s, noms in catalogue.items() for n in noms
                   if n and re.search(rf"\b{re.escape(n)}\b", reste)]
        if trouves:
            return max(trouves)[1]
        reste = " ".join(m for m in reste.split() if m not in _MOTS_VIDES)
        if not reste:
            return None
        # 2. Comparaison approchée (erreurs de reconnaissance : « télévisions », « lumieres »).
        mots = reste.split()
        meilleur, score_max = None, 0.0
        for s, noms in catalogue.items():
            for n in noms:
                taille = len(n.split())
                for i in range(len(mots) - taille + 1):
                    morceau = " ".join(mots[i:i + taille])
                    score = difflib.SequenceMatcher(None, n, morceau).ratio()
                    if score > score_max:
                        meilleur, score_max = s, score
        return meilleur if score_max >= 0.75 else None

    def appareil(self, reste: str) -> str | None:
        return self._chercher(reste, self.noms)

    def imprimante(self, reste: str) -> str | None:
        return self._chercher(reste, self.imprimantes)

    # ---------------------------------------------------------- phrase
    def comprendre(self, phrase: str) -> Intention | None:
        t = normaliser(phrase)
        if t.startswith(MOT_CLE + " "):
            t = t[len(MOT_CLE) + 1:]
        if not t:
            return None

        # Imprimante : « où en est l'impression », « état de l'imprimante ».
        if (_contient(t, _IMPRESSION) and not _contient(t, _ALLUMER + _ETEINDRE)
                and not _contient(t, _CONSO)):
            return Intention("impression", self.imprimante(t))

        # Consommation : « combien consomme la télé ».
        if _contient(t, _CONSO):
            return Intention("consommation", self.appareil(_retirer(t, _CONSO + ("combien",))))

        # Question : « est-ce que la télé est allumée ? » (avant « allumer » : « est allumé »
        # contient le mot « allume »).
        if _contient(t, _QUESTION_ETAT):
            cible = self.appareil(_retirer(t, _QUESTION_ETAT))
            return Intention("etat", cible) if cible else None

        allumer, eteindre = _contient(t, _ALLUMER), _contient(t, _ETEINDRE)
        cible = self.appareil(_retirer(t, _ALLUMER + _ETEINDRE + _PLUS + _MOINS + _MAX + _MIN))

        # Réglages de l'ampoule : couleur, blanc, luminosité.
        cible_lum = cible or self.ampoule
        couleur = chercher_couleur(t)
        if couleur and not eteindre:
            # Le nom dit (« jaune », « blanc chaud ») : Nestor le traduit et le répète.
            return Intention("couleur", cible_lum, couleur[2])
        if not eteindre:
            if _contient(t, _MAX):
                return Intention("luminosite", cible_lum, 100)
            if _contient(t, _MIN):
                return Intention("luminosite", cible_lum, 10)
            pourcent = trouver_pourcentage(t)
            if pourcent is not None and (cible is None or cible in self.ampoules):
                return Intention("luminosite", cible_lum, pourcent)
            if _contient(t, _PLUS):
                return Intention("luminosite", cible_lum, "+")
            if _contient(t, _MOINS):
                return Intention("luminosite", cible_lum, "-")

        if allumer and not eteindre:
            return Intention("allumer", cible) if cible else None
        if eteindre:
            return Intention("eteindre", cible) if cible else None
        return None
