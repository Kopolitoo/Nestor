"""Comprendre une date dite en français : « demain à 10 heures », « lundi prochain »,
« dans 2 heures », « le 15 décembre à 14 h 30 », « ce soir ».

Sans bibliothèque : une petite grammaire suffit pour ce qu'on dit à un assistant. La phrase
doit être comprise EN ENTIER (sinon None) : on ne devine pas une date à partir d'un morceau.
Sans heure dite, le rappel est à HEURE_PAR_DEFAUT (9 h).
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from .texte import normaliser

HEURE_PAR_DEFAUT = time(9, 0)
MOMENTS = {"matin": time(9, 0), "midi": time(12, 0), "apresmidi": time(14, 0),
           "soir": time(19, 0), "soiree": time(19, 0), "nuit": time(21, 0), "minuit": time(0, 0)}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre",
        "octobre", "novembre", "decembre"]
_NOMBRES = {"zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
            "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13,
            "quatorze": 14, "quinze": 15, "seize": 16, "dix sept": 17, "dix huit": 18,
            "dix neuf": 19, "vingt": 20, "vingt et un": 21, "vingt deux": 22, "vingt trois": 23,
            "vingt quatre": 24, "vingt cinq": 25, "vingt six": 26, "vingt sept": 27,
            "vingt huit": 28, "vingt neuf": 29, "trente": 30, "trente et un": 31,
            "quarante": 40, "quarante cinq": 45, "cinquante": 50, "premier": 1}
_UNITES = {"minute": 1, "minutes": 1, "min": 1, "heure": 60, "heures": 60, "h": 60,
           "jour": 1440, "jours": 1440, "semaine": 10080, "semaines": 10080}


def _nombres_en_chiffres(t: str) -> str:
    """« dix heures et demie » -> « 10 heures et demie » (les plus longs d'abord)."""
    for mot in sorted(_NOMBRES, key=len, reverse=True):
        t = re.sub(rf"\b{mot}\b", str(_NOMBRES[mot]), t)
    return t


def _preparer(texte: str) -> str:
    # « 14:30 », « 14h30 », « 15/12 » : à garder avant la simplification (qui ôte « : » et « / »).
    t = str(texte or "").lower()
    t = re.sub(r"(\d{1,2})\s*[:h]\s*(\d{2})\b", r"\1 h \2", t)
    t = re.sub(r"(\d{1,2})\s*h\b", r"\1 h", t)
    t = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b",
               lambda m: f"{m.group(1)} {MOIS[int(m.group(2)) - 1] if 1 <= int(m.group(2)) <= 12 else 'x'}"
                         + (f" {m.group(3)}" if m.group(3) else ""), t)
    t = normaliser(t)
    for avant, apres in (("un quart d heure", "15 minutes"), ("quart d heure", "15 minutes"),
                         ("une demi heure", "30 minutes"), ("demi heure", "30 minutes"),
                         ("apres midi", "apresmidi")):
        t = t.replace(avant, apres)
    t = re.sub(r"\b1er\b", "1", t)
    t = _nombres_en_chiffres(t)
    return re.sub(r"\s+", " ", t).strip()


def _heure(t: str) -> tuple[time | None, str]:
    """Cherche une heure (« à 10 h 30 », « 10 heures et quart », « midi ») ; renvoie l'heure
    et le texte sans elle."""
    m = re.search(r"(?:\b(?:a|vers|pour)\s+)?\b(\d{1,2})\s*(?:heures?|h)\b\s*"
                  r"(?:(\d{1,2})\b(?:\s*minutes?)?|et\s+(demie?|quart)|moins\s+le\s+quart)?", t)
    if m:
        h, mn = int(m.group(1)), 0
        if m.group(2):
            mn = int(m.group(2))
        elif m.group(3):
            mn = 30 if m.group(3).startswith("demi") else 15
        elif "moins le quart" in m.group(0):
            h, mn = h - 1, 45
        if 0 <= h <= 23 and 0 <= mn <= 59:
            reste = (t[:m.start()] + " " + t[m.end():]).strip()
            # « 8 heures du soir » -> 20 h
            if h < 12 and re.match(r"^(?:du|de l)\s+(?:soir|apresmidi)\b", reste):
                h += 12
                reste = re.sub(r"^(?:du|de l)\s+(?:soir|apresmidi)\b", "", reste).strip()
            elif re.match(r"^du\s+matin\b", reste):
                reste = re.sub(r"^du\s+matin\b", "", reste).strip()
            return time(h, mn), re.sub(r"\s+", " ", reste)
    for mot in ("a midi", "a minuit", "midi", "minuit"):
        if re.search(rf"\b{mot}\b", t):
            return MOMENTS[mot.split()[-1]], re.sub(rf"\b{mot}\b", "", t).strip()
    return None, t


def comprendre(texte: str, maintenant: datetime | None = None) -> datetime | None:
    """La date et l'heure dites, ou None si la phrase n'est pas comprise en entier."""
    return analyser(texte, maintenant)[0]


def analyser(texte: str, maintenant: datetime | None = None) -> tuple[datetime | None, bool]:
    """Comme comprendre, et dit si une heure a été dite (« mardi » : non, « mardi soir » : oui)."""
    maintenant = (maintenant or datetime.now()).replace(second=0, microsecond=0)
    t = _preparer(texte)
    if not t:
        return None, False

    # « dans 2 heures », « dans 20 minutes », « dans 3 jours », « dans 1 semaine »
    m = re.fullmatch(r"dans (\d+) (minutes?|min|heures?|h|jours?|semaines?)", t)
    if m:
        return maintenant + timedelta(minutes=int(m.group(1)) * _UNITES[m.group(2)]),             _UNITES[m.group(2)] < 1440
    m = re.fullmatch(r"dans (\d+) (heures?|h) (?:et )?(\d+)(?: minutes?)?", t)
    if m:
        return maintenant + timedelta(hours=int(m.group(1)), minutes=int(m.group(3))), True
    m = re.fullmatch(r"dans (\d+) (?:heures?|h) et demie?", t)
    if m:
        return maintenant + timedelta(hours=int(m.group(1)), minutes=30), True

    heure, reste = _heure(t)
    reste = re.sub(r"^(?:le|ce|cette|cet)\s+", "", reste).strip()
    jour: date | None = None
    moment: time | None = None

    # moment de la journée à la fin : « demain matin », « lundi soir », « ce soir »
    for nom in sorted(MOMENTS, key=len, reverse=True):
        if reste == nom or reste.endswith(" " + nom):
            moment = MOMENTS[nom]
            reste = reste[:-len(nom)].strip()
            break
    reste = re.sub(r"\s+(?:a|vers)$", "", reste).strip()

    if reste in ("", "aujourd hui"):
        jour = maintenant.date()
    elif reste == "demain":
        jour = maintenant.date() + timedelta(days=1)
    elif reste in ("apres demain",):
        jour = maintenant.date() + timedelta(days=2)
    elif reste in ("la semaine prochaine",):
        jour = maintenant.date() + timedelta(days=7 - maintenant.weekday())
    else:
        m = re.fullmatch(rf"({'|'.join(JOURS)})(?: (prochain))?", reste)
        if m:
            ecart = (JOURS.index(m.group(1)) - maintenant.weekday()) % 7
            if ecart == 0 or m.group(2):
                ecart = ecart or 7
            jour = maintenant.date() + timedelta(days=ecart)
        else:
            m = re.fullmatch(rf"(?:(?:{'|'.join(JOURS)}) )?(\d{{1,2}})(?: ({'|'.join(MOIS)}))?(?: (\d{{4}}))?",
                             reste)
            if not m:
                return None, False
            j = int(m.group(1))
            mois = MOIS.index(m.group(2)) + 1 if m.group(2) else maintenant.month
            annee = int(m.group(3)) if m.group(3) else maintenant.year
            try:
                jour = date(annee, mois, j)
            except ValueError:
                return None, False
            if not m.group(3) and jour < maintenant.date():
                # « le 3 » quand on est le 20 : le mois prochain ; « le 3 janvier » : l'an prochain
                try:
                    jour = (date(annee + 1, mois, j) if m.group(2)
                            else date(annee + (mois == 12), mois % 12 + 1, j))
                except ValueError:
                    return None, False

    quand = heure or moment
    if quand is None:
        if jour == maintenant.date() and not reste:
            return None, False          # rien de dit : pas une date
        quand = HEURE_PAR_DEFAUT
    resultat = datetime.combine(jour, quand)
    if resultat < maintenant and jour == maintenant.date() and heure is not None and not reste:
        resultat += timedelta(days=1)   # « à 8 heures » dit à 10 h : demain matin
    return resultat, (heure or moment) is not None


def extraire(texte: str, maintenant: datetime | None = None) -> tuple[str, datetime | None]:
    """« appeler le déménageur demain à 10 heures » -> (« appeler le déménageur », date) :
    la plus longue fin de phrase qui est une date."""
    return extraire_detail(texte, maintenant)[:2]


def extraire_detail(texte: str, maintenant: datetime | None = None,
                    debut: int = 1) -> tuple[str, datetime | None, bool]:
    """Comme extraire, et dit si une heure a été dite. `debut` = 0 : la phrase entière peut
    être une date (le nom est alors vide)."""
    mots = str(texte or "").split()
    for i in range(debut, len(mots)):
        quand, heure_dite = analyser(" ".join(mots[i:]), maintenant)
        if quand is not None:
            return " ".join(mots[:i]).strip(" ,;:.!?…"), quand, heure_dite
    return str(texte or "").strip(" ,;:.!?…"), None, False


_JOURS_AFFICHES = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MOIS_AFFICHES = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
                  "septembre", "octobre", "novembre", "décembre"]


def dire(quand: datetime, maintenant: datetime | None = None) -> str:
    """« demain (lundi 7 décembre) à 10 h » ; « aujourd'hui à 14 h 30 »."""
    maintenant = maintenant or datetime.now()
    ecart = (quand.date() - maintenant.date()).days
    jour = f"{_JOURS_AFFICHES[quand.weekday()]} {quand.day} {_MOIS_AFFICHES[quand.month - 1]}"
    if quand.year != maintenant.year:
        jour += f" {quand.year}"
    if ecart == 0:
        jour = "aujourd'hui"
    elif ecart == 1:
        jour = f"demain ({jour})"
    heure = f"{quand.hour} h" + (f" {quand.minute:02d}" if quand.minute else "")
    return f"{jour} à {heure}"
