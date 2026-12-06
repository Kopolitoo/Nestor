"""Outils de texte : normalisation des phrases dites, nombres en lettres, couleurs."""

from __future__ import annotations

import re
import unicodedata


def sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFD", texte)
    return "".join(c for c in decompose if unicodedata.category(c) != "Mn")


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, sans ponctuation (sauf % et chiffres), espaces simples.

    « Allume la Lumière ! » -> « allume la lumiere ».
    L'apostrophe devient une espace : « l'imprimante » -> « l imprimante ».
    """
    t = sans_accents(texte.lower())
    t = t.replace("’", "'").replace("'", " ").replace("-", " ")
    t = re.sub(r"[^a-z0-9% ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def slug(nom: str) -> str:
    """Nom utilisable dans une adresse : « table basse » -> « table-basse »."""
    return normaliser(nom).replace(" ", "-")


# ---------------------------------------------------------------- nombres

_UNITES = {
    "zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
    "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13,
    "quatorze": 14, "quinze": 15, "seize": 16,
}
_DIZAINES = {
    "vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50,
    "soixante": 60, "septante": 70, "huitante": 80, "octante": 80, "nonante": 90,
}


def nombre_en_lettres(mots: list[str]) -> tuple[int | None, int]:
    """Lit un nombre de 0 à 100 écrit en lettres au début de `mots`.

    Renvoie (valeur, nombre de mots utilisés), ou (None, 0).
    « soixante et onze » -> 71, « quatre vingt dix » -> 90, « cent » -> 100.
    """
    i = 0
    total = None

    def mot(k):
        return mots[k] if k < len(mots) else ""

    if mot(i) == "cent":
        return 100, 1
    if mot(i) == "quatre" and mot(i + 1) in ("vingt", "vingts"):
        total, i = 80, i + 2
    elif mot(i) in _DIZAINES:
        total, i = _DIZAINES[mot(i)], i + 1
    elif mot(i) in _UNITES:
        return _UNITES[mot(i)], 1
    else:
        return None, 0

    if mot(i) == "et" and mot(i + 1) in ("un", "une", "onze"):
        total += _UNITES[mot(i + 1)]
        i += 2
    elif mot(i) in _UNITES and mot(i) not in ("zero",):
        # soixante dix -> 70, quatre vingt dix -> 90, vingt deux -> 22
        ajout = _UNITES[mot(i)]
        total += ajout
        i += 1
        # soixante dix sept -> 77, quatre vingt dix neuf -> 99
        if ajout == 10 and mot(i) in ("sept", "huit", "neuf"):
            total += _UNITES[mot(i)]
            i += 1
    return total, i


def trouver_pourcentage(texte_normalise: str) -> int | None:
    """Trouve un nombre de 0 à 100 dans la phrase : « 30 % », « 30 pour cent », « trente »."""
    # \b après les chiffres : « 3d » (la prise 3D) n'est pas un nombre.
    m = re.search(r"\b(\d{1,3})\b\s*(%|pour cent|pourcent)?", texte_normalise)
    if m:
        valeur = int(m.group(1))
        return valeur if 0 <= valeur <= 100 else None
    mots = texte_normalise.split()
    for k in range(len(mots)):
        valeur, n = nombre_en_lettres(mots[k:])
        if valeur is not None:
            return valeur
    return None


# ---------------------------------------------------------------- couleurs

# Noms dits -> (rouge, vert, bleu). Les clés sont normalisées (sans accents).
COULEURS = {
    "rouge": (255, 0, 0),
    "orange": (255, 110, 0),
    "jaune": (255, 210, 0),
    "vert": (0, 255, 0),
    "verte": (0, 255, 0),
    "turquoise": (0, 255, 180),
    "cyan": (0, 255, 255),
    "bleu": (0, 60, 255),
    "bleue": (0, 60, 255),
    "bleu ciel": (80, 170, 255),
    "violet": (140, 0, 255),
    "violette": (140, 0, 255),
    "mauve": (190, 100, 255),
    "rose": (255, 60, 150),
    "magenta": (255, 0, 255),
}

# Blancs : (nom dit, température en % : 0 = chaud, 100 = froid)
BLANCS = {
    "blanc": 50,
    "blanche": 50,
    "blanc chaud": 0,
    "chaud": 0,
    "chaude": 0,
    "blanc froid": 100,
    "froid": 100,
    "froide": 100,
    "normal": 50,
    "normale": 50,
}


# Nom à dire dans la réponse (« lumière blanche » -> « Lumière en blanc. »).
AFFICHAGE_COULEUR = {
    "verte": "vert", "bleue": "bleu", "violette": "violet", "blanche": "blanc",
    "chaud": "blanc chaud", "chaude": "blanc chaud", "froid": "blanc froid",
    "froide": "blanc froid", "normal": "blanc", "normale": "blanc",
}


def nom_couleur(nom_normalise: str) -> str:
    """Nom lisible : accents remis pour les rares noms qui en ont (aucun pour l'instant)."""
    return AFFICHAGE_COULEUR.get(nom_normalise, nom_normalise)


def chercher_couleur(texte_normalise: str) -> tuple[str, object, str] | None:
    """Renvoie (genre, valeur, nom dit) : ("couleur", (r, g, b), "jaune") ou
    ("blanc", temperature%, "blanc chaud"), ou None.

    Les noms les plus longs passent d'abord (« bleu ciel » avant « bleu »).
    """
    candidats = [(nom, "couleur", rgb) for nom, rgb in COULEURS.items()]
    candidats += [(nom, "blanc", t) for nom, t in BLANCS.items()]
    candidats.sort(key=lambda c: -len(c[0]))
    for nom, genre, valeur in candidats:
        if re.search(rf"\b{nom}\b", texte_normalise):
            return genre, valeur, nom
    return None


def trouver_couleur(texte_normalise: str) -> tuple[str, object] | None:
    """Comme chercher_couleur, sans le nom : ("couleur", (r, g, b)) ou ("blanc", t)."""
    trouve = chercher_couleur(texte_normalise)
    return trouve[:2] if trouve else None
