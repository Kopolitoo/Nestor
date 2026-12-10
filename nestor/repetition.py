"""Rendez-vous répétés : la règle de répétition, comme dans Google Agenda (RRULE, RFC 5545).

Nestor en comprend la partie utile : chaque jour / semaine / mois / année, tous les N,
certains jours de la semaine (« BYDAY=MO,TH », « 2TU » = 2e mardi, « -1FR » = dernier
vendredi), certains jours du mois, certains mois, et une fin (UNTIL, une date ; COUNT, un
nombre de fois). Dans le fichier de l'agenda, la règle est écrite sans « RRULE: » :

    - 2026-01-13 08:00-09:00 Kiné
      Répétition : FREQ=WEEKLY;BYDAY=TU
      Sauf : 2026-12-22 08:00, 2026-12-29 08:00

Les dates de fin et les jours retirés sont en heure locale.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterator

JOURS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
NOMS_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
NOMS_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
             "septembre", "octobre", "novembre", "décembre"]
_FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
_JOUR = re.compile(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")
_FIN_JOURNEE = time(23, 59, 59)
MAX_PERIODES = 50000            # garde-fou


class RegleInconnue(ValueError):
    """Règle que Nestor ne sait pas dérouler (elle est gardée telle quelle)."""


@dataclass(frozen=True)
class Regle:
    freq: str                                       # DAILY, WEEKLY, MONTHLY, YEARLY
    intervalle: int = 1
    jours: tuple[tuple[int, int], ...] = ()         # (rang, jour 0 = lundi) ; rang 0 : chaque
    jours_du_mois: tuple[int, ...] = ()             # 1..31, ou -1 = dernier
    mois: tuple[int, ...] = ()                      # 1..12
    compte: int | None = None                       # COUNT (la 1re fois comprise)
    jusqu_au: datetime | None = None                # UNTIL, compris, heure locale
    debut_semaine: int = 0                          # WKST (0 = lundi)

    # ------------------------------------------------------------ texte
    @classmethod
    def lire(cls, texte: str) -> "Regle":
        texte = str(texte or "").strip()
        if texte.upper().startswith("RRULE:"):
            texte = texte[6:]
        champs = {}
        for morceau in texte.split(";"):
            if not morceau.strip():
                continue
            cle, _, valeur = morceau.partition("=")
            champs[cle.strip().upper()] = valeur.strip().upper()
        freq = champs.pop("FREQ", "")
        if freq not in _FREQS:
            raise RegleInconnue(f"Fréquence non gérée : {freq or '(aucune)'}")
        try:
            intervalle = int(champs.pop("INTERVAL", "1"))
            compte = int(champs["COUNT"]) if "COUNT" in champs else None
            champs.pop("COUNT", None)
            jours = []
            for j in filter(None, champs.pop("BYDAY", "").split(",")):
                m = _JOUR.match(j)
                if not m:
                    raise RegleInconnue(f"Jour non compris : {j}")
                jours.append((int(m.group(1) or 0), JOURS.index(m.group(2))))
            jours_du_mois = tuple(int(x) for x in filter(None, champs.pop("BYMONTHDAY", "").split(",")))
            mois = tuple(int(x) for x in filter(None, champs.pop("BYMONTH", "").split(",")))
            wkst = champs.pop("WKST", "MO")
            debut_semaine = JOURS.index(wkst) if wkst in JOURS else 0
            jusqu_au = _lire_until(champs.pop("UNTIL")) if "UNTIL" in champs else None
        except (ValueError, IndexError) as ex:
            if isinstance(ex, RegleInconnue):
                raise
            raise RegleInconnue(f"Règle non comprise : {texte}") from ex
        if champs:
            raise RegleInconnue("Non géré : " + ", ".join(sorted(champs)))
        if intervalle < 1 or (compte is not None and compte < 1):
            raise RegleInconnue(f"Règle non comprise : {texte}")
        if any(not (1 <= abs(d) <= 31) for d in jours_du_mois) or any(not 1 <= m <= 12 for m in mois):
            raise RegleInconnue(f"Règle non comprise : {texte}")
        if any(r and freq not in ("MONTHLY", "YEARLY") for r, _ in jours):
            raise RegleInconnue("Rang de jour seulement chaque mois ou chaque année")
        if freq == "YEARLY" and any(r for r, _ in jours) and not mois:
            raise RegleInconnue("Rang de jour dans l'année non géré")
        jours.sort(key=lambda x: (x[1], x[0]))      # même règle, même texte
        return cls(freq, intervalle, tuple(jours), jours_du_mois, mois, compte, jusqu_au,
                   debut_semaine)

    def __str__(self) -> str:
        """Forme écrite dans le fichier (toujours la même pour une même règle)."""
        p = [f"FREQ={self.freq}"]
        if self.intervalle != 1:
            p.append(f"INTERVAL={self.intervalle}")
        if self.jours:
            p.append("BYDAY=" + ",".join((str(r) if r else "") + JOURS[j] for r, j in self.jours))
        if self.jours_du_mois:
            p.append("BYMONTHDAY=" + ",".join(map(str, self.jours_du_mois)))
        if self.mois:
            p.append("BYMONTH=" + ",".join(map(str, self.mois)))
        if self.debut_semaine:
            p.append("WKST=" + JOURS[self.debut_semaine])
        if self.compte is not None:
            p.append(f"COUNT={self.compte}")
        if self.jusqu_au is not None:
            u = self.jusqu_au
            p.append("UNTIL=" + (f"{u:%Y%m%d}" if u.time() == _FIN_JOURNEE else f"{u:%Y%m%dT%H%M%S}"))
        return ";".join(p)

    def pour_google(self, journee: bool) -> str:
        """« RRULE:… » pour Google : UNTIL en date (journée entière) ou en UTC."""
        r = str(replace(self, jusqu_au=None))
        if self.jusqu_au is not None:
            u = self.jusqu_au
            r += ";UNTIL=" + (f"{u:%Y%m%d}" if journee else
                              u.astimezone().astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        return "RRULE:" + r

    # ------------------------------------------------------------ déroulement
    def occurrences(self, debut: datetime) -> Iterator[datetime]:
        """Les débuts des occurrences, dans l'ordre, à partir de `debut` (toujours la 1re)."""
        n = 0
        dernier = None
        for d in self._candidats(debut):
            if d < debut or d == dernier:
                continue
            if self.jusqu_au is not None and d > self.jusqu_au:
                return
            yield d
            dernier = d
            n += 1
            if self.compte is not None and n >= self.compte:
                return

    def _candidats(self, debut: datetime) -> Iterator[datetime]:
        yield debut
        h = debut.time()
        j0 = debut.date()
        for k in range(MAX_PERIODES):
            pas = k * self.intervalle
            if self.freq == "DAILY":
                jours = [j0 + timedelta(days=pas)]
                jours = [j for j in jours if self._garde(j)]
            elif self.freq == "WEEKLY":
                lundi = j0 - timedelta(days=(j0.weekday() - self.debut_semaine) % 7) + timedelta(weeks=pas)
                semaine = [j for _, j in self.jours] or [j0.weekday()]
                jours = sorted(lundi + timedelta(days=(j - self.debut_semaine) % 7) for j in semaine)
                jours = [j for j in jours if self._garde(j, avec_jours=False)]
            elif self.freq == "MONTHLY":
                a, m = divmod(j0.month - 1 + pas, 12)
                jours = self._dans_mois(j0.year + a, m + 1, j0)
            else:
                annee = j0.year + pas
                if annee > 9999:
                    return
                jours = []
                for m in (self.mois or (j0.month,)):
                    jours += self._dans_mois(annee, m, j0, annuel=True)
                jours.sort()
            for j in jours:
                yield datetime.combine(j, h)
            if jours and self.jusqu_au is not None and datetime.combine(jours[-1], h) > self.jusqu_au:
                return

    def _garde(self, j: date, avec_jours: bool = True) -> bool:
        if self.mois and j.month not in self.mois:
            return False
        if avec_jours and self.jours and j.weekday() not in [x for _, x in self.jours]:
            return False
        if self.jours_du_mois and not any(_jour_du_mois(j.year, j.month, d) == j.day
                                          for d in self.jours_du_mois):
            return False
        return True

    def _dans_mois(self, annee: int, mois: int, j0: date, annuel: bool = False) -> list[date]:
        if annuel is False and self.mois and mois not in self.mois:
            return []
        if self.jours_du_mois:
            jours = [_jour_du_mois(annee, mois, d) for d in self.jours_du_mois]
            jours = [date(annee, mois, d) for d in jours if d]
            if self.jours:
                jours = [j for j in jours if j.weekday() in [x for _, x in self.jours]]
            return sorted(set(jours))
        if self.jours:
            out = []
            for rang, jour in self.jours:
                tous = [date(annee, mois, d) for d in range(1, _nb_jours(annee, mois) + 1)
                        if date(annee, mois, d).weekday() == jour]
                if rang == 0:
                    out += tous
                elif 0 < rang <= len(tous):
                    out.append(tous[rang - 1])
                elif 0 < -rang <= len(tous):
                    out.append(tous[rang])
            return sorted(set(out))
        d = _jour_du_mois(annee, mois, j0.day)        # le 31 : pas les mois de 30 jours
        return [date(annee, mois, d)] if d else []


def _nb_jours(annee: int, mois: int) -> int:
    suivant = date(annee + mois // 12, mois % 12 + 1, 1)
    return (suivant - timedelta(days=1)).day


def _jour_du_mois(annee: int, mois: int, d: int) -> int | None:
    n = _nb_jours(annee, mois)
    j = d if d > 0 else n + 1 + d
    return j if 1 <= j <= n else None


def _lire_until(v: str) -> datetime:
    v = v.strip().upper()
    if re.fullmatch(r"\d{8}", v):
        return datetime.combine(datetime.strptime(v, "%Y%m%d").date(), _FIN_JOURNEE)
    if v.endswith("Z"):
        d = datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        return d.astimezone().replace(tzinfo=None)
    return datetime.strptime(v, "%Y%m%dT%H%M%S")


def normaliser(texte: str) -> str:
    """La forme de fichier d'une règle ; une règle non gérée est gardée telle quelle."""
    texte = str(texte or "").strip()
    if texte.upper().startswith("RRULE:"):
        texte = texte[6:]
    try:
        return str(Regle.lire(texte))
    except RegleInconnue:
        return texte


def lire_ou_rien(texte: str) -> Regle | None:
    try:
        return Regle.lire(texte) if texte else None
    except RegleInconnue:
        return None


# ------------------------------------------------------------------ en français
def _rang(r: int) -> str:
    return "dernier" if r == -1 else "avant-dernier" if r == -2 else ("1er" if r == 1 else f"{r}e")


def _liste(mots: list[str]) -> str:
    return mots[0] if len(mots) == 1 else ", ".join(mots[:-1]) + " et " + mots[-1]


def decrire(texte: str, debut: datetime, journee: bool = False) -> str:
    """« Chaque semaine le mardi », « Tous les 2 mois le 3e jeudi, jusqu'au 1 mars 2027 »…"""
    r = lire_ou_rien(texte)
    if r is None:
        return "Répétition réglée dans Google" if texte else ""
    n = r.intervalle
    if r.freq == "DAILY":
        s = "Chaque jour" if n == 1 else f"Tous les {n} jours"
    elif r.freq == "WEEKLY":
        jours = sorted({j for _, j in r.jours} or {debut.weekday()})
        s = "Chaque semaine" if n == 1 else f"Toutes les {n} semaines"
        if jours == [0, 1, 2, 3, 4]:
            s += " du lundi au vendredi"
        else:
            s += " le " + _liste([NOMS_JOURS[j] for j in jours])
    elif r.freq == "MONTHLY":
        s = "Chaque mois" if n == 1 else f"Tous les {n} mois"
        if r.jours_du_mois:
            s += " le " + _liste(["dernier jour" if d == -1 else ("1er" if d == 1 else str(d))
                                  for d in r.jours_du_mois])
        elif r.jours:
            s += " le " + _liste([f"{_rang(x)} {NOMS_JOURS[j]}" if x else f"chaque {NOMS_JOURS[j]}"
                                  for x, j in r.jours])
        else:
            s += " le " + ("1er" if debut.day == 1 else str(debut.day))
    else:
        s = "Chaque année" if n == 1 else f"Tous les {n} ans"
        if not r.jours and not r.jours_du_mois:
            mois = r.mois or (debut.month,)
            s += " le " + _liste([f"{'1er' if debut.day == 1 else debut.day} {NOMS_MOIS[m - 1]}"
                                  for m in mois])
    if r.compte is not None:
        s += f", {r.compte} fois"
    if r.jusqu_au is not None:
        u = r.jusqu_au
        s += f", jusqu'au {'1er' if u.day == 1 else u.day} {NOMS_MOIS[u.month - 1]} {u.year}"
    return s
